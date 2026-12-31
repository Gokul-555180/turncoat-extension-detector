"""Runs queued checks in the background, one at a time."""

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from backend import config
from backend.analysis.files import analyse_files, compare_files, list_abilities
from backend.capture.monitoring import monitoring_findings
from backend.capture.summary import summarise_requests
from backend.integrity.cleanup import run_folder
from backend.integrity.errors import RejectedUpload
from backend.models import (
    BrowserRuns,
    ExtractedExtension,
    FileAnalysis,
    FileRole,
    Finding,
    Scope,
)
from backend.runs import complete_run, next_queued_run, open_run
from backend.sandbox.errors import BrowserRunFailed, SandboxUnavailable
from backend.sandbox.machine import run_in_sandbox

log = logging.getLogger(__name__)

Extensions = dict[FileRole, ExtractedExtension]

NOT_RUN = (
    "Only the files were checked. The extension was not run, because this computer"
    " cannot do that safely. "
)
NOT_COMPARED = (
    "The extension was run and its traffic was recorded, but Turncoat does not"
    " compare or score behaviour yet. The findings about behaviour are not complete."
)
AVOIDED = (
    "Incomplete: the extension sent traffic around Turncoat's recorder, so this"
    " check cannot show everything it did."
)


class Worker:
    def __init__(
        self,
        database: Path,
        upload_dir: Path,
        run_browsers: Callable[[Extensions, Path], BrowserRuns] = run_in_sandbox,
    ) -> None:
        self.database = database
        self.upload_dir = upload_dir
        self._run_browsers = run_browsers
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
            except (RejectedUpload, BrowserRunFailed) as known:
                # Already stored as the run's error by open_run.
                log.info("Check %s failed: %s", run_id, known.message)

    def _run_check(self, run_id: str) -> None:
        with open_run(self.database, self.upload_dir, run_id) as extensions:
            findings = _check_files(extensions)
            try:
                runs = self._run_browsers(
                    extensions, run_folder(self.upload_dir, run_id)
                )
            except SandboxUnavailable as reason:
                complete_run(
                    self.database,
                    run_id,
                    Scope.FILES_ONLY,
                    findings,
                    notice=NOT_RUN + " ".join(reason.problems),
                )
                return
            avoided = any(capture.bypasses for capture in runs.captures)
            complete_run(
                self.database,
                run_id,
                # Comparing behaviour and scoring arrive in Phase 5.
                Scope.INCOMPLETE if avoided else Scope.FILES_ONLY,
                findings + monitoring_findings(runs.captures, runs.decoys),
                notice=AVOIDED if avoided else NOT_COMPARED,
                requests=tuple(
                    request
                    for capture in runs.captures
                    for request in summarise_requests(capture, runs.decoys)
                ),
            )


def _check_files(extensions: Extensions) -> tuple[Finding, ...]:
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
