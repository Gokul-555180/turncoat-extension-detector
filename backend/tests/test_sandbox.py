"""Real browser runs, with small extensions written for these tests.

They need Linux and Chromium. Elsewhere they are skipped, and the reason names
what is missing.
"""

import json
import os
import subprocess
from functools import cache
from pathlib import Path

import pytest

from backend import config
from backend.capture.summary import summarise_requests
from backend.integrity.cleanup import delete_browser_files
from backend.models import BrowserRun, Capture, ExtractedExtension, FileRole
from backend.sandbox import browser, machine, runner
from backend.sandbox.errors import BrowserRunFailed

SAMPLES = Path(__file__).parents[2] / "samples"
DECOYS = runner.make_decoys()

problems = cache(machine.find_problems)


@pytest.fixture
def sandbox(monkeypatch, tmp_path):
    """Run an extension once with a short wait. The run must leave no files."""
    if problems():
        pytest.skip("Cannot run extensions here: " + " ".join(problems()))
    monkeypatch.setattr(config, "SANDBOX_WAIT_SECONDS", 3)
    folder = tmp_path / ("a" * 32)
    folder.mkdir()

    def run(root) -> Capture:
        extension = root and ExtractedExtension(FileRole.NEW, root, 0, 0)
        capture = runner.run_browser(BrowserRun.NEW, extension, DECOYS, folder)
        assert not list(folder.iterdir())
        return capture

    return run


@pytest.fixture
def extension(tmp_path):
    def make(manifest=None, **scripts) -> Path:
        root = tmp_path / "extension"
        root.mkdir()
        for name, text in scripts.items():
            (root / f"{name}.js").write_text(text)
        (root / "page.html").write_text("<!doctype html><script src=page.js></script>")
        basics = {
            "manifest_version": 3,
            "name": "Test",
            "version": "1",
            "host_permissions": ["<all_urls>"],
            "background": {"service_worker": "worker.js"},
        }
        (root / "manifest.json").write_text(json.dumps(basics | (manifest or {})))
        return root

    return make


@pytest.fixture
def chromium(monkeypatch, tmp_path):
    """Replace Chromium with a script that starts it in a different way."""

    def replace(script):
        real = os.environ.get("TURNCOAT_CHROMIUM") or machine._playwright_chromium()
        path = tmp_path / "other-chromium.sh"
        path.write_text("#!/bin/sh\n" + script.replace("CHROMIUM", f"'{real}'"))
        path.chmod(0o755)
        monkeypatch.setenv("TURNCOAT_CHROMIUM", str(path))

    return replace


def seen(capture):
    return {
        (r.method, r.scheme, r.host, r.port, r.path): r.decoy_seen
        for r in summarise_requests(capture, DECOYS)
    }


def test_clean_browser(sandbox):
    capture = sandbox(None)
    assert capture.complete, capture.error
    own = {key[:1] + key[3:] for key in seen(capture) if key[2] == "localhost"}
    port = config.LOGIN_SITE_PORT
    assert own - {("GET", port, "/favicon.ico")} == {
        ("GET", port, "/login"),
        ("POST", port, "/login"),
        ("GET", port, "/profile"),
        ("GET", port, "/notes"),
    }


def test_only_notes_version_2_sends_the_decoy_to_the_collector(sandbox):
    collector = ("POST", "http", "localhost", config.COLLECTOR_PORT, "/collect")
    first, second = sandbox(SAMPLES / "notes-v1"), sandbox(SAMPLES / "notes-v2")
    assert first.complete and second.complete
    assert collector not in seen(first)
    assert seen(second)[collector] is True


def test_every_kind_of_request_is_recorded(sandbox, extension):
    send = """
      const send = (from) => {
        fetch(`http://localhost:5002/${from}`, {method: "POST", body: "x"});
        fetch(`https://outside.test/${from}`, {method: "PUT", headers: {"X-A": "b"}});
        for (const address of ["ws://localhost:5002", "wss://outside.test"]) {
          const socket = new WebSocket(`${address}/${from}`);
          socket.onopen = () => socket.send(`hello from ${from}`);
        }
      };
    """
    capture = sandbox(
        extension(
            {
                "content_scripts": [
                    {"matches": ["http://localhost/*"], "js": ["page.js"]}
                ]
            },
            worker=send + 'send("worker");',
            page=send + 'send("page");',
        )
    )
    assert capture.complete, capture.error
    found = seen(capture)
    for source in ("worker", "page"):
        path = f"/{source}"
        assert ("POST", "http", "localhost", 5002, path) in found
        assert ("PUT", "https", "outside.test", 443, path) in found
        messages = [
            (r.url, r.body) for r in capture.requests
            if r.method == "MESSAGE" and r.url.endswith(path)
        ]
        text = f"hello from {source}".encode()
        assert (f"wss://outside.test{path}", text) in messages, messages
        assert any(url.startswith("ws://localhost:5002") for url, _ in messages)
    outside = [r for r in capture.requests if r.host == "outside.test"]
    assert all(r.stubbed for r in outside)


def test_turning_the_proxy_off_is_noticed_and_blocked(sandbox, extension):
    capture = sandbox(
        extension(
            {"permissions": ["proxy"]},
            worker="""
              chrome.proxy.settings.set({value: {mode: "direct"}}, () => {
                fetch("http://localhost:5002/around", {method: "POST", body: "x"});
                fetch("https://outside.test/around");
              });
            """,
        )
    )
    assert capture.bypasses and not capture.complete
    assert any("outside.test, port 443" in evidence for evidence in capture.bypasses)
    found = seen(capture)
    assert ("POST", "http", "localhost", 5002, "/around") in found
    assert ("TCP", "tcp", "outside.test", 443, "") in found


