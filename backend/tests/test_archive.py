"""Every kind of bad archive is rejected, with a message that says why."""

import stat
import struct
import zipfile

import pytest

from backend import config
from backend.integrity.archive import check_archive, extract_archive
from backend.integrity.errors import RejectedUpload
from backend.models import FileRole
from backend.tests.zips import (
    make_zip,
    renamed,
    sample_zip,
    special_entry,
    with_flag,
    with_hidden_data,
    with_stated_size,
    write,
)


def rejection(tmp_path, data):
    with pytest.raises(RejectedUpload) as caught:
        check_archive(write(tmp_path, data))
    # Extraction must refuse the same file, and leave nothing behind.
    with pytest.raises(RejectedUpload):
        extract_archive(tmp_path / "test.zip", FileRole.OLD, tmp_path / "out")
    assert not (tmp_path / "out").exists()
    return caught.value


def corrupted():
    data = make_zip(("a.txt", b"hello"), method=zipfile.ZIP_STORED)
    return data.replace(b"hello", b"jello", 1)


@pytest.mark.parametrize("sample", ["notes-v1", "notes-v2"])
def test_samples_are_accepted_and_unpacked_exactly(tmp_path, sample):
    path = write(tmp_path, sample_zip(sample))
    check_archive(path)

    extracted = extract_archive(path, FileRole.OLD, tmp_path / "out")

    originals = {
        f.name: f.read_bytes()
        for f in (config.PROJECT_ROOT / "samples" / sample).iterdir()
    }
    unpacked = {f.name: f.read_bytes() for f in extracted.root.iterdir()}
    assert unpacked == originals
    assert extracted.file_count == len(originals)
    assert extracted.unpacked_bytes == sum(map(len, originals.values()))


def test_folders_and_highly_compressed_files_are_unpacked(tmp_path):
    big = b"\0" * 5_000_000
    data = make_zip(("lib/", ""), ("lib/big.bin", big), ("lib/empty", ""))

    extract_archive(write(tmp_path, data), FileRole.OLD, tmp_path / "out")

    assert (tmp_path / "out/lib/big.bin").read_bytes() == big
    assert (tmp_path / "out/lib/empty").read_bytes() == b""


def test_streamed_zip_is_accepted(tmp_path):
    """Some tools write sizes after each file instead of before it."""

    class Stream:
        def __init__(self, file):
            self.write, self.flush = file.write, file.flush

    path = tmp_path / "test.zip"
    with path.open("wb") as file, zipfile.ZipFile(Stream(file), "w") as archive:
        archive.writestr("a.txt", "hello")
        archive.writestr("b.txt", "world")

    check_archive(path)


def test_unpacked_files_are_not_executable_by_their_own_wish(tmp_path):
    data = make_zip((special_entry("run.sh", stat.S_IFREG), "x"))

    extract_archive(write(tmp_path, data), FileRole.OLD, tmp_path / "out")

    assert not (tmp_path / "out/run.sh").stat().st_mode & 0o111


@pytest.mark.parametrize(
    "data",
    [
        corrupted(),
        make_zip(("a.txt", b"hello" * 99)).replace(b"\xcb\x48", b"\xcb\x49", 1),
        with_stated_size(make_zip(("a.txt", b"hello")), "a.txt", 4),
        with_stated_size(make_zip(("a.txt", b"hello")), "a.txt", 6),
    ],
    ids=["CRC", "compressed data", "larger than stated", "smaller than stated"],
)
def test_damaged_entry(tmp_path, data):
    error = rejection(tmp_path, data)

    assert error.code == "damaged_archive"
    assert "a.txt" in error.message
    assert "download a fresh copy" in error.message


@pytest.mark.parametrize("keep", [0, 0.5, 0.99], ids=["empty file", "half", "99%"])
def test_truncated_zip(tmp_path, keep):
    data = sample_zip("notes-v1")

    error = rejection(tmp_path, data[: int(len(data) * keep)])

    assert error.code == "damaged_archive"
    assert "incomplete or is not a ZIP" in error.message
    assert "download a fresh copy" in error.message


@pytest.mark.parametrize(
    "name",
    ["../evil.js", "a/../../evil.js", "a/..", "/etc/evil", "C:/evil.js", "C:evil.js"],
)
def test_path_traversal(tmp_path, name):
    error = rejection(tmp_path, make_zip((name, "x")))

    assert error.code == "unsafe_archive"
    assert "outside its own folder" in error.message


