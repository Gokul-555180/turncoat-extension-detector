"""Compares what an extension asks for with what it says it is for.

The name and description are written by the extension's author. A missing word
can therefore raise a warning, but a matching word proves nothing: an author
can add keywords to avoid the warning. A match is never reported, and the
permission itself is always listed either way.
"""

import re

from backend.models import Manifest

ALL_WEBSITES = "access to all websites"

# Beginnings of English words that go with each kind of access. Words of three
# letters or fewer must match exactly, apart from a plural "s".
PURPOSE_WORDS = {
    "cookies": ("cookie", "session", "login", "consent", "privacy", "account"),
    "webRequest": (
        "block", "ad", "request", "network", "privacy", "track", "proxy", "header",
        "filter", "security", "traffic",
    ),
    "scripting": (
        "page", "website", "highlight", "translat", "screenshot", "theme", "dark",
        "style", "css", "script", "autofill", "accessib",
    ),
    "tabs": ("tab", "window", "session"),
    "history": ("history", "visited", "browsing"),
    "clipboardRead": ("clipboard", "paste", "copy"),
    ALL_WEBSITES: (
        "page", "website", "web", "site", "block", "ad", "translat", "highlight",
        "dark", "theme", "password", "autofill", "grammar", "spelling", "screenshot",
        "privacy", "track", "accessib",
    ),
}  # fmt: skip


def is_mentioned(access: str, manifest: Manifest) -> bool:
    text = f"{manifest.name} {manifest.description}".casefold()
    return any(
        word in (start, f"{start}s") if len(start) <= 3 else word.startswith(start)
        for word in re.findall(r"[a-z]+", text)
        for start in PURPOSE_WORDS[access]
    )
