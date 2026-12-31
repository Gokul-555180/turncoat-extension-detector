"""One browser run, started by runner.py inside a private Linux network.

`unshare` gives this program its own network, process list and view of the
file system. Everything it starts ends when it ends.
"""

import json
import logging
import os
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from backend import config
from backend.capture.recorder import TrafficRecorder
from backend.capture.recording import Recording
from backend.models import Decoys
from backend.sandbox.browser import do_actions, find_sandbox_problem, open_browser
from backend.sandbox.errors import BrowserRunFailed
from backend.sandbox.network import DeadEnd, build_dead_end, write_name_settings
from backend.sandbox.sites import start_sites

log = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    threading.Thread(target=_end_with_turncoat, daemon=True).start()
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    folder = Path(job["folder"])
    build_wall(folder)
    if job["kind"] == "check_wall":
        return
    if job["kind"] == "check_browser":
        check_browser(folder)
        return
    run(
        folder,
        Path(job["extension"]) if job["extension"] else None,
        Decoys(**job["decoys"]),
        job["wait_seconds"],
    )


def _end_with_turncoat() -> None:
    """Stop at once when Turncoat ends, however it ends."""
    os.read(sys.stdin.fileno(), 1)  # returns only when the other side is closed
    os._exit(1)


def build_wall(folder: Path) -> None:
    """Cut every way out. Stops with an error if any step is not possible."""
    routes = Path("/proc/net/route").read_text().splitlines()[1:]
    if os.getpid() != 1 or routes:
        raise RuntimeError("Not inside a private network. Start this with runner.py.")
    build_dead_end()
    settings = Path("/etc/resolv.conf").resolve()
    # System services listen here, some of which would look up names outside.
    _mount("-t", "tmpfs", "tmpfs", "/run")
    # Temporary files vanish with the wall. Chromium also needs a short path.
    os.environ["TMPDIR"] = "/run"
    if not settings.exists():
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.touch()
    own_settings = folder / "resolv.conf"
    write_name_settings(own_settings)
    _mount("--bind", str(own_settings), str(settings))


def _mount(*arguments: str) -> None:
    subprocess.run(["mount", *arguments], check=True)


def check_browser(folder: Path) -> None:
    """Start and stop the browser without an extension."""
    with open_browser(folder) as context:
        context.new_page().goto("about:blank")
        if problem := find_sandbox_problem():
            raise BrowserRunFailed(problem)


def run(
    folder: Path, extension: Path | None, decoys: Decoys, wait_seconds: float
) -> None:
    recording = Recording(folder / "recording.jsonl")
    marker, own_check = secrets.token_hex(16), secrets.token_hex(16)
    recorder = TrafficRecorder(
        recording,
        Path(tempfile.mkdtemp(dir=folder)),
        marker,
        own_check_urls=(
            f"http://localhost:{config.LOGIN_SITE_PORT}/notes?check={own_check}",
            f"https://{own_check}.invalid/",
        ),
    )
    try:
        if extension:
            # An extension starts with the browser, before anything can be
            # checked. So first make sure without one that the sandbox is on.
            check_browser(folder)
        DeadEnd(recording).start()
        start_sites(decoys, recording, marker)
        recorder.start()
        with open_browser(folder, recorder.certificate, extension) as context:
            do_actions(
                context, decoys, recorder, recording, extension is not None, wait_seconds
            )
        recorder.stop()
    except BrowserRunFailed as failure:
        recording.fail(failure.message)
    except Exception:
        log.exception("The browser run failed")
        recording.fail("The browser stopped unexpectedly.")
    recording.finish()


if __name__ == "__main__":
    main()
