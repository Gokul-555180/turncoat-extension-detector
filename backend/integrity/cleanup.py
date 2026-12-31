"""The only code that deletes files.

Every run has one folder, directly inside the upload folder and named by
Turncoat. Nothing else is ever deleted.
"""

import logging
import re
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

RUN_ID = re.compile(r"[0-9a-f]{32}")
BROWSER_FOLDER = re.compile(r"browser-[a-z]+")

# Folders that could not be deleted yet. Kept in memory only, because startup
# deletes every leftover anyway.
_undeleted: set[Path] = set()


def run_folder(upload_dir: Path, run_id: str) -> Path:
    """Return a run's folder. Raise if the ID could point anywhere else."""
    if not RUN_ID.fullmatch(run_id):
        raise ValueError(f"Not a run ID: {run_id!r}")
    if upload_dir.is_symlink() or upload_dir.is_junction():
        raise RuntimeError(f"{upload_dir} is a link. It must be a normal folder.")
    return upload_dir / run_id


def delete_run_files(upload_dir: Path, run_id: str) -> bool:
    """Delete one run's files. Return False if something could not be deleted."""
    folder = run_folder(upload_dir, run_id)
    try:
        if folder.is_symlink():
            folder.unlink()  # removes the link, never what it points to
        elif folder.exists():
            shutil.rmtree(folder)  # does not follow links either
    except OSError as error:
        log.error("Could not delete the files of run %s: %s", run_id, error)
        _undeleted.add(folder)
        return False
    _undeleted.discard(folder)
    return True


def delete_browser_files(folder: Path) -> None:
    """Delete one browser's profile and recording, inside a run's folder.

    If this fails, the files still go when the run's own folder is deleted.
    """
    if not RUN_ID.fullmatch(folder.parent.name) or not BROWSER_FOLDER.fullmatch(
        folder.name
    ):
        raise ValueError(f"Not a browser folder: {folder}")
    try:
        shutil.rmtree(folder)
    except OSError as error:
        log.error("Could not delete %s yet: %s", folder, error)


def retry_failed_deletions(upload_dir: Path) -> None:
    """Try again to delete files that were in use, rejected uploads included.

    Only folders whose deletion already failed are touched, never an upload
    that is still arriving.
    """
    for folder in list(_undeleted):
        if folder.parent == upload_dir:
            delete_run_files(upload_dir, folder.name)


def stored_run_ids(upload_dir: Path) -> list[str]:
    """List the runs that still have files."""
    if not upload_dir.exists():
        return []
    return [item.name for item in upload_dir.iterdir() if RUN_ID.fullmatch(item.name)]
