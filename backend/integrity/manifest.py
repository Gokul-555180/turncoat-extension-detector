"""The few manifest checks needed to accept an upload.

backend/analysis/manifest.py reads the rest once the files are unpacked.
"""

import json
import re
from pathlib import Path

from backend import config
from backend.integrity.archive import read_file
from backend.integrity.errors import RejectedUpload, RejectionCode
from backend.integrity.text import clean_text
from backend.models import ExtensionIdentity

# Chrome's own rule: one to four numbers separated by dots.
VERSION = re.compile(r"[0-9]{1,5}(\.[0-9]{1,5}){0,3}")


def _unsupported(message: str) -> RejectedUpload:
    return RejectedUpload(RejectionCode.UNSUPPORTED_EXTENSION, message)


def read_identity(archive: Path) -> ExtensionIdentity:
    """Return the name and version of a Manifest V3 extension."""
    content = read_file(archive, "manifest.json", config.MAX_MANIFEST_BYTES)
    if content is None:
        raise _unsupported(
            "This ZIP has no manifest.json at its top level. Zip the contents of"
            " the extension's folder, not the folder itself."
        )
    try:
        manifest = json.loads(content.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise _unsupported("manifest.json is not valid JSON.") from None
    if not isinstance(manifest, dict):
        raise _unsupported("manifest.json is not a valid extension manifest.")

    manifest_version = manifest.get("manifest_version")
    if type(manifest_version) is not int or manifest_version != 3:
        raise _unsupported("Only Manifest V3 extensions are supported.")
    name, version = manifest.get("name"), manifest.get("version")
    if not isinstance(name, str) or not name.strip():
        raise _unsupported("manifest.json has no extension name.")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise _unsupported("manifest.json has no valid version number.")
    return ExtensionIdentity(clean_text(name), version)
