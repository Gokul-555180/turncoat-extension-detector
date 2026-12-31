"""Start the backend with: python -m backend"""

import logging
import os
import re
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

from backend import config, create_app
from backend.lock import AlreadyRunning, lock_instance
from backend.runs import clear_expired, clear_leftovers
from backend.sandbox.machine import find_problems
from backend.worker import Worker

log = logging.getLogger(__name__)


def clean_up_regularly(database: Path, upload_dir: Path) -> None:
    while True:
        time.sleep(config.CLEANUP_INTERVAL_SECONDS)
        try:
            clear_expired(database, upload_dir)
        except Exception:
            # Keep going, or one temporary problem would stop all cleanup.
            log.exception("Cleaning up old uploads failed")


def read_port() -> int:
    """Return the backend's port, or stop with a message if it is not valid."""
    # The port can be changed because macOS often uses 5000 for AirPlay.
    value = os.environ.get("TURNCOAT_PORT")
    if value is None:
        return config.BACKEND_PORT
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
        sys.exit(
            f"TURNCOAT_PORT must be a whole number from 1 to 65535, not {value!r}."
        )
    return int(value)


def warn_if_not_ready() -> None:
    """Say early that extensions cannot be run, not only in the first result."""
    if problems := find_problems():
        log.warning(
            "Extensions cannot be run on this computer, so only files will be checked."
            " %s",
            " ".join(problems),
        )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    port = read_port()
    try:
        lock = lock_instance(config.INSTANCE_DIR)
    except AlreadyRunning:
        sys.exit("Turncoat is already running. Stop the other copy first.")

    with closing(lock):
        app = create_app(port=port)
        folders = app.config["DATABASE"], app.config["UPLOAD_DIR"]
        clear_leftovers(*folders)
        threading.Thread(target=clean_up_regularly, args=folders, daemon=True).start()
        worker = Worker(*folders)
        app.config["ON_RUN_QUEUED"] = worker.wake
        threading.Thread(target=worker.run_forever, daemon=True).start()
        threading.Thread(target=warn_if_not_ready, daemon=True).start()
        app.run(host=config.HOST, port=port)


if __name__ == "__main__":
    main()
