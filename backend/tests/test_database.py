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


def add_run(
    db, mode="update", status="queued", score=None, level=None, error=None, scope=None, notice=None
):
    db.execute(
        "INSERT INTO runs (id, mode, status, created_at, score, level, error, scope, notice)"
        " VALUES ('run', ?, ?, ?, ?, ?, ?, ?, ?)",
        (mode, status, NOW, score, level, error, scope, notice),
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
    add_run(db, status="completed", score=100, level="high", scope="full")


@pytest.mark.parametrize("mode", ["update", "first_install"])
def test_files_only_run_has_no_score(db, mode):
    add_run(db, mode=mode, status="completed", scope="files_only")


def test_incomplete_run_is_kept_with_a_notice(db):
    add_run(db, status="completed", scope="incomplete", notice="Avoided the recorder")


@pytest.mark.parametrize(
    "values",
    [
        {"status": "completed", "scope": "incomplete"},
        {
            "status": "completed",
            "scope": "incomplete",
            "notice": "x",
            "score": 0,
            "level": "low",
        },
        {"status": "running", "notice": "x"},
        {"status": "failed", "error": "Browser crashed", "score": 0, "level": "low"},
        {"status": "running", "score": 0, "level": "low"},
        {"status": "completed", "scope": "full"},
        {"status": "completed", "scope": "full", "score": 0},
        {"status": "completed"},
        {"status": "completed", "score": 0, "level": "low"},
        {"status": "completed", "scope": "files_only", "score": 0, "level": "low"},
        {"status": "running", "scope": "files_only"},
        {"status": "failed"},
        {
            "mode": "first_install",
            "status": "completed",
            "scope": "full",
            "score": 50,
            "level": "medium",
        },
    ],
    ids=[
        "incomplete run without a notice",
        "incomplete run with a score",
        "unfinished run with a notice",
        "failed run with a score",
        "unfinished run with a score",
        "full update without a score",
        "score without a level",
        "completed run without a scope",
        "scored run without a scope",
        "files-only run with a score",
        "unfinished run with a scope",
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


def test_version_2_database_keeps_its_data(database):
    init_db(database)
    with closing(sqlite3.connect(database)) as old, old:
        old.execute("DROP TABLE runs")
        old.execute(
            "CREATE TABLE runs (id TEXT PRIMARY KEY, mode TEXT NOT NULL,"
            " status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,"
            " error TEXT, score INTEGER, level TEXT,"
            " CHECK ((score IS NOT NULL) = (mode = 'update' AND status = 'completed')))"
        )
        add_run_v2 = "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        old.execute(add_run_v2, ("run", "update", "failed", NOW, NOW, "x", None, None))
        old.execute(
            add_run_v2, ("done", "first_install", "completed", NOW, NOW, *[None] * 3)
        )
        add_file(old)
        old.execute("PRAGMA user_version = 2")

    init_db(database)
    init_db(database)

    with closing(connect(database)) as db:
        rows = db.execute("SELECT id, scope, error FROM runs ORDER BY rowid")
        assert [tuple(r) for r in rows] == [("run", None, "x"), ("done", "full", None)]
        assert db.execute("SELECT count(*) FROM uploaded_files").fetchone()[0] == 1
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        # The other tables must still point to the new runs table.
        db.execute("DELETE FROM runs WHERE id = 'run'")
        assert db.execute("SELECT count(*) FROM uploaded_files").fetchone()[0] == 0
        add_run(db, mode="update", status="completed", scope="files_only")


def test_version_3_database_keeps_its_data(database):
    init_db(database)
    with closing(sqlite3.connect(database)) as old, old:
        old.execute("DROP TABLE runs")
        old.execute(
            "CREATE TABLE runs (id TEXT PRIMARY KEY, mode TEXT NOT NULL,"
            " status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,"
            " error TEXT, score INTEGER, level TEXT,"
            " scope TEXT CHECK (scope IN ('files_only', 'full')))"
        )
        old.execute(
            "INSERT INTO runs VALUES ('run', 'update', 'completed', ?, ?, NULL, NULL,"
            " NULL, 'files_only')",
            (NOW, NOW),
        )
        add_file(old)
        old.execute("PRAGMA user_version = 3")

    init_db(database)

    with closing(connect(database)) as db:
        [run] = db.execute("SELECT id, scope, notice FROM runs")
        assert tuple(run) == ("run", "files_only", None)
        assert db.execute("SELECT count(*) FROM uploaded_files").fetchone()[0] == 1
