"""Looks for risky patterns in an extension's code, as text only.

Nothing is executed. Every match is a lead, not proof, and a determined author
can write code that none of these patterns recognise.

The files are hostile, so every repeat in a pattern is limited. No input can
then make a pattern take very long.
"""

import json
import re
from collections import deque
from collections.abc import Callable, Iterator
from pathlib import Path
from urllib.parse import unquote

from backend import config
from backend.analysis.manifest import load_json
from backend.models import Category, CodeSignal, Manifest

# Skipped only if the content is binary too, and the manifest does not run it.
# Pictures and fonts often contain addresses of licences and tools.
MEDIA_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".bmp"}
    | {".woff", ".woff2", ".ttf", ".otf", ".eot"}
    | {".mp3", ".mp4", ".wav", ".ogg", ".webm", ".pdf"}
)
CONTROL_BYTES = bytes(set(range(32)) - set(b"\t\n\r\f"))

# A position in the text, a title and an excerpt.
Match = tuple[int, str, str]

DYNAMIC_CODE = re.compile(
    r"(?<![\w$])(?:eval\s{0,20}(?:\?\.\s{0,20})?(?:\)\s{0,20})?\("
    r"|new\s{1,20}Function\s{0,20}\()"
)

URL = r"""(?:https?|wss?):(?:\\?/){2}"""
# In HTML, an address may also start with // alone.
REMOTE_CODE = re.compile(
    rf"""<script\b[^>]{{0,500}}?\bsrc\s{{0,20}}=\s{{0,20}}["']?\s{{0,20}}(?:{URL}|//)"""
    rf"""|\b(?:import|importScripts|Worker)\s{{0,20}}\([^)]{{0,300}}?["'`]{URL}"""
    rf"""|\b(?:import|from)\s{{0,20}}["']{URL}"""
    rf"""|\.src\s{{0,20}}=\s{{0,20}}["'`]{URL}[^"'`\s]{{1,300}}\.m?js\b""",
    re.IGNORECASE,
)

SERVER = re.compile(
    r"""(?<![\w])(https?|wss?):(?:\\?/){2}([^\s"'`<>\\/?#]{1,300})""", re.IGNORECASE
)
HOST = re.compile(r"\[[0-9a-f:.]{2,45}\]|[\w.*-]{1,253}")
DEFAULT_PORTS = {"http": 80, "ws": 80, "https": 443, "wss": 443}
# Fixed names that XML and SVG use. They look like addresses but are not visited.
NAMESPACES = re.compile(
    r"http://www\.w3\.org/(?:1999/xhtml|1999/xlink|2000/svg|2000/xmlns/?"
    r"|1998/Math/MathML|XML/1998/namespace)(?![\w/?#.-])"
)

GENERATED_NAME = re.compile(r"\b_0x[0-9a-f]{2,12}\b", re.IGNORECASE)
# Only letters and digits. Nobody needs to escape those, while other characters
# are often escaped for good reasons.
ESCAPED_LETTER = re.compile(
    r"\\(?:x|u00)(?:3[0-9]|[46][1-9a-f]|[57][0-9a])", re.IGNORECASE
)
SYMBOLS_ONLY = re.compile(r"[\[\]()!+]{200}")

