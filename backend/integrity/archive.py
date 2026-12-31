from pathlib import Path

from backend.models import ExtractedExtension, StoredUpload


def extract_archive(upload: StoredUpload, destination: Path) -> ExtractedExtension:
    """Check every entry, then unpack. Raise on any problem; never skip a file."""
    raise NotImplementedError("Phase 2: archive checks")
