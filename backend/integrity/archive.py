"""Checks a ZIP completely before anything trusts it, then unpacks it.

Python's zipfile reads the index. The entries are read here instead, so that
data the index does not mention, or understates, is noticed and rejected.
"""

import stat
import struct
import unicodedata
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from backend import config
from backend.integrity.errors import RejectedUpload, RejectionCode
from backend.integrity.text import clean_text
from backend.integrity.uploads import megabytes
from backend.models import ExtractedExtension, FileRole

CHUNK = 64 * 1024

# Fixed parts of the ZIP format.
END_RECORD = struct.Struct("<4s4H2LH")
LOCAL_HEADER = struct.Struct("<4s5H3L2H")
FLAG_ENCRYPTED = 0x1 | 0x40 | 0x2000
FLAG_DATA_DESCRIPTOR = 0x8
FLAG_UTF8 = 0x800
DATA_DESCRIPTOR_SIZES = (12, 16, 20, 24)

# Names Windows cannot store safely. Rejected everywhere, so that a check gives
# the same answer on every computer.
FORBIDDEN_CHARACTERS = frozenset('<>:"|?*\\')
RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"{device}{n}" for device in ("com", "lpt") for n in "123456789¹²³"}
)

FRESH_COPY = "Please download a fresh copy and try again."


@dataclass(frozen=True)
class Entry:
    info: zipfile.ZipInfo
    data_start: int


def check_archive(path: Path) -> None:
    """Read every entry in full. Raise RejectedUpload on any problem."""
    with path.open("rb") as file:
        for entry in _checked_entries(file):
            for _ in _read_entry(file, entry):
                pass


def read_file(path: Path, name: str, max_bytes: int) -> bytes | None:
    """Return one file from an archive, or None if it is not there."""
    with path.open("rb") as file:
        for entry in _checked_entries(file):
            if entry.info.filename != name:
                continue
            if entry.info.file_size > max_bytes:
                raise _too_large(f"{name} is larger than {megabytes(max_bytes)}.")
            return b"".join(_read_entry(file, entry))
    return None


def extract_archive(path: Path, role: FileRole, destination: Path) -> ExtractedExtension:
    """Check every entry, then unpack into a new folder.

    Files are created without the archive's permissions, so nothing unpacked
    is executable.
    """
    check_archive(path)
    destination.mkdir()
    file_count = unpacked_bytes = 0
    with path.open("rb") as file:
        for entry in _checked_entries(file):
            target = destination.joinpath(*entry.info.filename.split("/"))
            if entry.info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                for chunk in _read_entry(file, entry):
                    unpacked_bytes += output.write(chunk)
            file_count += 1
    return ExtractedExtension(role, destination, file_count, unpacked_bytes)


def _damaged(message: str) -> RejectedUpload:
    return RejectedUpload(RejectionCode.DAMAGED_ARCHIVE, f"{message} {FRESH_COPY}")


def _unsafe(message: str) -> RejectedUpload:
    return RejectedUpload(RejectionCode.UNSAFE_ARCHIVE, message)


def _too_large(message: str) -> RejectedUpload:
    return RejectedUpload(RejectionCode.TOO_LARGE, message)


def _checked_entries(file: BinaryIO) -> list[Entry]:
    """Check everything that can be known without unpacking."""
    index_start = _check_end_record(file)
    try:
        infos = zipfile.ZipFile(file).infolist()
    except (zipfile.BadZipFile, UnicodeDecodeError, NotImplementedError, ValueError):
        raise _damaged("This ZIP file is damaged: its index cannot be read.") from None

    _check_limits(infos)
    for info in infos:
        _check_entry(info)
    _check_names_do_not_clash(infos)
    return _locate_entries(file, infos, index_start)


