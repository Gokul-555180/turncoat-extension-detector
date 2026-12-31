"""Uploaded files are deleted when a run ends, however it ends."""

import os
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from backend import config, runs
from backend.db import connect
from backend.integrity.cleanup import delete_run_files, run_folder
from backend.integrity.errors import RejectedUpload
from backend.lock import AlreadyRunning, lock_instance
from backend.models import FileRole, Scope
from backend.tests.zips import sample_zip


@pytest.fixture
def run_id(upload):
    return upload(single=sample_zip("notes-v1")).get_json()["id"]


@pytest.fixture
def get_run(database):
    def get(run_id):
        with closing(connect(database)) as db:
            return db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()

    return get


def later(seconds):
    return datetime.now(UTC) + timedelta(seconds=seconds)


def test_files_are_deleted_after_success(database, upload_dir, run_id, get_run):
    with runs.open_run(database, upload_dir, run_id) as extensions:
        root = extensions[FileRole.SINGLE].root
        assert (root / "manifest.json").exists()
        assert get_run(run_id)["status"] == "running"
        runs.complete_run(database, run_id, Scope.FILES_ONLY)

    assert not list(upload_dir.iterdir())
    run = get_run(run_id)
    assert (run["status"], run["error"]) == ("completed", None)
    assert run["finished_at"]


def test_files_are_deleted_after_failure(database, upload_dir, run_id, get_run):
    with pytest.raises(ZeroDivisionError):
        with runs.open_run(database, upload_dir, run_id):
            raise ZeroDivisionError

    assert not list(upload_dir.iterdir())
    run = get_run(run_id)
    assert (run["status"], run["error"]) == ("failed", runs.UNEXPECTED)
    assert run["level"] is None


def test_run_without_a_result_is_failed(database, upload_dir, run_id, get_run):
    with runs.open_run(database, upload_dir, run_id):
        pass

    assert get_run(run_id)["error"] == runs.NO_RESULT


def test_file_changed_before_analysis(database, upload_dir, run_id, get_run):
    (upload_dir / run_id / "single.zip").write_bytes(sample_zip("notes-v2"))

    with pytest.raises(RejectedUpload):
        with runs.open_run(database, upload_dir, run_id):
            pytest.fail("a changed file must never be analysed")

    assert not list(upload_dir.iterdir())
    assert "changed after it was uploaded" in get_run(run_id)["error"]


def test_run_starts_only_once(database, upload_dir, run_id):
    with runs.open_run(database, upload_dir, run_id):
        with pytest.raises(runs.RunNotAvailable):
            with runs.open_run(database, upload_dir, run_id):
                pass
        assert (upload_dir / run_id).exists()  # the first one keeps its files


def test_waiting_upload_expires(database, upload_dir, run_id, get_run):
    runs.clear_expired(database, upload_dir, later(config.MAX_WAITING_SECONDS - 60))
    assert (upload_dir / run_id).exists()

    runs.clear_expired(database, upload_dir, later(config.MAX_WAITING_SECONDS + 60))

    assert not list(upload_dir.iterdir())
    run = get_run(run_id)
    assert run["status"] == "failed"
    assert "did not start within 60 minutes" in run["error"]


def test_expiry_leaves_active_uploads_alone(database, upload_dir, run_id):
    arriving = upload_dir / ("a" * 32)
    arriving.mkdir()

    with runs.open_run(database, upload_dir, run_id):
        runs.clear_expired(database, upload_dir, later(10**6))
        assert (upload_dir / run_id).exists()
        assert arriving.exists()


def test_failed_deletion_is_retried(
    database, upload_dir, run_id, monkeypatch, caplog
):
    def locked(*_):
        raise PermissionError("file is open")

    with monkeypatch.context() as patch:
        patch.setattr("backend.integrity.cleanup.shutil.rmtree", locked)
        with runs.open_run(database, upload_dir, run_id):
            runs.complete_run(database, run_id, Scope.FILES_ONLY)
    assert "Could not delete" in caplog.text
    assert (upload_dir / run_id).exists()

    runs.clear_expired(database, upload_dir)

    assert not list(upload_dir.iterdir())


def test_failed_deletion_of_a_rejected_upload_is_retried(
    database, upload_dir, upload, monkeypatch
):
    def locked(*_):
        raise PermissionError("file is open")

    with monkeypatch.context() as patch:
        patch.setattr("backend.integrity.cleanup.shutil.rmtree", locked)
        assert upload(single=b"not a ZIP").status_code == 400
        runs.clear_expired(database, upload_dir)
    assert len(list(upload_dir.iterdir())) == 1
    arriving = upload_dir / ("a" * 32)
    arriving.mkdir()

    runs.clear_expired(database, upload_dir)

    assert list(upload_dir.iterdir()) == [arriving]


def test_startup_clears_leftovers(database, upload_dir, upload, run_id, get_run):
    crashed = upload(single=sample_zip("notes-v1")).get_json()["id"]
    with closing(connect(database)) as db, db:
        db.execute("UPDATE runs SET status = 'running' WHERE id = ?", (crashed,))
    (upload_dir / ("a" * 32)).mkdir()  # an upload that never finished

    runs.clear_leftovers(database, upload_dir)

    assert not list(upload_dir.iterdir())
    for each in (run_id, crashed):
        assert get_run(each)["error"] == runs.INTERRUPTED


def test_cleanup_deletes_nothing_else(tmp_path, database, upload_dir, run_id):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (upload_dir / "notes.txt").write_text("not a run folder")
    try:
        os.symlink(outside, upload_dir / ("b" * 32), target_is_directory=True)
        os.symlink(outside, upload_dir / run_id / "link", target_is_directory=True)
    except OSError:
        pytest.skip("this Windows account cannot create links")

    runs.clear_leftovers(database, upload_dir)

    assert (outside / "keep.txt").read_text() == "keep"
    assert [item.name for item in upload_dir.iterdir()] == ["notes.txt"]


@pytest.mark.parametrize("bad", ["", ".", "..", "../outside", "/etc", "A" * 32])
def test_only_run_ids_can_be_deleted(upload_dir, bad):
    with pytest.raises(ValueError):
        delete_run_files(upload_dir, bad)


def test_linked_upload_folder_is_refused(tmp_path):
    (tmp_path / "real").mkdir()
    try:
        os.symlink(tmp_path / "real", tmp_path / "link", target_is_directory=True)
    except OSError:
        pytest.skip("this Windows account cannot create links")

    with pytest.raises(RuntimeError):
        run_folder(tmp_path / "link", "a" * 32)


def test_only_one_copy_can_run(tmp_path):
    with closing(lock_instance(tmp_path)):
        with pytest.raises(AlreadyRunning):
            lock_instance(tmp_path)

    lock_instance(tmp_path).close()