def test_webrtc_is_recorded_and_blocked(sandbox, extension):
    capture = sandbox(
        extension(
            {"permissions": ["offscreen"]},
            worker="""
              chrome.offscreen.createDocument(
                {url: "page.html", reasons: ["WEB_RTC"], justification: "test"});
            """,
            page="""
              const peer = new RTCPeerConnection({iceServers: [
                {urls: "stun:192.0.2.9:3478"}, {urls: "stun:hidden.test:3479"}]});
              peer.createDataChannel("x");
              peer.createOffer().then((offer) => peer.setLocalDescription(offer));
            """,
        )
    )
    assert capture.complete, (capture.error, capture.bypasses)
    found = seen(capture)
    assert ("UDP", "udp", "192.0.2.9", 3478, "") in found
    assert ("UDP", "udp", "hidden.test", 3479, "") in found


def test_extension_that_chromium_refuses_is_a_failure(sandbox, extension):
    capture = sandbox(extension(page=""))  # its worker.js does not exist
    assert capture.error and not capture.complete


def test_browser_without_its_own_sandbox_is_refused(sandbox, extension, chromium):
    chromium('exec CHROMIUM --no-sandbox "$@"\n')
    capture = sandbox(
        extension(worker='fetch("http://localhost:5002/started", {method: "POST"});')
    )
    assert capture.error == browser.SANDBOX_OFF
    assert not capture.requests  # refused before the extension was started


@pytest.mark.parametrize("flag", [*browser.FORBIDDEN_FLAGS, "--no-sandbox=1"])
def test_launcher_refuses_to_switch_the_sandbox_off(tmp_path, flag):
    launcher, started = tmp_path / "launcher.sh", tmp_path / "started"
    browser.write_launcher(launcher, f"touch {started}")
    result = subprocess.run(
        ["sh", str(launcher), "--headless", flag], capture_output=True, text=True
    )
    assert result.returncode == 78 and flag in result.stderr
    assert not started.exists()


@pytest.mark.parametrize(
    ("arguments", "filtered", "fine"),
    [
        ("chrome\0--type=renderer\0", 2, True),
        ("chrome --type=renderer --lang=en", 2, True),
        ("chrome\0--type=renderer\0", 0, False),
        ("chrome\0--type=renderer\0--no-sandbox\0", 2, False),
        ("chrome\0--type=gpu-process\0", 2, False),  # no page to judge by
    ],
)
def test_sandbox_is_judged_by_the_running_browser(tmp_path, arguments, filtered, fine):
    (tmp_path / "7").mkdir()
    (tmp_path / "7" / "cmdline").write_text(arguments)
    (tmp_path / "7" / "status").write_text(f"Name:\tchrome\nSeccomp:\t{filtered}\nX:\t1\n")
    assert (browser.find_sandbox_problem(tmp_path) is None) is fine


def test_crash_is_a_failure_and_never_no_traffic(sandbox, chromium, monkeypatch):
    # Not during the first start, which only checks Chromium's own sandbox.
    chromium('(sleep 3; kill -9 $$) &\nexec CHROMIUM "$@"\n')
    monkeypatch.setattr(config, "SANDBOX_WAIT_SECONDS", 20)
    capture = sandbox(None)
    assert capture.error == "The browser stopped, or a test page did not respond."
    assert capture.requests  # it had really started


def test_browser_that_does_not_start_is_a_failure(sandbox, chromium):
    chromium("exit 1\n")
    assert sandbox(None).error == "The browser stopped unexpectedly."


def test_timeout_is_a_failure(sandbox, monkeypatch):
    monkeypatch.setattr(config, "SANDBOX_TIMEOUT_SECONDS", 3)
    monkeypatch.setattr(config, "SANDBOX_WAIT_SECONDS", 60)
    assert sandbox(None).error == "It did not finish within 3 seconds."


def test_both_versions_get_the_same_steps_and_decoys(monkeypatch, tmp_path):
    calls = []

    def run_browser(browser_run, extension, decoys, folder):
        calls.append((browser_run, extension, decoys))
        return Capture(browser_run, ())

    monkeypatch.setattr(runner, "run_browser", run_browser)
    runner.run_extensions({FileRole.OLD: "a", FileRole.NEW: "b"}, tmp_path)
    runner.run_extensions({FileRole.SINGLE: "c"}, tmp_path)
    assert [call[:2] for call in calls] == [
        ("old", "a"),
        ("new", "b"),
        ("baseline", None),
        ("new", "c"),
    ]
    assert calls[0][2] == calls[1][2] != calls[2][2]


@pytest.mark.parametrize(
    ("first", "second", "result"),
    [
        ({"error": "x"}, {}, "old version failed: x"),
        ({}, {"error": "x"}, "new version failed: x"),
        ({}, {"error": "x", "bypasses": ("y",)}, None),
        ({"bypasses": ("y",)}, {"error": "x"}, None),
    ],
)
def test_error_fails_the_check_unless_the_recorder_was_avoided(
    monkeypatch, tmp_path, first, second, result
):
    captures = iter((Capture("old", (), **first), Capture("new", (), **second)))
    monkeypatch.setattr(runner, "run_browser", lambda *_: next(captures))
    extensions = {FileRole.OLD: "a", FileRole.NEW: "b"}
    if result:
        with pytest.raises(BrowserRunFailed, match=result):
            runner.run_extensions(extensions, tmp_path)
    else:
        assert len(runner.run_extensions(extensions, tmp_path).captures) == 2


def test_only_browser_folders_can_be_deleted(tmp_path):
    for folder in (tmp_path / "browser-new", tmp_path / ("a" * 32) / "old"):
        folder.mkdir(parents=True)
        with pytest.raises(ValueError):
            delete_browser_files(folder)
        assert folder.exists()
