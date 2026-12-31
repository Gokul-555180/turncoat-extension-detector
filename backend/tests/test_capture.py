"""Recordings are read back exactly, and stored without secrets."""

from base64 import b64encode, urlsafe_b64encode

import pytest

from backend import config
from backend.capture.monitoring import monitoring_findings
from backend.capture.recording import TOO_MUCH, UNFINISHED, Recording, read_recording
from backend.capture.summary import MASK, summarise_requests
from backend.models import BrowserRun, Capture, Category, Decoys, ObservedRequest

DECOYS = Decoys("decoy-user-1", "decoy pass/2?", "decoy-cookie-3")


@pytest.fixture
def path(tmp_path):
    return tmp_path / "recording.jsonl"


def request(
    url="https://outside.test/", host="outside.test", method="POST", body=b"", headers="", port=443
):
    return ObservedRequest(
        BrowserRun.NEW, 1, "", method, url, host, port, body, True, headers
    )


def summary(**values):
    [result] = summarise_requests(Capture(BrowserRun.NEW, (request(**values),)), DECOYS)
    return result


def test_recording_is_read_back(path):
    recording = Recording(path)
    recording.add_request("POST", "http://a.test/\u2028", "a.test", 80, "A: b", b"\0\xff", False)
    recording.add_bypass("around")
    recording.add_bypass("around")
    recording.finish()
    capture = read_recording(path, BrowserRun.OLD)
    [seen] = capture.requests
    assert (seen.url, seen.body, seen.headers) == ("http://a.test/\u2028", b"\0\xff", "A: b")
    assert (seen.sequence, seen.browser_run, seen.stubbed) == (1, "old", False)
    assert capture.bypasses == ("around",)
    assert capture.error is None and not capture.complete


@pytest.mark.parametrize("start", ["", '{"kind": "bypass", "evidence": "a"}\n', '{"kind": "fini'])
def test_recording_without_an_end_is_never_complete(path, start):
    assert read_recording(path, BrowserRun.NEW).error == UNFINISHED
    path.write_text(start)
    assert read_recording(path, BrowserRun.NEW).error == UNFINISHED


def test_too_much_traffic_is_an_error(path, monkeypatch):
    monkeypatch.setattr(config, "MAX_RECORDED_REQUESTS", 1)
    recording = Recording(path)
    for _ in range(2):
        recording.add_request("GET", "http://a.test/", "a.test", 80)
    recording.finish()
    capture = read_recording(path, BrowserRun.NEW)
    assert capture.error == TOO_MUCH and len(capture.requests) == 1


def test_summary_drops_everything_but_the_address():
    stored = summary(url="https://outside.test/a/b?secret=1#x", body=b"secret", headers="X: secret")
    assert (stored.scheme, stored.host, stored.path) == ("https", "outside.test", "/a/b")
    assert "secret" not in repr(stored)
    assert not stored.decoy_seen


@pytest.mark.parametrize(
    "url", ["https://h.test", "https://h.test?a=/x", "https://h.test#/x", "udp://h.test:9"]
)
def test_address_without_a_path(url):
    assert summary(url=url).path == ""


@pytest.mark.parametrize("secret", [DECOYS.username, DECOYS.password, DECOYS.cookie])
@pytest.mark.parametrize("before", ["", "x", "xy", "xyz"])
@pytest.mark.parametrize("encode", [b64encode, urlsafe_b64encode, None])
def test_decoys_are_found_wherever_they_start(secret, before, encode):
    body = f"{before}{secret} and more".encode()
    assert summary(body=encode(body) if encode else body).decoy_seen


@pytest.mark.parametrize(
    "values",
    [
        {"url": "https://outside.test/?q=decoy%20pass%2F2%3F"},
        {"url": "https://outside.test/?q=%64ecoy-user-1"},
        {"headers": "X-Data: decoy-cookie-3"},
        {"headers": "Cookie: session=decoy-cookie-3"},
    ],
)
def test_decoys_are_found_in_every_part(values):
    assert summary(**values).decoy_seen


def test_browser_sends_the_cookie_to_this_computer_by_itself():
    cookie = "Host: localhost\nCookie: session=decoy-cookie-3"
    assert not summary(host="localhost", headers=cookie).decoy_seen
    assert summary(host="localhost", headers=cookie + "\nX: decoy-cookie-3").decoy_seen


def test_decoys_are_masked_in_host_and_path():
    encoded = b64encode(DECOYS.cookie.encode()).decode().rstrip("=")
    stored = summary(
        url=f"https://DECOY-user-1.test/a/{encoded}/%64ecoy-user-1", host="DECOY-user-1.test"
    )
    assert stored.host == f"{MASK}.test"
    assert stored.path == MASK
    assert summary(url=f"https://o.test/a/{encoded}").path.startswith(f"/a/{MASK}")


def test_new_unreadable_contacts_are_reported_once():
    def udp(host):
        return request(method="UDP", url=f"udp://{host}:9", host=host, port=9)

    old = Capture(BrowserRun.OLD, (udp("known.test"),))
    new = Capture(
        BrowserRun.NEW,
        (udp("known.test"), udp("224.0.0.251"), udp("192.0.2.1"), udp("192.0.2.1"), request()),
    )
    [finding] = monitoring_findings((old, new), DECOYS)
    assert finding.category is Category.UNSEEN_CONTACT
    assert "192.0.2.1, port 9" in finding.evidence


def test_avoiding_the_recorder_is_reported_for_each_version():
    captures = (
        Capture(BrowserRun.OLD, (), bypasses=("a",)),
        Capture(BrowserRun.NEW, (), bypasses=("b",)),
    )
    found = monitoring_findings(captures, DECOYS)
    assert [f.evidence for f in found] == ["Old version: a", "b"]
    assert {f.title for f in found} == {"High risk: tried to turn off monitoring"}
