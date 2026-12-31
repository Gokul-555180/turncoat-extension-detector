"""Reduces a recording to the part that may be stored."""

import re
from base64 import b64encode, urlsafe_b64encode
from urllib.parse import quote, unquote, unquote_to_bytes

from backend import config
from backend.integrity.text import clean_text
from backend.models import Capture, Decoys, ObservedRequest, RequestSummary

MASK = "[decoy]"


def summarise_requests(capture: Capture, decoys: Decoys) -> tuple[RequestSummary, ...]:
    """Drop headers, bodies and query strings, and mask decoys in host and path."""
    return tuple(
        RequestSummary(
            browser_run=request.browser_run,
            sequence=request.sequence,
            method=clean_text(request.method),
            scheme=clean_text(request.url.split("://")[0].lower()),
            host=mask_decoys(request.host, decoys),
            port=request.port,
            path=mask_decoys(_path(request.url), decoys),
            decoy_seen=_has_decoy(request, decoys),
        )
        for request in capture.requests
    )


def mask_decoys(text: str, decoys: Decoys) -> str:
    """Hide decoy data, and make the rest safe to store."""
    masked = _pattern(decoys).sub(MASK, text)
    if _pattern(decoys).search(unquote(masked)):
        masked = MASK  # written with unusual %-codes, so hide all of it
    return clean_text(masked)


def _path(url: str) -> str:
    # Not urlsplit, which raises on some addresses that a browser accepts.
    rest = url.split("://", 1)[-1]
    start = re.search(r"[/?#]", rest)
    return re.split(r"[?#]", rest[start.start() :])[0] if start else ""


def _has_decoy(request: ObservedRequest, decoys: Decoys) -> bool:
    headers = request.headers
    if request.host in config.LOCAL_HOSTS:
        # The browser itself adds the login site's cookie to every request to
        # this computer, whatever the port.
        headers = re.sub(r"(?im)^cookie:.*$", "", headers)
    sent = b"\n".join([request.url.encode(), headers.encode(), request.body])
    pattern = _pattern(decoys)
    return any(
        pattern.search(data.decode("latin-1")) is not None
        for data in (sent, unquote_to_bytes(sent))
    )


def _pattern(decoys: Decoys) -> re.Pattern[str]:
    """Match each decoy as plain text, with %-codes or as Base64.

    Letter case is ignored, because host names lose it.
    """
    forms = {
        form
        for secret in (decoys.username, decoys.password, decoys.cookie)
        for form in (secret, quote(secret, safe=""), *_base64_forms(secret))
    }
    longest_first = sorted(forms, key=len, reverse=True)
    return re.compile("|".join(map(re.escape, longest_first)), re.IGNORECASE)


def _base64_forms(secret: str) -> set[str]:
    """Return how a secret can appear inside a longer Base64 text.

    Base64 works on groups of three bytes, so the result depends on where in a
    group the secret starts. Letters shared with neighbouring bytes are cut off.
    """
    forms = set()
    for before in range(3):
        data = bytes(before) + secret.encode()
        first = (0, 2, 3)[before]
        for encode in (b64encode, urlsafe_b64encode):
            text = encode(data).decode().rstrip("=")
            forms.add(text[first : len(text) - (len(data) % 3 > 0)])
    return forms
