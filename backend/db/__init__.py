"""SQLite storage. The tables are defined in schema.sql."""

import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 4

# Versions that can be upgraded, and where each one kept the scope.
OLD_SCOPE = {2: "CASE status WHEN 'completed' THEN 'full' END", 3: "scope"}


def connect(database: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    # SQLite leaves foreign keys off unless each connection asks for them.
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db(database: Path) -> None:
    """Create the database and any missing tables. Safe to run every start."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(database)) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            _drop_phase_1_tables(connection, database)
        elif version in OLD_SCOPE:
            _upgrade(connection, version)
        elif version != SCHEMA_VERSION:
            raise RuntimeError(
                f"{database} was made by a different version of Turncoat."
                " Move it somewhere else and start again."
            )
        connection.executescript(SCHEMA.read_text(encoding="utf-8"))
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _upgrade(connection: sqlite3.Connection, version: int) -> None:
    """Rebuild the runs table with its new columns and rules, keeping its rows.

    SQLite cannot change the rules of an existing table. Everything happens in
    one transaction, so an interrupted upgrade leaves the old version untouched.
    """
    # Without these two settings, renaming and dropping the old table would
    # change or delete the rows in the tables that refer to it.
    connection.execute("PRAGMA foreign_keys = OFF")
    connection.execute("PRAGMA legacy_alter_table = ON")
    connection.executescript(
        "BEGIN IMMEDIATE;"
        "ALTER TABLE runs RENAME TO runs_before;"
        f"{SCHEMA.read_text(encoding='utf-8')}"
        "INSERT INTO runs (id, mode, status, created_at, finished_at, error,"
        " score, level, scope)"
        " SELECT id, mode, status, created_at, finished_at, error, score, level,"
        f" {OLD_SCOPE[version]}"
        " FROM runs_before ORDER BY rowid;"
        "DROP TABLE runs_before;"
        f"PRAGMA user_version = {SCHEMA_VERSION};"
        "COMMIT;"
    )
    connection.execute("PRAGMA legacy_alter_table = OFF")
    connection.execute("PRAGMA foreign_keys = ON")


def _drop_phase_1_tables(connection: sqlite3.Connection, database: Path) -> None:
    """Phase 1 created these tables with older columns but never filled them."""
    tables = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'runs'"
    )
    if tables.fetchone() is None:
        return
    if connection.execute("SELECT count(*) FROM runs").fetchone()[0]:
        raise RuntimeError(
            f"{database} has an old layout but contains data."
            " Move it somewhere else and start again."
        )
    for table in ("findings", "observed_requests", "uploaded_files", "runs"):
        connection.execute(f"DROP TABLE IF EXISTS {table}")
    connection.commit()
