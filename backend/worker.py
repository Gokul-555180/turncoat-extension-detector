"""Runs queued checks in the background, one at a time."""

import logging
import threading
import time
from pathlib import Path

from backend import config
from backend.analysis.files import analyse_files, compare_files, list_abilities
from backend.integrity.errors import RejectedUpload
from backend.models import ExtractedExtension, FileAnalysis, FileRole, Finding, Scope
from backend.runs import complete_run, next_queued_run, open_run

log = logging.getLogger(__name__)


class Worker:
    def __init__(self, database: Path, upload_dir: Path) -> None:
        self.database = database
        self.upload_dir = upload_dir
        self._woken = threading.Event()

    def wake(self) -> None:
        """Say that a run was queued."""
        self._woken.set()

    def run_forever(self) -> None:
        while True:
            # Cleared before looking, so a run queued meanwhile is not missed.
            self._woken.clear()
            try:
                self.run_queued()
            except Exception:
                # Keep going, or one bad extension would stop every later check.
                # The pause stops a lasting problem from filling the log.
                log.exception("A check failed unexpectedly")
                time.sleep(config.WORKER_RETRY_SECONDS)
                continue
            self._woken.wait()

    def run_queued(self) -> None:
        """Do every waiting check, oldest first."""
        while run_id := next_queued_run(self.database):
            try:
                self._run_check(run_id)
            except RejectedUpload as rejection:
                # Already stored as the run's error by open_run.
                log.info("Check %s was rejected: %s", run_id, rejection.message)

    def _run_check(self, run_id: str) -> None:
        with open_run(self.database, self.upload_dir, run_id) as extensions:
            findings = _check_files(extensions)
            # Browser runs arrive in Phase 4 and scoring in Phase 5.
            complete_run(self.database, run_id, Scope.FILES_ONLY, findings)


def _check_files(
    extensions: dict[FileRole, ExtractedExtension],
) -> tuple[Finding, ...]:
    if FileRole.SINGLE in extensions:
        return list_abilities(analyse_files(extensions[FileRole.SINGLE]))
    return compare_files(
        _analyse_version(extensions[FileRole.OLD]),
        _analyse_version(extensions[FileRole.NEW]),
    )


def _analyse_version(extension: ExtractedExtension) -> FileAnalysis:
    try:
        return analyse_files(extension)
    except RejectedUpload as rejection:
        # An update check has two files, so say which one it was.
        raise RejectedUpload(
            rejection.code,
            f"{extension.role.capitalize()} version: {rejection.message}",
        ) from None
