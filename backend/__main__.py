"""Start the backend with: python -m backend"""

import logging
import os
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

from backend import config, create_app
from backend.lock import AlreadyRunning, lock_instance
from backend.runs import clear_expired, clear_leftovers

log = logging.getLogger(__name__)


def clean_up_regularly(database: Path, upload_dir: Path) -> None:
    while True:
        time.sleep(config.CLEANUP_INTERVAL_SECONDS)
        try:
            clear_expired(database, upload_dir)
        except Exception:
            # Keep going, or one temporary problem would stop all cleanup.
            log.exception("Cleaning up old uploads failed")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    # The port can be changed because macOS often uses 5000 for AirPlay.
    port = int(os.environ.get("TURNCOAT_PORT", config.BACKEND_PORT))
    try:
        lock = lock_instance(config.INSTANCE_DIR)
    except AlreadyRunning:
        sys.exit("Turncoat is already running. Stop the other copy first.")

    with closing(lock):
        app = create_app(port=port)
        folders = app.config["DATABASE"], app.config["UPLOAD_DIR"]
        clear_leftovers(*folders)
        threading.Thread(target=clean_up_regularly, args=folders, daemon=True).start()
        app.run(host=config.HOST, port=port)


if __name__ == "__main__":
    main()