ALARM = re.compile(r"\balarms\s{0,20}\.\s{0,20}create\s{0,20}\(")
NUMBER = r"[0-9][0-9_]{0,19}(?:\.[0-9]{1,9})?(?:e[0-9]{1,2})?"
TIMER = re.compile(r"\bset(?:Timeout|Interval)\b")
# Every bracket, with the timer before it or the last number inside it.
BRACKET = re.compile(
    rf"(?P<timer>\bset(?:Timeout|Interval)\s{{0,20}})?\("
    rf"|(?:,\s{{0,20}}(?P<delay>{NUMBER}(?:\s{{0,5}}\*\s{{0,5}}{NUMBER}){{0,6}})"
    rf"\s{{0,20}},?\s{{0,20}})?\)"
)
MAX_NESTED_BRACKETS = 10_000
NOW = (
    r"(?:Date\s{0,5}\.\s{0,5}now\s{0,5}\(\s{0,5}\)"
    r"|new\s{1,5}Date\b(?:\s{0,5}\(\s{0,5}\))?"
    r"(?:\s{0,5}\.\s{0,5}(?:getTime|valueOf)\s{0,5}\(\s{0,5}\))?)"
)
FIXED_DATE = (
    r"(?:[0-9]{12,13}\b|\+?\s{0,5}new\s{1,5}Date\s{0,5}\(\s{0,5}[\"'`0-9]"
    r"|Date\s{0,5}\.\s{0,5}(?:parse|UTC)\s{0,5}\(\s{0,5}[\"'`0-9])"
)
DATE_CHECK = re.compile(
    rf"{NOW}\s{{0,5}}[<>]=?\s{{0,5}}{FIXED_DATE}"
    rf"|\b[0-9]{{12,13}}\s{{0,5}}[<>]=?\s{{0,5}}\+?\s{{0,5}}{NOW}"
)


def scan_code(
    root: Path, manifest: Manifest
) -> tuple[tuple[CodeSignal, ...], frozenset[Category]]:
    """Return what was found, and the types that had too many matches to read."""
    found: dict[tuple[Category, str], CodeSignal] = {}
    counts = dict.fromkeys(CHECKS, 0)
    for path, text in _read_texts(root, manifest):
        for category, check in CHECKS.items():
            line, position = 1, 0
            for start, title, excerpt in check(text):
                counts[category] += 1
                if counts[category] > config.MAX_MATCHES_PER_TYPE:
                    break
                # Counted from the last match, not from the start each time.
                # A match can also come from before the last one.
                if start >= position:
                    line += text.count("\n", position, start)
                else:
                    line -= text.count("\n", start, position)
                position = start
                signal = CodeSignal(category, title, excerpt, path, line)
                found.setdefault((category, excerpt), signal)
    truncated = {c for c, n in counts.items() if n > config.MAX_MATCHES_PER_TYPE}
    return tuple(found.values()), frozenset(truncated)


def _read_texts(root: Path, manifest: Manifest) -> Iterator[tuple[str, str]]:
    """Yield the path and content of every file that is or may be code."""
    named = {name.casefold() for name in manifest.scripts}
    for file in sorted(root.rglob("*")):
        if not file.is_file():
            continue
        path = file.relative_to(root).as_posix()
        if path == "manifest.json":
            yield path, _manifest_text(file)
            continue
        content = file.read_bytes()
        may_be_media = file.suffix.lower() in MEDIA_SUFFIXES
        if may_be_media and path.casefold() not in named and _is_binary(content):
            continue
        yield path, decode(content)


def _manifest_text(file: Path) -> str:
    """The manifest without its website patterns, which are not servers."""

    def without_patterns(value: object) -> object:
        if isinstance(value, dict):
            return {
                key: without_patterns(item)
                for key, item in value.items()
                if not key.endswith(("matches", "permissions"))
            }
        if isinstance(value, list):
            return [without_patterns(item) for item in value]
        return value

    return json.dumps(without_patterns(load_json(file)), ensure_ascii=False)


def _is_binary(content: bytes) -> bool:
    controls = len(content) - len(content.translate(None, CONTROL_BYTES))
    return controls > len(content) // 100


def decode(content: bytes) -> str:
    """Return a file's text, however it is stored. Never fails."""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", "replace")
    # Without the zero bytes, UTF-16 text that has no marker is readable too.
    return content.replace(b"\0", b"").decode("utf-8-sig", "replace")


def _excerpt(text: str, start: int, end: int) -> str:
    """The match with a little of the line around it."""
    before = text[max(0, start - 30) : start].rpartition("\n")[2]
    after = text[end : end + 60].partition("\n")[0]
    return " ".join(f"{before}{text[start:end]}{after}".split())


