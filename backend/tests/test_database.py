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


def add_file(db, sha256="a" * 64):
    db.execute(
        "INSERT INTO uploaded_files (run_id, role, original_name, sha256,"
        " extension_name, extension_version)"
        " VALUES ('run', 'old', 'notes.zip', ?, 'Notes', '1.0')",
        (sha256,),
    )


def add_request(db, browser_run="new", path="/collect"):
    return db.execute(
        "INSERT INTO observed_requests"
        " (run_id, browser_run, method, scheme, host, port, path, decoy_seen)"
        " VALUES ('run', ?, 'POST', 'http', 'localhost', 5002, ?, 1)",
        (browser_run, path),
    ).lastrowid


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
    request_id = add_request(db)
    db.execute(
        "INSERT INTO findings (run_id, section, category, title, evidence,"
        " observed_request_id) VALUES ('run', 'did', 'new_server', 't', 'e', ?)",
        (request_id,),
    )

    db.execute("DELETE FROM runs")

    for table in ("uploaded_files", "observed_requests", "findings"):
        assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_requests_are_stored_as_a_summary_only(db):
    columns = {row["name"] for row in db.execute("PRAGMA table_info(observed_requests)")}
    assert columns == {
        "id",
        "run_id",
        "browser_run",
        "method",
        "scheme",
        "host",
        "port",
        "path",
        "decoy_seen",
    }


@pytest.mark.parametrize(
    "values", [{"path": "/a?password=x"}, {"path": "/a#x"}, {"browser_run": "clean"}]
)
def test_unsafe_request_summaries_are_rejected(db, values):
    add_run(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_request(db, **values)


def make_phase_1_database(database, with_data):
    with closing(sqlite3.connect(database)) as old, old:
        old.execute("CREATE TABLE runs (id TEXT)")
        old.execute("CREATE TABLE uploaded_files (stored_name TEXT)")
        if with_data:
            old.execute("INSERT INTO runs VALUES ('x')")


def test_empty_phase_1_database_is_upgraded(database):
    make_phase_1_database(database, with_data=False)

    init_db(database)

    with closing(connect(database)) as db:
        add_run(db)
        add_file(db)


def test_old_database_with_data_is_never_deleted(database):
    make_phase_1_database(database, with_data=True)

    with pytest.raises(RuntimeError, match="contains data"):
        init_db(database)

    with closing(connect(database)) as db:
        assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == 1
