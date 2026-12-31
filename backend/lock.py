import sqlite3
from pathlib import Path


class AlreadyRunning(Exception):
    pass


def lock_instance(instance_dir: Path) -> sqlite3.Connection:
    """Claim the folder until the returned connection is closed.

    Startup deletes leftover files, so a second copy of Turncoat would delete
    the first one's. SQLite's file lock works on every system, and is released
    even if Turncoat crashes.
    """
    instance_dir.mkdir(parents=True, exist_ok=True)
    lock = sqlite3.connect(instance_dir / "turncoat.lock", timeout=0)
    try:
        lock.execute("BEGIN EXCLUSIVE")
    except sqlite3.OperationalError as error:
        lock.close()
        if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
            raise AlreadyRunning from None
        raise
    return lock
