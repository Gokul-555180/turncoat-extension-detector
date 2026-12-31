"""POST /api/runs: what is accepted, what is rejected and what is kept."""

import io
import json
from contextlib import closing

import pytest

from backend import config
from backend.db import connect
from backend.integrity.errors import RejectedUpload
from backend.integrity.uploads import IncomingFile, recheck_hash, store_upload
from backend.models import FileRole
from backend.tests.zips import MANIFEST, make_zip, sample_zip


def rows(database, table):
    with closing(connect(database)) as db:
        return [dict(row) for row in db.execute(f"SELECT * FROM {table}")]


@pytest.fixture
def assert_rejected(database, upload_dir):
    """Check the error, and that a rejected upload leaves nothing behind."""

    def check(response, status, code, message):
        assert response.status_code == status
        error = response.get_json()["error"]
        assert error["code"] == code
        assert message in error["message"]
        assert not list(upload_dir.iterdir())
        assert rows(database, "runs") == []

    return check


def test_both_samples_are_accepted(upload, database, upload_dir):
    old, new = sample_zip("notes-v1"), sample_zip("notes-v2")

    response = upload("update", old=old, new=new)

    assert response.status_code == 202
    body = response.get_json()
    assert body["status"] == "queued"
    [run] = rows(database, "runs")
    assert (run["id"], run["mode"], run["status"]) == (body["id"], "update", "queued")
    files = {row["role"]: row for row in rows(database, "uploaded_files")}
    assert files["old"]["extension_name"] == files["new"]["extension_name"] == "Notes"
    assert files["old"]["extension_version"] != files["new"]["extension_version"]
    folder = upload_dir / body["id"]
    assert (folder / "old.zip").read_bytes() == old
    assert (folder / "new.zip").read_bytes() == new
    assert len(list(folder.iterdir())) == 2  # no temporary files


def test_first_install_is_accepted(upload):
    assert upload(single=sample_zip("notes-v1")).status_code == 202


def test_hash_mismatch(upload, assert_rejected):
    response = upload(
        single=sample_zip("notes-v1"), fields={"single_sha256": "0" * 64}
    )

    assert_rejected(response, 400, "hash_mismatch", "upload it again")


def test_a_bad_second_file_removes_the_first(upload, assert_rejected):
    damaged = make_zip(("a.txt", "x"))[:-5]

    response = upload("update", old=sample_zip("notes-v1"), new=damaged)

    assert_rejected(response, 400, "damaged_archive", "new.zip: ")


def test_upload_limit(upload, assert_rejected, monkeypatch):
    good = sample_zip("notes-v1")
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", len(good) - 1)

    assert_rejected(upload(single=good), 413, "too_large", "too large")

    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", len(good))
    assert upload(single=good).status_code == 202


def test_real_upload_limit_is_20_mb_for_each_file(upload, assert_rejected):
    over = b"\0" * (20 * 1024 * 1024 + 1)

    response = upload("update", old=sample_zip("notes-v1"), new=over)

    assert_rejected(response, 413, "too_large", "at most 20 MB")


def test_whole_request_limit(upload, assert_rejected):
    over = b"\0" * (41 * 1024 * 1024)

    assert_rejected(upload(single=over), 413, "too_large", "at most 20 MB")


@pytest.mark.parametrize(
    ("mode", "fields", "message"),
    [
        ("wrong", {}, '"mode" must be'),
        ("update", {}, 'The "old" ZIP file is missing'),
        ("first_install", {"single_sha256": "A" * 64}, "64 lowercase hexadecimal"),
        ("first_install", {"single_sha256": ""}, "64 lowercase hexadecimal"),
        ("first_install", {"extra": "x"}, "unexpected or repeated"),
        ("first_install", {"mode": ["first_install"] * 2}, "unexpected or repeated"),
    ],
)
def test_wrong_fields(upload, assert_rejected, mode, fields, message):
    response = upload(mode, single=sample_zip("notes-v1"), fields=fields)

    assert_rejected(response, 400, "invalid_request", message)


def test_request_that_is_not_a_form(client, assert_rejected):
    assert_rejected(
        client.post("/api/runs", json={}), 400, "invalid_request", '"mode" must be'
    )


def test_unreadable_form(client, assert_rejected):
    response = client.post(
        "/api/runs", data=b"nonsense", content_type="multipart/form-data"
    )

    assert_rejected(response, 400, "invalid_request", "could not be read")


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (make_zip(("a.js", "x"), manifest=None), "no manifest.json"),
        (make_zip(("ext/manifest.json", "{}"), manifest=None), "no manifest.json"),
        (make_zip(("manifest.json", "{"), manifest=None), "not valid JSON"),
        (make_zip(("manifest.json", "[" * 99_999), manifest=None), "not valid JSON"),
        (make_zip(manifest=[]), "not a valid extension manifest"),
        (make_zip(manifest=MANIFEST | {"manifest_version": 2}), "Only Manifest V3"),
        (make_zip(manifest=MANIFEST | {"manifest_version": True}), "Only Manifest V3"),
        (make_zip(manifest=MANIFEST | {"name": " "}), "no extension name"),
        (make_zip(manifest=MANIFEST | {"version": "<b>"}), "no valid version"),
    ],
)
def test_not_a_supported_extension(upload, assert_rejected, data, message):
    assert_rejected(upload(single=data), 400, "unsupported_extension", message)


def test_names_are_kept_as_harmless_text(upload, database):
    name = "<script>\u202e\n" + "x" * 500
    data = make_zip(manifest=MANIFEST | {"name": name})
    fields = {"single": (io.BytesIO(data), "C:\\secret\\../my\u202e.zip")}

    assert upload(single=data, fields=fields).status_code == 202

    [file] = rows(database, "uploaded_files")
    assert file["original_name"] == "my\ufffd.zip"
    # HTML stays as text. The frontend must display it, not render it.
    assert file["extension_name"].startswith("<script>\ufffd\ufffdx")
    assert len(file["extension_name"]) == 255


def test_manifest_may_start_with_a_byte_order_mark(upload):
    text = b"\xef\xbb\xbf" + json.dumps(MANIFEST).encode()
    data = make_zip(("manifest.json", text), manifest=None)

    assert upload(single=data).status_code == 202


def test_recheck_notices_a_changed_or_missing_file(tmp_path):
    incoming = IncomingFile(tmp_path / "incoming")
    incoming.write(b"original")
    stored = store_upload(incoming, FileRole.OLD, "a.zip", incoming.sha256())
    recheck_hash(stored)

    stored.path.write_bytes(b"replaced")
    with pytest.raises(RejectedUpload, match="changed after it was uploaded"):
        recheck_hash(stored)

    stored.path.unlink()
    with pytest.raises(RejectedUpload, match="changed after it was uploaded"):
        recheck_hash(stored)
