"""The recording of one browser run: one JSON line for each thing that happened.

It is written inside the sandbox and read outside it. Each line is written at
once, so a run that is stopped early still shows what was seen.
"""

import json
import threading
from base64 import b64decode, b64encode
from datetime import UTC, datetime
from pathlib import Path

from backend import config
from backend.models import BrowserRun, Capture, ObservedRequest

UNFINISHED = "The browser run stopped before it finished."
TOO_MUCH = "The extension sent more traffic than Turncoat can record."


class Recording:
    """Writes a recording. Safe to use from several threads."""

    def __init__(self, path: Path) -> None:
        self._file = path.open("x", encoding="utf-8")
        self._lock = threading.Lock()
        self._requests = 0
        self._bytes = 0
        self._bypasses: set[str] = set()

    def add_request(
        self,
        method: str,
        url: str,
        host: str,
        port: int,
        headers: str = "",
        body: bytes = b"",
        stubbed: bool = True,
    ) -> None:
        with self._lock:
            self._requests += 1
            self._bytes += len(url) + len(headers) + len(body)
            if (
                self._requests > config.MAX_RECORDED_REQUESTS
                or self._bytes > config.MAX_RECORDED_BYTES
            ):
                self._write("error", message=TOO_MUCH)
                return
            self._write(
                "request",
                observed_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                method=method,
                url=url,
                host=host,
                port=port,
                headers=headers,
                body=b64encode(body).decode(),
                stubbed=stubbed,
            )

    def add_bypass(self, evidence: str) -> None:
        """Note a sign that traffic was sent around the recorder."""
        with self._lock:
            if evidence in self._bypasses:
                return
            if len(self._bypasses) == config.MAX_FINDINGS_PER_TYPE:
                self._write("error", message=TOO_MUCH)
                return
            self._bypasses.add(evidence)
            self._write("bypass", evidence=evidence)

    def fail(self, message: str) -> None:
        with self._lock:
            self._write("error", message=message)

    def finish(self) -> None:
        with self._lock:
            self._write("finished")

    def _write(self, kind: str, **values: object) -> None:
        self._file.write(json.dumps({"kind": kind} | values) + "\n")
        self._file.flush()


def read_recording(path: Path, browser_run: BrowserRun) -> Capture:
    """Read a recording back. One without an end is never complete."""
    requests: list[ObservedRequest] = []
    bypasses: list[str] = []
    errors: list[str] = []
    finished = False
    lines = path.read_text(encoding="utf-8").split("\n") if path.exists() else []
    # The last part is empty, or a line that was cut off when the run was stopped.
    for line in lines[:-1]:
        entry = json.loads(line)
        kind = entry.pop("kind")
        if kind == "request":
            body = b64decode(entry.pop("body"))
            requests.append(
                ObservedRequest(browser_run, len(requests) + 1, body=body, **entry)
            )
        elif kind == "bypass":
            bypasses.append(entry["evidence"])
        elif kind == "error":
            errors.append(entry["message"])
        else:
            finished = True
    if not finished:
        errors.append(UNFINISHED)
    return Capture(
        browser_run, tuple(requests), errors[0] if errors else None, tuple(bypasses)
    )
