"""The life of a check, from accepted upload to deleted files.

A run is queued, then running, then completed or failed. Its files exist only
until it ends.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend import config
from backend.db import connect
from backend.integrity.archive import extract_archive
from backend.integrity.cleanup import (
    delete_run_files,
    retry_failed_deletions,
    run_folder,
    stored_run_ids,
)
from backend.integrity.errors import RejectedUpload
from backend.integrity.uploads import recheck_hash, upload_path
from backend.models import (
    BrowserRun,
    ExtensionIdentity,
    ExtractedExtension,
    FileRole,
    Finding,
    Level,
    Mode,
    RequestSummary,
    Scope,
    Section,
    StoredUpload,
)
from backend.sandbox.errors import BrowserRunFailed

log = logging.getLogger(__name__)

INTERRUPTED = "Turncoat stopped before this check finished. Please upload the files again."
NO_RESULT = "The check ended without a result."
UNEXPECTED = "The check failed because of an unexpected error."


class RunNotAvailable(Exception):
    """The run does not exist, has already started or has ended."""


def timestamp(moment: datetime | None = None) -> str:
    # Always this format in UTC, so that times also sort correctly as text.
    return (moment or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def queue_run(
    database: Path,
    run_id: str,
    mode: Mode,
    files: list[tuple[StoredUpload, ExtensionIdentity]],
) -> None:
    with closing(connect(database)) as db, db:
        db.execute(
            "INSERT INTO runs (id, mode, status, created_at) VALUES (?, ?, 'queued', ?)",
            (run_id, mode, timestamp()),
        )
        db.executemany(
            "INSERT INTO uploaded_files (run_id, role, original_name, sha256,"
            " extension_name, extension_version) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (run_id, f.role, f.original_name, f.sha256, who.name, who.version)
                for f, who in files
            ],
        )


def next_queued_run(database: Path) -> str | None:
    """Return the run that has waited longest."""
    with closing(connect(database)) as db:
        # Creation times are only exact to the second, so use insertion order.
        row = db.execute(
            "SELECT id FROM runs WHERE status = 'queued' ORDER BY rowid LIMIT 1"
        ).fetchone()
    return row["id"] if row else None


@contextmanager
def open_run(
    database: Path, upload_dir: Path, run_id: str
) -> Iterator[dict[FileRole, ExtractedExtension]]:
    """Unpack a queued run for analysis, and delete its files afterwards.

    The caller must call complete_run before leaving. If it does not, or if
    anything goes wrong, the run is marked as failed.
    """
    with closing(connect(database)) as db, db:
        claimed = db.execute(
            "UPDATE runs SET status = 'running' WHERE id = ? AND status = 'queued'",
            (run_id,),
        )
        if claimed.rowcount != 1:
            raise RunNotAvailable(run_id)

    problem = NO_RESULT
    try:
        yield _unpack_run(database, upload_dir, run_id)
    except (RejectedUpload, BrowserRunFailed) as known:
        problem = known.message
        raise
    except BaseException:
        problem = UNEXPECTED
        raise
    finally:
        try:
            _fail(database, problem, "id = ? AND status = 'running'", run_id)
        finally:
            delete_run_files(upload_dir, run_id)


def _unpack_run(
    database: Path, upload_dir: Path, run_id: str
) -> dict[FileRole, ExtractedExtension]:
    folder = run_folder(upload_dir, run_id)
    with closing(connect(database)) as db:
        rows = db.execute("SELECT * FROM uploaded_files WHERE run_id = ?", (run_id,))
        uploads = [
            StoredUpload(
                role=FileRole(row["role"]),
                original_name=row["original_name"],
                path=upload_path(folder, FileRole(row["role"])),
                sha256=row["sha256"],
            )
            for row in rows
        ]
    for upload in uploads:
        recheck_hash(upload)
    return {
        upload.role: extract_archive(upload.path, upload.role, folder / upload.role)
        for upload in uploads
    }


def complete_run(
    database: Path,
    run_id: str,
    scope: Scope,
    findings: tuple[Finding, ...] = (),
    score: int | None = None,
    level: Level | None = None,
    notice: str | None = None,
    requests: tuple[RequestSummary, ...] = (),
) -> None:
    """Save the results and mark a running check as finished, in one step.

    Only a full update check has a score. The database refuses anything else.
    `notice` tells the user why a check is not a full one.
    """
    with closing(connect(database)) as db, db:
        done = db.execute(
            "UPDATE runs SET status = 'completed', finished_at = ?, scope = ?,"
            " score = ?, level = ?, notice = ? WHERE id = ? AND status = 'running'",
            (timestamp(), scope, score, level, notice, run_id),
        )
        if done.rowcount != 1:
            raise RunNotAvailable(run_id)
        proof = _store_requests(db, run_id, requests)
        for f in findings:
            request_id = (
                proof[f.browser_run, f.request_sequence] if f.request_sequence else None
            )
            db.execute(
                "INSERT INTO findings (run_id, section, category, title, evidence,"
                " file_path, observed_request_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    f.section,
                    f.category,
                    f.title,
                    f.evidence,
                    f.file_path,
                    request_id,
                ),
            )


def _store_requests(
    db: sqlite3.Connection, run_id: str, requests: tuple[RequestSummary, ...]
) -> dict[tuple[BrowserRun, int], int]:
    """Return the database id of each request, so that findings can refer to it."""
    ids = {}
    for r in requests:
        row = db.execute(
            "INSERT INTO observed_requests (run_id, browser_run, method, scheme,"
            " host, port, path, decoy_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, r.browser_run, r.method, r.scheme, r.host, r.port, r.path, r.decoy_seen),
        )
        ids[r.browser_run, r.sequence] = row.lastrowid
    return ids


def read_run(database: Path, run_id: str) -> dict[str, object] | None:
    """Return one check in the shape promised in docs/API.md."""
    with closing(connect(database)) as db:
        db.execute("BEGIN")  # so that all three queries see the same moment
        run = db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if run is None:
            return None
        files = db.execute(
            "SELECT role, original_name, sha256, extension_name, extension_version"
            " FROM uploaded_files WHERE run_id = ? ORDER BY rowid",
            (run_id,),
        ).fetchall()
        findings = db.execute(
            "SELECT section, category, title, evidence, file_path,"
            " observed_request_id AS request_id"
            " FROM findings WHERE run_id = ? ORDER BY id",
            (run_id,),
        ).fetchall()

    result: dict[str, object] = {
        key: run[key]
        for key in ("id", "mode", "status", "scope", "created_at", "finished_at", "error")
    }
    result["files"] = [dict(row) for row in files]
    if run["status"] != "completed":
        return result
    result["notice"] = run["notice"]

    listed = [dict(row) for row in findings]
    if run["mode"] == Mode.UPDATE:
        return result | {
            "score": run["score"],
            "level": run["level"],
            "findings": listed,
        }
    did = [f for f in listed if f["section"] == Section.DID]
    # An empty list would claim that the extension was run, compared and did
    # nothing.
    was_compared = run["scope"] == Scope.FULL
    return result | {
        "can_do": [f for f in listed if f["section"] == Section.CAN_DO],
        "did": did if did or was_compared else None,
    }


def _fail(database: Path, reason: str, condition: str, *values: str) -> None:
    with closing(connect(database)) as db, db:
        db.execute(
            "UPDATE runs SET status = 'failed', finished_at = ?, error = ?"
            f" WHERE {condition}",
            (timestamp(), reason, *values),
        )


def clear_leftovers(database: Path, upload_dir: Path) -> None:
    """On startup, end every unfinished run and delete all stored files.

    Only safe while no other copy of Turncoat uses the same folder.
    """
    _fail(database, INTERRUPTED, "status IN ('queued', 'running')")
    for run_id in stored_run_ids(upload_dir):
        delete_run_files(upload_dir, run_id)


def clear_expired(
    database: Path, upload_dir: Path, now: datetime | None = None
) -> None:
    """Delete uploads that waited too long, and retry any failed deletions."""
    oldest = (now or datetime.now(UTC)) - timedelta(seconds=config.MAX_WAITING_SECONDS)
    # The run is ended before its files are deleted, so it can no longer start.
    _fail(
        database,
        "The files were deleted because the check did not start within"
        f" {config.MAX_WAITING_SECONDS // 60} minutes.",
        "status = 'queued' AND created_at < ?",
        timestamp(oldest),
    )
    stored = stored_run_ids(upload_dir)
    with closing(connect(database)) as db:
        ended = {
            row["id"]
            for row in db.execute(
                "SELECT id FROM runs WHERE status IN ('completed', 'failed')"
            )
        }
    # A folder without a row may be an upload still arriving, so it is left
    # alone here. A rejected upload is known only from its failed deletion.
    for run_id in stored:
        if run_id in ended:
            delete_run_files(upload_dir, run_id)
    retry_failed_deletions(upload_dir)
