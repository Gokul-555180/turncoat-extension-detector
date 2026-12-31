"""What a website pattern such as https://*.example.com/* covers."""

import re

ALL_URLS = "<all_urls>"
PATTERN = re.compile(r"(\*|[a-z][a-z0-9+.-]*)://([^/]*)(/.*)?", re.IGNORECASE | re.DOTALL)


def is_website_pattern(text: str) -> bool:
    return text == ALL_URLS or "://" in text


def is_all_websites(pattern: str) -> bool:
    """The one rule for this, used for permissions and content scripts alike.

    The host must be exactly "*". The scheme, port and path do not matter.
    """
    if pattern == ALL_URLS:
        return True
    match = PATTERN.fullmatch(pattern)
    return match is not None and match[2].split(":")[0] == "*"


def covers(wide: str, narrow: str) -> bool:
    """Whether an all-websites pattern already includes everything in another."""
    if wide in (ALL_URLS, narrow):
        return True
    outer, inner = PATTERN.fullmatch(wide), PATTERN.fullmatch(narrow)
    if not outer or not inner or outer[2] != "*" or outer[3] != "/*":
        return False
    schemes = {"http", "https"} if outer[1] == "*" else {outer[1].lower()}
    wanted = {"http", "https"} if inner[1] == "*" else {inner[1].lower()}
    return wanted <= schemes