def _find(pattern: re.Pattern[str], title: str, text: str) -> Iterator[Match]:
    for match in pattern.finditer(text):
        yield match.start(), title, _excerpt(text, *match.span())


def _find_dynamic_code(text: str) -> Iterator[Match]:
    return _find(DYNAMIC_CODE, "Can run text as code", text)


def _find_remote_code(text: str) -> Iterator[Match]:
    return _find(REMOTE_CODE, "Loads code from a server", text)


def _find_servers(text: str) -> Iterator[Match]:
    seen = set()
    for match in SERVER.finditer(text):
        written = match.groups()
        if written in seen or NAMESPACES.match(text, match.start()):
            continue
        seen.add(written)
        address = read_address(*written)
        if address and address not in seen:
            seen.add(address)
            yield match.start(), "Server address in the code", address


def read_address(scheme: str, authority: str) -> str | None:
    """Return host:port, with * for a part that the code fills in later."""
    authority = re.sub(r"\$\{[^}]{0,300}\}?", "*", authority)
    host_and_port = unquote(authority.rpartition("@")[2]).lower()
    match = HOST.match(host_and_port)
    if match is None:
        return None
    host = match[0].rstrip(".")
    if not host.strip("*.-"):
        return None  # nothing is known about it
    rest = host_and_port[match.end() :]
    port = re.match(r":(\d{1,5}|\*)", rest)
    return f"{host}:{port[1] if port else DEFAULT_PORTS[scheme.lower()]}"


def _find_obfuscation(text: str) -> Iterator[Match]:
    """At most one match of each kind for a file, with how many there were.

    The number and the sample also show whether the code changed in an update.
    """
    for pattern, least, what in (
        (GENERATED_NAME, config.MIN_OBFUSCATED_NAMES, "generated names"),
        (ESCAPED_LETTER, config.MIN_ESCAPED_LETTERS, "escaped letters or digits"),
    ):
        first = pattern.search(text)
        count = sum(1 for _ in pattern.finditer(text)) if first else 0
        if first and count >= least:
            sample = _excerpt(text, *first.span())
            yield first.start(), "Obfuscated code", f"{count} {what}: {sample}"
    symbols = SYMBOLS_ONLY.search(text)
    if symbols:
        yield symbols.start(), "Obfuscated code", "Code written only with []()!+"


def _find_delays(text: str) -> Iterator[Match]:
    matches = [
        _find(ALARM, "Sets an alarm to run code later", text),
        _find_long_timers(text),
        _find(DATE_CHECK, "Compares the time with a fixed date", text),
    ]
    for kind in matches:
        yield from kind


def _find_long_timers(text: str) -> Iterator[Match]:
    """Match each bracket with its partner, to find the delay of each timer."""
    if not TIMER.search(text):
        return
    # Where each open bracket's timer starts, or None if it is not a timer.
    # Limited, so that millions of open brackets cannot fill the memory.
    opened: deque[int | None] = deque(maxlen=MAX_NESTED_BRACKETS)
    for bracket in BRACKET.finditer(text):
        if bracket[0].endswith("("):
            opened.append(None if bracket["timer"] is None else bracket.start())
            continue
        start = opened.pop() if opened else None
        if start is None or bracket["delay"] is None:
            continue
        delay = 1.0
        for factor in bracket["delay"].split("*"):
            delay *= float(factor.strip().replace("_", ""))
        if delay >= config.LONG_DELAY_MS:
            shown = f"{TIMER.match(text, start)[0]}(…{bracket[0]}"
            yield start, "Waits a long time before running code", shown


CHECKS: dict[Category, Callable[[str], Iterator[Match]]] = {
    Category.DYNAMIC_CODE: _find_dynamic_code,
    Category.OBFUSCATED_CODE: _find_obfuscation,
    Category.REMOTE_CODE: _find_remote_code,
    Category.HARDCODED_SERVER: _find_servers,
    Category.DELAYED_ACTIVATION: _find_delays,
}
