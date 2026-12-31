from pathlib import Path
from typing import BinaryIO

from backend.models import FileRole, StoredUpload


def store_upload(
    stream: BinaryIO,
    role: FileRole,
    original_name: str,
    browser_sha256: str,
    upload_dir: Path,
) -> StoredUpload:
    """Write to a temporary file, check the hash, then rename into place."""
    raise NotImplementedError("Phase 2: safe upload")


def recheck_hash(upload: StoredUpload) -> None:
    """Raise if the stored file no longer matches its recorded hash."""
    raise NotImplementedError("Phase 2: safe upload")