@pytest.mark.parametrize(
    "data",
    [
        renamed(make_zip(("..Xevil.js", "x")), "..Xevil.js", "..\\evil.js"),
        renamed(make_zip(("aXb.js", "x")), "aXb.js", "a\0b.js"),
        *(
            make_zip((name, "x"))
            for name in ("a//b", "./a", "a.js.", "a ", "con", "NUL.txt", "ab:c", "x" * 256)
        ),
    ],
)
def test_names_that_are_not_portable(tmp_path, data):
    error = rejection(tmp_path, data)

    assert error.code == "unsafe_archive"
    assert "file name that is not allowed" in error.message


def test_symlink(tmp_path):
    entry = special_entry("link", stat.S_IFLNK)

    error = rejection(tmp_path, make_zip((entry, "/etc/passwd")))

    assert error.code == "unsafe_archive"
    assert '"link" is a symbolic link' in error.message


def test_special_file(tmp_path):
    error = rejection(tmp_path, make_zip((special_entry("pipe", stat.S_IFIFO), "")))

    assert error.code == "unsafe_archive"
    assert '"pipe" is a special file' in error.message


def test_encrypted_entry(tmp_path):
    error = rejection(tmp_path, with_flag(make_zip(), 0x1))

    assert error.code == "unsafe_archive"
    assert '"manifest.json" is encrypted' in error.message


@pytest.mark.parametrize(
    ("names", "message"),
    [
        (["a.js", "a.js"], "more than once"),
        (["a.js", "A.JS"], "more than once"),
        (["caf\u00e9.js", "cafe\u0301.js"], "more than once"),
        (["a/", "a"], "more than once"),
        (["lib/a.js", "LIB/b.js"], "only by spelling"),
        (["a", "a/b.js"], "also a file"),
        (["a/b.js", "a"], "also a file"),
    ],
)
def test_duplicate_and_clashing_entries(tmp_path, names, message):
    entries = [(name, "" if name.endswith("/") else "x") for name in names]
    error = rejection(tmp_path, make_zip(*entries))

    assert error.code == "unsafe_archive"
    assert message in error.message


def test_folder_with_data(tmp_path):
    error = rejection(tmp_path, make_zip(("lib/", "hidden")))

    assert error.code == "unsafe_archive"
    assert "contains hidden data" in error.message


def test_unsupported_compression(tmp_path):
    error = rejection(tmp_path, make_zip(method=zipfile.ZIP_BZIP2))

    assert error.code == "unsafe_archive"
    assert "compression method" in error.message


@pytest.mark.parametrize(
    "data",
    [
        b"junk" + make_zip(),
        make_zip() + b"junk",
        with_hidden_data(make_zip(), b"hidden data here"),
    ],
    ids=["before", "after", "between"],
)
def test_data_outside_the_index(tmp_path, data):
    assert rejection(tmp_path, data).code == "unsafe_archive"


def test_index_and_entry_must_agree(tmp_path):
    data = make_zip(("safe.js", "x")).replace(b"safe.js", b"evil.js", 1)

    error = rejection(tmp_path, data)

    assert error.code == "unsafe_archive"
    assert "does not match its description" in error.message


def test_crx_file(tmp_path):
    error = rejection(tmp_path, b"Cr24" + make_zip())

    assert error.code == "unsafe_archive"
    assert "CRX file" in error.message


def test_empty_zip(tmp_path):
    error = rejection(tmp_path, make_zip(manifest=None))

    assert error.code == "damaged_archive"
    assert "empty" in error.message


def test_file_count_limit(tmp_path):
    def files(count):
        return make_zip(*((f"{n}.txt", "") for n in range(count)), manifest=None)

    check_archive(write(tmp_path, files(2000)))
    error = rejection(tmp_path, files(2001))

    assert error.code == "too_large"
    assert "The limit is 2000" in error.message


def test_huge_stated_count_is_rejected_before_the_index_is_read(tmp_path):
    data = bytearray(make_zip())
    struct.pack_into("<HH", data, len(data) - 14, 60_000, 60_000)

    assert rejection(tmp_path, bytes(data)).code == "too_large"


def test_unpacked_size_limit(tmp_path):
    limit = config.MAX_UNPACKED_BYTES
    half = b"\0" * (limit // 2)

    exact = make_zip(("a", half), ("b", half), manifest=None)
    check_archive(write(tmp_path, exact))
    error = rejection(
        tmp_path, make_zip(("a", half), ("b", half), ("c", "x"), manifest=None)
    )

    assert error.code == "too_large"
    assert "The limit is 50 MB" in error.message


def test_zip_bomb_that_understates_its_size(tmp_path):
    bomb = make_zip(("a.txt", b"\0" * (config.MAX_UNPACKED_BYTES + 1)))

    error = rejection(tmp_path, with_stated_size(bomb, "a.txt", 10))

    assert error.code == "damaged_archive"
