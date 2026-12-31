"""SQLite storage. The tables are defined in schema.sql."""

import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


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
        connection.executescript(SCHEMA.read_text(encoding="utf-8"))
