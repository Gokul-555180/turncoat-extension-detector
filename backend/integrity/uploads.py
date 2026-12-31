"""Receives a ZIP and proves it is the file the browser read."""

import hashlib
import hmac
import os
from io import RawIOBase
from pathlib import Path

from backend import config
from backend.integrity.errors import RejectedUpload, RejectionCode
from backend.integrity.text import clean_file_name
from backend.models import FileRole, StoredUpload


def megabytes(size: int) -> str:
    return f"{size / (1024 * 1024):g} MB"


class IncomingFile(RawIOBase):
    """A temporary file that hashes what it receives and enforces the limit.

    The upload is written here directly, so no other copy is left in the
    system's temporary folder.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = path.open("xb")
        self._hash = hashlib.sha256()
        self._size = 0

    def writable(self) -> bool:
        return True

    def write(self, data: bytes) -> int:
        self._size += len(data)
        if self._size > config.MAX_UPLOAD_BYTES:
            raise RejectedUpload(
                RejectionCode.TOO_LARGE,
                "This file is too large. Each ZIP can be at most"
                f" {megabytes(config.MAX_UPLOAD_BYTES)}.",
            )
        self._hash.update(data)
        return self._file.write(data)

    def seek(self, offset: int, whence: int = 0) -> int:
        # The form parser rewinds each finished file. Nothing reads it back
        # through this object, so there is nothing to do.
        return 0

    def sha256(self) -> str:
        return self._hash.hexdigest()

    def close(self) -> None:
        self._file.close()
        super().close()


def store_upload(
    incoming: IncomingFile, role: FileRole, original_name: str, browser_sha256: str
) -> StoredUpload:
    """Check the hash, then rename the temporary file into place."""
    incoming.close()
    name = clean_file_name(original_name)
    if not hmac.compare_digest(incoming.sha256(), browser_sha256):
        raise RejectedUpload(
            RejectionCode.HASH_MISMATCH,
            f'"{name}" changed on its way to the server. Please upload it again.',
        )
    path = upload_path(incoming.path.parent, role)
    os.replace(incoming.path, path)
    return StoredUpload(role, name, path, incoming.sha256())


def upload_path(run_folder: Path, role: FileRole) -> Path:
    return run_folder / f"{role}.zip"


def recheck_hash(upload: StoredUpload) -> None:
    """Raise if the stored file no longer matches its recorded hash."""
    try:
        with upload.path.open("rb") as file:
            actual = hashlib.file_digest(file, "sha256").hexdigest()
    except FileNotFoundError:
        actual = ""
    if not hmac.compare_digest(actual, upload.sha256):
        raise RejectedUpload(
            RejectionCode.HASH_MISMATCH,
            f'"{upload.original_name}" changed after it was uploaded, so it was'
            " not analysed. Please upload it again.",
        )