def _check_end_record(file: BinaryIO) -> int:
    """Find the end of the ZIP and return where its index starts."""
    file.seek(0)
    if file.read(4) == b"Cr24":
        raise _unsafe(
            "This is a CRX file, not a ZIP. Please upload the extension as a ZIP."
        )
    size = file.seek(0, 2)
    tail_start = max(0, size - END_RECORD.size - 0xFFFF)
    file.seek(tail_start)
    tail = file.read()
    position = tail.rfind(b"PK\x05\x06")
    if position < 0 or len(tail) - position < END_RECORD.size:
        raise _damaged("This file is incomplete or is not a ZIP file.")

    record = END_RECORD.unpack_from(tail, position)
    entry_count, index_size, index_start, comment_size = record[4:]
    if len(tail) - position - END_RECORD.size != comment_size:
        raise _unsafe("This ZIP file has extra data after its end.")
    if index_start + index_size != tail_start + position:
        raise _unsafe("This ZIP file has extra data before its start or inside it.")
    # Checked before the index is loaded, so a huge one is never read. Folders
    # have their own allowance of the same size.
    if entry_count > 2 * config.MAX_FILE_COUNT:
        raise _too_many_files()
    if entry_count == 0:
        raise _damaged("This ZIP file is empty.")
    return index_start


def _too_many_files() -> RejectedUpload:
    return _too_large(
        f"This ZIP file has too many files. The limit is {config.MAX_FILE_COUNT}."
    )


def _check_limits(infos: list[zipfile.ZipInfo]) -> None:
    folders = sum(info.is_dir() for info in infos)
    if max(folders, len(infos) - folders) > config.MAX_FILE_COUNT:
        raise _too_many_files()
    # The stated sizes can be trusted here because _read_entry later rejects
    # any entry that unpacks to a different size.
    if sum(info.file_size for info in infos) > config.MAX_UNPACKED_BYTES:
        raise _too_large(
            "This ZIP file is too large once unpacked. The limit is"
            f" {megabytes(config.MAX_UNPACKED_BYTES)}."
        )


def _check_entry(info: zipfile.ZipInfo) -> None:
    shown = clean_text(info.filename)
    if info.flag_bits & FLAG_ENCRYPTED:
        raise _unsafe(
            f'"{shown}" is encrypted, so it cannot be checked.'
            " Please upload a ZIP without a password."
        )
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise _unsafe(f'"{shown}" uses a compression method that is not supported.')

    file_type = stat.S_IFMT(info.external_attr >> 16)
    if file_type == stat.S_IFLNK:
        raise _unsafe(f'"{shown}" is a symbolic link, which is not allowed.')
    if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise _unsafe(f'"{shown}" is a special file, which is not allowed.')

    if info.is_dir() and info.file_size:
        raise _unsafe(f'"{shown}" is a folder that contains hidden data.')
    _check_name(info)


def _check_name(info: zipfile.ZipInfo) -> None:
    shown = clean_text(info.orig_filename)
    if "\0" in info.orig_filename or "\\" in info.orig_filename:
        raise _unsafe(f'"{shown}" has a file name that is not allowed.')
    name = info.filename.removesuffix("/")
    parts = name.split("/")
    if ".." in parts or name.startswith("/") or name[1:2] == ":":
        raise _unsafe(f'"{shown}" would be unpacked outside its own folder.')
    if len(name) > 1024 or not all(_is_portable(part) for part in parts):
        raise _unsafe(f'"{shown}" has a file name that is not allowed.')


def _is_portable(part: str) -> bool:
    return (
        part not in ("", ".")
        and len(part.encode("utf-8", "surrogatepass")) <= 255
        and not part.endswith((".", " "))
        and not any(ord(c) < 32 or c in FORBIDDEN_CHARACTERS for c in part)
        and part.split(".")[0].rstrip().casefold() not in RESERVED_NAMES
    )


