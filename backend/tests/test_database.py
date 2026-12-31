import sqlite3
from contextlib import closing

import pytest

from backend.db import connect, init_db

NOW = "2026-01-01T00:00:00Z"


@pytest.fixture
def db(database):
    init_db(database)
    with closing(connect(database)) as connection:
        yield connection


def add_run(db, mode="update", status="queued", score=None, level=None, error=None):
    db.execute(
        "INSERT INTO runs (id, mode, status, created_at, score, level, error)"
        " VALUES ('run', ?, ?, ?, ?, ?, ?)",
        (mode, status, NOW, score, level, error),
    )


def add_file(db, role="old", stored_name="a", sha256="a" * 64):
    db.execute(
        "INSERT INTO uploaded_files"
        " (run_id, role, original_name, stored_name, sha256, size_bytes)"
        " VALUES ('run', ?, 'notes.zip', ?, ?, 10)",
        (role, stored_name, sha256),
    )


def test_expected_tables_exist(db):
    rows = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    assert {row["name"] for row in rows} == {
        "runs",
        "uploaded_files",
        "findings",
        "observed_requests",
    }


def test_starting_again_keeps_existing_data(db, database):
    add_run(db)
    db.commit()

    init_db(database)

    assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == 1


def test_completed_update_has_a_score(db):
    add_run(db, status="completed", score=100, level="high")


@pytest.mark.parametrize(
    "values",
    [
        {"status": "failed", "error": "Browser crashed", "score": 0, "level": "low"},
        {"status": "running", "score": 0, "level": "low"},
        {"status": "completed"},
        {"status": "completed", "score": 0},
        {"status": "failed"},
        {
            "mode": "first_install",
            "status": "completed",
            "score": 50,
            "level": "medium",
        },
    ],
    ids=[
        "failed run with a score",
        "unfinished run with a score",
        "completed update without a score",
        "score without a level",
        "failed run without a reason",
        "first install with a score",
    ],
)
def test_misleading_runs_are_rejected(db, values):
    with pytest.raises(sqlite3.IntegrityError):
        add_run(db, **values)


def test_file_needs_an_existing_run(db):
    with pytest.raises(sqlite3.IntegrityError):
        add_file(db)


@pytest.mark.parametrize("sha256", ["", "a" * 63, "z" * 64, "A" * 64])
def test_file_needs_a_valid_hash(db, sha256):
    add_run(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_file(db, sha256=sha256)


def test_deleting_a_run_deletes_everything_recorded_for_it(db):
    add_run(db)
    add_file(db)
    request_id = db.execute(
        "INSERT INTO observed_requests (run_id, browser_run, sequence, observed_at,"
        " method, url, host, port, body, stubbed)"
        " VALUES ('run', 'new', 1, ?, 'POST', 'http://localhost:5002/collect',"
        " 'localhost', 5002, x'00', 0)",
        (NOW,),
    ).lastrowid
    db.execute(
        "INSERT INTO findings (run_id, section, category, title, evidence,"
        " observed_request_id) VALUES ('run', 'did', 'new_server', 't', 'e', ?)",
        (request_id,),
    )

    db.execute("DELETE FROM runs")

    for table in ("uploaded_files", "observed_requests", "findings"):
        assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
