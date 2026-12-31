from dataclasses import fields

from backend.models import BrowserRun, Capture, FirstInstallResult


def test_first_install_result_has_no_score():
    assert {field.name for field in fields(FirstInstallResult)} == {"can_do", "did"}


def test_capture_with_an_error_is_incomplete():
    assert Capture(BrowserRun.BASELINE, ()).complete
    assert not Capture(BrowserRun.BASELINE, (), error="Timed out").complete
