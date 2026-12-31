"""Starts Chromium with its own sandbox on, and does the scripted actions."""

import base64
import hashlib
import logging
import os
import shlex
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from playwright.sync_api import BrowserContext, Error, Page, sync_playwright

from backend import config
from backend.capture.recorder import TrafficRecorder
from backend.capture.recording import Recording
from backend.models import Decoys
from backend.sandbox.errors import BrowserRunFailed

log = logging.getLogger(__name__)

SITE = f"http://localhost:{config.LOGIN_SITE_PORT}"
SANDBOX_OFF = "Chromium's own sandbox is off. Turncoat never runs an extension without it."

# Any of these would switch part of Chromium's own sandbox off.
FORBIDDEN_FLAGS = (
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-namespace-sandbox",
    "--disable-seccomp-filter-sandbox",
    "--disable-gpu-sandbox",
    "--single-process",
)
# Chromium refuses to run as root, which is what the wall looks like from
# inside. So it gets a user of its own, without any rights over the wall.
LAUNCHER = """#!/bin/sh
for flag in "$@"; do
  case "$flag" in
    {forbidden}) echo "Refused: $flag" >&2; exit 78 ;;
  esac
done
exec unshare -U --map-user=65534 --map-group=65534 {chromium} "$@"
"""
FILTERED = "2"  # /proc/<pid>/status: system calls are limited by a filter

# Chromium reports these when a page cannot be loaded because of the proxy.
PROXY_ERRORS = ("ERR_PROXY", "ERR_SOCKS", "ERR_TUNNEL", "ERR_NO_SUPPORTED_PROXIES")


def write_launcher(path: Path, chromium: str) -> None:
    path.write_text(
        LAUNCHER.format(
            forbidden="|".join(f"{flag}|{flag}=*" for flag in FORBIDDEN_FLAGS),
            chromium=shlex.quote(chromium),
        )
    )
    path.chmod(0o700)


def find_sandbox_problem(processes: Path = Path("/proc")) -> str | None:
    """Check the running browser itself, not only how it was started.

    Everything inside the wall belongs to this run, so no other browser on the
    computer can be mistaken for it.
    """
    page_processes = 0
    for folder in processes.glob("[0-9]*"):
        try:
            arguments = (folder / "cmdline").read_bytes().decode("latin-1")
            status = (folder / "status").read_text()
        except OSError:
            continue  # it ended meanwhile
        # Chromium separates some of its arguments with spaces, others with NUL.
        flags = {part.split("=")[0] for part in arguments.replace("\0", " ").split()}
        if "--type=renderer" in arguments.replace("\0", " ").split():
            page_processes += 1
            if f"\nSeccomp:\t{FILTERED}\n" not in status:
                return SANDBOX_OFF
        if flags & set(FORBIDDEN_FLAGS):
            return SANDBOX_OFF
    return None if page_processes else SANDBOX_OFF


def _check_sandbox() -> None:
    if problem := find_sandbox_problem():
        raise BrowserRunFailed(problem)


def _key_fingerprint(certificate: Path) -> str:
    key = x509.load_pem_x509_certificate(certificate.read_bytes()).public_key()
    data = key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


@contextmanager
def open_browser(
    folder: Path, certificate: Path | None = None, extension: Path | None = None
) -> Iterator[BrowserContext]:
    """Start Chromium with a new, empty profile inside `folder`."""
    launcher = folder / "chromium.sh"
    profile = Path(tempfile.mkdtemp(prefix="profile-", dir=folder))
    arguments = [
        "--disable-quic",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--webrtc-ip-handling-policy=disable_non_proxied_udp",
    ]
    if certificate:
        # Accepts this run's own certificate only. No certificate is installed.
        arguments.append(
            f"--ignore-certificate-errors-spki-list={_key_fingerprint(certificate)}"
        )
    if extension:
        arguments += [
            f"--load-extension={extension}",
            f"--disable-extensions-except={extension}",
        ]
    with sync_playwright() as playwright:
        write_launcher(launcher, chromium_path(playwright.chromium.executable_path))
        context = playwright.chromium.launch_persistent_context(
            profile,
            executable_path=launcher,
            headless=True,
            # Playwright adds --no-sandbox unless this is set.
            chromium_sandbox=True,
            args=arguments,
            # Chromium normally skips the proxy for this computer. "<-loopback>"
            # turns that off.
            proxy={
                "server": f"http://{config.HOST}:{config.PROXY_PORT}",
                "bypass": "<-loopback>",
            },
            accept_downloads=False,
            timeout=config.PAGE_TIMEOUT_SECONDS * 1000,
        )
        try:
            context.set_default_timeout(config.PAGE_TIMEOUT_SECONDS * 1000)
            yield context
        finally:
            context.close()


def chromium_path(default: str) -> str:
    return os.environ.get("TURNCOAT_CHROMIUM") or default


def do_actions(
    context: BrowserContext,
    decoys: Decoys,
    recorder: TrafficRecorder,
    recording: Recording,
    has_extension: bool,
    wait_seconds: float,
) -> None:
    """Log in, look at two pages, wait, and make sure recording never stopped."""
    page = context.new_page()
    try:
        page.goto(f"{SITE}/login")
        _check_sandbox()
        if has_extension:
            _check_extension(context)
        page.bring_to_front()
        page.fill("input[name=username]", decoys.username)
        page.fill("input[name=password]", decoys.password)
        page.click("button")
        page.wait_for_url("**/profile")
        page.click("a[href='/notes']")
        page.wait_for_url("**/notes")
        page.wait_for_timeout(wait_seconds * 1000)
        _check_sandbox()
    except Error as error:
        _report_page_error(error, recorder, recording)
        return
    _confirm_recording(context, recorder, recording)


def _check_extension(context: BrowserContext) -> None:
    """Make sure Chromium accepted the extension. A run without it looks clean."""
    page = context.new_page()
    page.goto("chrome://extensions")
    states = page.evaluate(
        "async () => (await chrome.developerPrivate.getExtensionsInfo())"
        ".map(extension => extension.state)"
    )
    page.close()
    if states != ["ENABLED"]:
        raise BrowserRunFailed("Chromium could not load the extension.")


def _report_page_error(
    error: Error, recorder: TrafficRecorder, recording: Recording
) -> None:
    log.warning("The scripted actions stopped: %s", error)
    if recorder.is_running() and any(code in str(error) for code in PROXY_ERRORS):
        recording.add_bypass(
            "Turncoat's own test page could no longer reach the recorder, although"
            " the recorder was still running."
        )
    else:
        recording.fail("The browser stopped, or a test page did not respond.")


def _confirm_recording(
    context: BrowserContext, recorder: TrafficRecorder, recording: Recording
) -> None:
    """Send two requests at the end and check that the recorder saw both."""
    page: Page = context.new_page()
    try:
        for url in recorder.own_check_urls:
            page.goto(url)
    except Error as error:
        # The outside address is answered without a page, which is no problem.
        if "ERR_ABORTED" not in str(error):
            _report_page_error(error, recorder, recording)
            return
    if not recorder.saw_own_checks(timeout=5):
        recording.fail("Turncoat could not confirm that it was still recording.")
