"""SQLite storage. The tables are defined in schema.sql."""

import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 2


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
        elif version != SCHEMA_VERSION:
            raise RuntimeError(
                f"{database} was made by a different version of Turncoat."
                " Move it somewhere else and start again."
            )
        connection.executescript(SCHEMA.read_text(encoding="utf-8"))
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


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
