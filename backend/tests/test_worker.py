"""Queued checks run in the background, and their results can be read."""

import threading
import time

import pytest

from backend import runs, worker
from backend.models import Category, Finding, Section
from backend.tests.zips import MANIFEST, make_zip, sample_zip
from backend.worker import Worker


@pytest.fixture
def queue(database, upload_dir):
    return Worker(database, upload_dir)


@pytest.fixture
def get(client):
    return lambda run_id: client.get(f"/api/runs/{run_id}").get_json()


def test_update_check_is_files_only(queue, upload, upload_dir, get):
    run_id = upload(
        mode="update", old=sample_zip("notes-v1"), new=sample_zip("notes-v2")
    ).get_json()["id"]
    waiting = get(run_id)
    assert (waiting["status"], waiting["scope"]) == ("queued", None)
    assert "findings" not in waiting and "level" not in waiting

    queue.run_queued()

    run = get(run_id)
    assert (run["status"], run["scope"]) == ("completed", "files_only")
    assert (run["score"], run["level"]) == (None, None)
    assert [f["category"] for f in run["findings"]] == [
        "sensitive_permission",
        "all_websites",
        "hardcoded_server",
    ]
    assert [f["role"] for f in run["files"]] == ["old", "new"]
    assert not list(upload_dir.iterdir())


def test_first_install_never_has_a_score(queue, upload, get):
    run_id = upload(single=sample_zip("notes-v2")).get_json()["id"]
    queue.run_queued()

    run = get(run_id)
    assert run["scope"] == "files_only"
    assert len(run["can_do"]) == 7
    assert run["did"] is None  # not run, which is different from doing nothing
    assert not {"score", "level", "findings"} & set(run)


def test_unknown_run(client):
    for run_id in ("a" * 32, "nothing"):
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 404
        assert response.get_json()["error"]["code"] == "not_found"


def test_runs_start_in_the_order_they_were_queued(database, upload):
    first, _ = (upload(single=sample_zip("notes-v1")).get_json()["id"] for _ in "ab")
    assert runs.next_queued_run(database) == first


def test_malformed_version_is_named_and_does_not_stop_the_next(queue, upload, get):
    bad = make_zip(manifest=MANIFEST | {"permissions": "cookies"})
    ids = [
        upload(mode="update", old=sample_zip("notes-v1"), new=bad).get_json()["id"],
        upload(single=sample_zip("notes-v1")).get_json()["id"],
    ]
    queue.run_queued()

    failed, fine = map(get, ids)
    assert failed["status"] == "failed" and "findings" not in failed
    assert failed["error"].startswith("New version: manifest.json:")
    assert fine["status"] == "completed"


def test_findings_are_not_kept_if_the_run_already_ended(database, upload_dir, upload, get):
    run_id = upload(single=sample_zip("notes-v1")).get_json()["id"]
    finding = Finding(Section.CAN_DO, Category.DYNAMIC_CODE, "t", "e")
    with pytest.raises(runs.RunNotAvailable):
        runs.complete_run(database, run_id, runs.Scope.FILES_ONLY, (finding,))
    assert get(run_id)["status"] == "queued"
    with runs.open_run(database, upload_dir, run_id):
        runs.complete_run(database, run_id, runs.Scope.FILES_ONLY)
    assert get(run_id)["can_do"] == []


def test_worker_wakes_after_an_upload_and_survives_a_crash(
    app, queue, upload, get, monkeypatch
):
    calls = []
    real = worker.analyse_files

    def crash_once(extension):
        calls.append(extension)
        if len(calls) == 1:
            raise ZeroDivisionError
        return real(extension)

    monkeypatch.setattr(worker, "analyse_files", crash_once)
    monkeypatch.setattr("backend.config.WORKER_RETRY_SECONDS", 0)
    app.config["ON_RUN_QUEUED"] = queue.wake
    threading.Thread(target=queue.run_forever, daemon=True).start()

    def finished(run_id):
        deadline = time.monotonic() + 10
        while get(run_id)["status"] in ("queued", "running"):
            assert time.monotonic() < deadline, "the worker did not finish"
            time.sleep(0.01)
        return get(run_id)

    first = finished(upload(single=sample_zip("notes-v1")).get_json()["id"])
    assert (first["status"], first["error"]) == ("failed", runs.UNEXPECTED)
    second = finished(upload(single=sample_zip("notes-v1")).get_json()["id"])
    assert second["status"] == "completed"
