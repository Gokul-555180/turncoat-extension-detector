"""Finds out whether this computer can run extensions safely."""

import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from backend import config
from backend.models import BrowserRuns, ExtractedExtension, FileRole
from backend.sandbox.errors import SandboxUnavailable
from backend.sandbox.runner import UNSHARE, run_extensions, start_wall

ONLY_LINUX = (
    "Browser runs need Linux. On Windows, use Turncoat inside WSL2: see the"
    " README. Files can be checked on any system."
)
INSTALL_PACKAGES = "Run this in Turncoat's virtual environment: pip install -r requirements.txt"
INSTALL_BROWSER = "Run: python -m playwright install --with-deps chromium"

# Settings that can block private networks for ordinary users: the file, the
# value that blocks, and how to change it until the next restart.
SETTINGS = (
    (
        "/proc/sys/kernel/apparmor_restrict_unprivileged_userns",
        "1",
        "Ubuntu's AppArmor blocks private networks."
        " Run: sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0",
    ),
    (
        "/proc/sys/kernel/unprivileged_userns_clone",
        "0",
        "This system allows private networks only for the administrator."
        " Run: sudo sysctl -w kernel.unprivileged_userns_clone=1",
    ),
    (
        "/proc/sys/user/max_user_namespaces",
        "0",
        "This system allows no private networks."
        " Run: sudo sysctl -w user.max_user_namespaces=10000",
    ),
)


@dataclass(frozen=True)
class Check:
    name: str
    problem: str | None  # None when all is well


def check_machine(start_browser: bool = False) -> Iterator[Check]:
    """Test one requirement after another, and stop at the first missing group.

    The last test really builds the wall, because settings alone do not say
    whether it works.
    """
    linux = sys.platform == "linux"
    yield Check("Linux", None if linux else f"{ONLY_LINUX} This is {platform.system()}.")
    if not linux:
        return

    tools = [_check_command(name) for name in ("unshare", "mount")]
    tools += [_check_package(name) for name in ("playwright", "mitmproxy", "pyroute2")]
    if tools[2].problem is None:
        tools.append(_check_chromium())
    yield from tools
    if any(tool.problem for tool in tools):
        return

    network = Check("Private network without internet access", _try_wall("check_wall"))
    yield network
    if start_browser and network.problem is None:
        yield Check("Chromium, with its own sandbox on", _try_wall("check_browser"))


def run_in_sandbox(
    extensions: dict[FileRole, ExtractedExtension], folder: Path
) -> BrowserRuns:
    """Run the extensions, or raise SandboxUnavailable without starting any."""
    if problems := find_problems():
        raise SandboxUnavailable(problems)
    return run_extensions(extensions, folder)


def find_problems() -> tuple[str, ...]:
    return tuple(check.problem for check in check_machine() if check.problem)


def _check_command(name: str) -> Check:
    missing = None if shutil.which(name) else (
        f"The command '{name}' is missing. On Ubuntu, run: sudo apt install util-linux mount"
    )
    return Check(f"Command '{name}'", missing)


def _check_package(name: str) -> Check:
    found = importlib.util.find_spec(name) is not None
    return Check(f"Python package '{name}'", None if found else INSTALL_PACKAGES)


def _check_chromium() -> Check:
    path = os.environ.get("TURNCOAT_CHROMIUM") or _playwright_chromium()
    found = path is not None and Path(path).is_file()
    return Check("Chromium for Playwright", None if found else INSTALL_BROWSER)


def _playwright_chromium() -> str | None:
    # A separate process, because Playwright cannot be started twice in one.
    asked = subprocess.run(
        [
            sys.executable,
            "-c",
            "from playwright.sync_api import sync_playwright\n"
            "with sync_playwright() as p: print(p.chromium.executable_path)",
        ],
        capture_output=True,
        text=True,
        timeout=config.SANDBOX_CHECK_TIMEOUT_SECONDS,
    )
    return asked.stdout.strip() or None


def _try_wall(kind: str) -> str | None:
    if kind == "check_wall" and (problem := _namespace_problem()):
        return problem
    with tempfile.TemporaryDirectory(prefix="turncoat-check-") as folder:
        problem = start_wall(
            Path(folder), config.SANDBOX_CHECK_TIMEOUT_SECONDS, kind=kind
        )
        if problem is None:
            return None
        return f"The test failed. The last message was: {_last_line(Path(folder) / 'log.txt')}"


def _namespace_problem() -> str | None:
    """Try the bare minimum first, where the usual causes are known."""
    # The second, inner command is what Chromium needs. Both must work.
    inner = ("unshare", "-U", "--map-user=65534", "--map-group=65534", "true")
    tried = subprocess.run(
        [*UNSHARE, *inner],
        capture_output=True,
        text=True,
        timeout=config.SANDBOX_CHECK_TIMEOUT_SECONDS,
    )
    if tried.returncode == 0:
        return None
    for path, blocking, advice in SETTINGS:
        if _read(Path(path)) == blocking:
            return advice
    return (
        "This system does not allow private networks, which containers often"
        f" block. The message was: {tried.stderr.strip()[-200:]}"
    )


def _read(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _last_line(path: Path) -> str:
    lines = path.read_text(errors="replace").strip().splitlines()
    return lines[-1][-300:] if lines else "nothing"
