"""Reads what an extension's manifest asks for.

A field that is not in the expected form fails the check. Treating it as "no
permissions" would make a damaged or hostile manifest look harmless.
"""

import json
import re
from pathlib import Path

from backend import config
from backend.integrity.errors import RejectedUpload, RejectionCode
from backend.models import Manifest

MESSAGE = re.compile(r"__MSG_([A-Za-z0-9_@]{1,200})__")
# Used to build a path, so nothing that could leave the folder is allowed.
LOCALE = re.compile(r"[A-Za-z0-9_-]{1,35}")


def _malformed(message: str) -> RejectedUpload:
    return RejectedUpload(
        RejectionCode.UNSUPPORTED_EXTENSION, f"manifest.json: {message}"
    )


def load_json(path: Path) -> dict[str, object]:
    """Read a JSON object. Raise ValueError if it is anything else."""
    if path.stat().st_size > config.MAX_MANIFEST_BYTES:
        raise ValueError(f"{path.name} is too large")
    try:
        content = json.loads(path.read_bytes().decode("utf-8-sig"))
    except RecursionError:
        raise ValueError(f"{path.name} is nested too deeply") from None
    if not isinstance(content, dict):
        raise ValueError(f"{path.name} is not an object")
    return content


def read_manifest(root: Path) -> Manifest:
    try:
        content = load_json(root / "manifest.json")
    except ValueError:
        raise _malformed("this is not a valid extension manifest.") from None

    messages = _load_messages(root, content.get("default_locale"))
    description = content.get("description", "")
    if not isinstance(description, str):
        raise _malformed('"description" must be text.')
    matches, scripts = _read_content_scripts(content)
    background = content.get("background")
    if isinstance(background, dict) and isinstance(
        background.get("service_worker"), str
    ):
        scripts.add(background["service_worker"])

    return Manifest(
        name=_translate(str(content.get("name", "")), messages),
        version=str(content.get("version", "")),
        description=_translate(description, messages),
        permissions=_read_list(content, "permissions"),
        optional_permissions=_read_list(content, "optional_permissions"),
        host_permissions=_read_list(content, "host_permissions"),
        optional_host_permissions=_read_list(content, "optional_host_permissions"),
        content_script_matches=frozenset(matches),
        scripts=frozenset(name.removeprefix("./").lstrip("/") for name in scripts),
    )


def _read_list(content: dict[str, object], field: str) -> frozenset[str]:
    values = content.get(field, [])
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise _malformed(f'"{field}" must be a list of text values.')
    return frozenset(values)


def _read_content_scripts(content: dict[str, object]) -> tuple[set[str], set[str]]:
    """Return the website patterns and the script files."""
    entries = content.get("content_scripts", [])
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise _malformed('"content_scripts" must be a list of objects.')
    matches: set[str] = set()
    scripts: set[str] = set()
    for entry in entries:
        if "matches" not in entry:
            raise _malformed('every content script must have "matches".')
        matches |= _read_list(entry, "matches")
        scripts |= _read_list(entry, "js")
    return matches, scripts


def _load_messages(root: Path, locale: object) -> dict[str, str]:
    """Load the translations that a name such as __MSG_appName__ refers to."""
    if not isinstance(locale, str) or not LOCALE.fullmatch(locale):
        return {}
    try:
        content = load_json(root / "_locales" / locale / "messages.json")
    except (OSError, ValueError):
        # The name then stays as __MSG_…__. That can only add a warning.
        return {}
    return {
        key.casefold(): entry["message"]
        for key, entry in content.items()
        if isinstance(entry, dict) and isinstance(entry.get("message"), str)
    }


def _translate(text: str, messages: dict[str, str]) -> str:
    # Only the start is used. Many references to one long message would
    # otherwise grow into a very large text.
    return MESSAGE.sub(
        lambda match: messages.get(match[1].casefold(), match[0])[:1000], text[:10_000]
    )
