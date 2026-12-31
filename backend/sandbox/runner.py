"""Runs extensions behind the wall, one browser run at a time."""

import json
import logging
import os
import secrets
import signal
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from backend import config
from backend.capture.recording import read_recording
from backend.integrity.cleanup import delete_browser_files
from backend.models import (
    BrowserRun,
    BrowserRuns,
    Capture,
    Decoys,
    ExtractedExtension,
    FileRole,
)
from backend.sandbox.errors import BrowserRunFailed

log = logging.getLogger(__name__)

# A private user, network, file system view and process list. The last two
# options end everything inside as soon as this command ends.
UNSHARE = ("unshare", "-Urnm", "--pid", "--fork", "--kill-child", "--mount-proc")
# Nothing else of Turncoat's environment is passed on, as it may hold secrets.
PASSED_ON = ("PATH", "HOME", "LANG", "PLAYWRIGHT_BROWSERS_PATH", "TURNCOAT_CHROMIUM")

STOP_SECONDS = 5

NAMES = {
    BrowserRun.BASELINE: "clean browser",
    BrowserRun.OLD: "old version",
    BrowserRun.NEW: "new version",
}


def run_extensions(
    extensions: dict[FileRole, ExtractedExtension], folder: Path
) -> BrowserRuns:
    """Run both versions, or a clean browser and the only version.

    Both runs get the same steps and the same decoys. Raise BrowserRunFailed
    if either did not finish, unless an extension avoided being recorded.
    """
    if FileRole.SINGLE in extensions:
        plan = {BrowserRun.BASELINE: None, BrowserRun.NEW: extensions[FileRole.SINGLE]}
    else:
        plan = {
            BrowserRun.OLD: extensions[FileRole.OLD],
            BrowserRun.NEW: extensions[FileRole.NEW],
        }
    decoys = make_decoys()
    captures = []
    for browser_run, extension in plan.items():
        capture = run_browser(browser_run, extension, decoys, folder)
        captures.append(capture)
        # Avoiding the recorder is a result to keep, and often causes the error.
        if capture.error and not any(done.bypasses for done in captures):
            raise BrowserRunFailed(
                f"The test run of the {NAMES[browser_run]} failed: {capture.error}"
            )
    return BrowserRuns(decoys, tuple(captures))


def make_decoys() -> Decoys:
    return Decoys(
        username=f"decoy-user-{secrets.token_hex(6)}",
        password=f"decoy-pass-{secrets.token_hex(10)}",
        cookie=f"decoy-cookie-{secrets.token_hex(10)}",
    )


def run_browser(
    browser_run: BrowserRun,
    extension: ExtractedExtension | None,
    decoys: Decoys,
    folder: Path,
) -> Capture:
    """Run the scripted actions once in a fresh profile, then delete it.

    `extension` is None only for the baseline run.
    """
    work = folder / f"browser-{browser_run}"
    work.mkdir(mode=0o700)
    try:
        problem = start_wall(
            work,
            config.SANDBOX_TIMEOUT_SECONDS,
            kind="run",
            extension=str(extension.root.resolve()) if extension else None,
            decoys=asdict(decoys),
            wait_seconds=config.SANDBOX_WAIT_SECONDS,
        )
        capture = read_recording(work / "recording.jsonl", browser_run)
    finally:
        delete_browser_files(work)
    if problem and not capture.error:
        problem = None  # it had finished, and only its clean-up went wrong
    return Capture(
        browser_run, capture.requests, problem or capture.error, capture.bypasses
    )


def start_wall(folder: Path, timeout: float, **job: object) -> str | None:
    """Start wall.py in a private network. Return what went wrong, if anything."""
    folder = folder.resolve()
    job_file = folder / "job.json"
    job_file.write_text(json.dumps(job | {"folder": str(folder)}), encoding="utf-8")
    environment = {name: os.environ[name] for name in PASSED_ON if name in os.environ}
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with (folder / "log.txt").open("w+b") as output:
        process = subprocess.Popen(
            [*UNSHARE, sys.executable, "-m", "backend.sandbox.wall", str(job_file)],
            cwd=config.PROJECT_ROOT,
            env=environment,
            stdin=subprocess.PIPE,  # kept open: closing it ends the run
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            code = process.wait(timeout)
        except subprocess.TimeoutExpired:
            return f"It did not finish within {timeout:g} seconds."
        finally:
            _end(process)
        output.seek(0)
        text = output.read()[-4000:].decode(errors="replace")
    if code == 0:
        return None
    log.warning("The sandbox stopped with code %s:\n%s", code, text)
    return "The browser stopped unexpectedly."


def _end(process: subprocess.Popen) -> None:
    # The wall ends itself when this closes. Only then has everything inside it
    # surely ended too, so that nothing writes to its folder any more.
    process.stdin.close()
    try:
        process.wait(STOP_SECONDS)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