def _check_names_do_not_clash(infos: list[zipfile.ZipInfo]) -> None:
    """Reject names that would overwrite each other.

    Windows and macOS ignore capital letters in names, and macOS also treats
    some different spellings of accented letters as the same.
    """
    spelling: dict[str, str] = {}  # how each path was first written
    files: set[str] = set()
    listed: set[str] = set()

    def key(path: str) -> str:
        return unicodedata.normalize("NFC", path).casefold()

    for info in infos:
        name = info.filename.removesuffix("/")
        shown = clean_text(name)
        if key(name) in listed:
            raise _unsafe(f'"{shown}" appears more than once.')
        listed.add(key(name))
        if not info.is_dir():
            files.add(key(name))
        parts = name.split("/")
        for depth in range(1, len(parts) + 1):
            path = "/".join(parts[:depth])
            if spelling.setdefault(key(path), path) != path:
                raise _unsafe(f'"{shown}" differs from another name only by spelling.')

    for info in infos:
        parts = info.filename.removesuffix("/").split("/")
        if any(key("/".join(parts[:n])) in files for n in range(1, len(parts))):
            shown = clean_text(info.filename)
            raise _unsafe(f'"{shown}" is inside something that is also a file.')


def _locate_entries(
    file: BinaryIO, infos: list[zipfile.ZipInfo], index_start: int
) -> list[Entry]:
    """Find each entry's data and check that nothing lies between entries."""
    entries = []
    expected = {0}  # where the next entry may start
    for info in sorted(infos, key=lambda info: info.header_offset):
        if info.header_offset not in expected:
            raise _unsafe("This ZIP file contains data that is missing from its index.")
        file.seek(info.header_offset)
        header = file.read(LOCAL_HEADER.size)
        if len(header) < LOCAL_HEADER.size or header[:4] != b"PK\x03\x04":
            raise _damaged("This ZIP file is damaged: an entry cannot be found.")
        fields = LOCAL_HEADER.unpack(header)
        flags, method, name_size, extra_size = fields[2], fields[3], *fields[9:]
        encoding = "utf-8" if flags & FLAG_UTF8 else "cp437"
        name = file.read(name_size).decode(encoding, "replace")
        if (
            name != info.orig_filename
            or method != info.compress_type
            or flags & FLAG_ENCRYPTED
        ):
            shown = clean_text(info.filename)
            raise _unsafe(f'"{shown}" does not match its description in the index.')

        data_start = info.header_offset + LOCAL_HEADER.size + name_size + extra_size
        data_end = data_start + info.compress_size
        expected = {data_end}
        if flags & FLAG_DATA_DESCRIPTOR:
            expected = {data_end + size for size in DATA_DESCRIPTOR_SIZES}
        entries.append(Entry(info, data_start))
    if index_start not in expected:
        raise _unsafe("This ZIP file contains data that is missing from its index.")
    return entries


def _read_entry(file: BinaryIO, entry: Entry) -> Iterator[bytes]:
    """Yield an entry's contents, then check its size and CRC."""
    info = entry.info
    damaged = _damaged(f'This ZIP file is damaged: "{clean_text(info.filename)}".')
    size = crc = 0
    try:
        for chunk in _unpack(file, entry):
            size += len(chunk)
            if size > info.file_size:
                raise damaged
            crc = zlib.crc32(chunk, crc)
            yield chunk
    except (zlib.error, EOFError):
        raise damaged from None
    if size != info.file_size or crc != info.CRC:
        raise damaged


def _unpack(file: BinaryIO, entry: Entry) -> Iterator[bytes]:
    remaining = entry.info.compress_size
    unpacker = None
    if entry.info.compress_type == zipfile.ZIP_DEFLATED:
        unpacker = zlib.decompressobj(-zlib.MAX_WBITS)
    file.seek(entry.data_start)
    while remaining:
        packed = file.read(min(CHUNK, remaining))
        if not packed:
            raise EOFError
        remaining -= len(packed)
        if unpacker is None:
            yield packed
            continue
        while packed:
            # Limited, so that a ZIP bomb cannot fill the memory in one step.
            yield unpacker.decompress(packed, CHUNK)
            packed = unpacker.unconsumed_tail
        if unpacker.unused_data or (unpacker.eof and remaining):
            raise EOFError
    if unpacker is not None:
        # A full last chunk can leave output waiting even with no input left.
        while not unpacker.eof:
            chunk = unpacker.decompress(b"", CHUNK)
            if not chunk:
                raise EOFError
            yield chunk
