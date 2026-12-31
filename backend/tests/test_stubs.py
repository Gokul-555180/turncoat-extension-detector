"""Unbuilt modules must fail loudly, never return an empty result."""

import pytest

from backend.analysis.behaviour import compare_behaviour
from backend.analysis.files import analyse_files, compare_files
from backend.capture.recorder import TrafficRecorder
from backend.capture.summary import summarise_requests
from backend.models import BrowserRun
from backend.sandbox.runner import run_browser
from backend.scoring.update_score import score_update

recorder = TrafficRecorder(BrowserRun.BASELINE)


@pytest.mark.parametrize(
    ("stub", "argument_count"),
    [
        (analyse_files, 1),
        (compare_files, 2),
        (compare_behaviour, 3),
        (run_browser, 3),
        (recorder.start, 0),
        (recorder.stop, 0),
        (summarise_requests, 2),
        (score_update, 1),
    ],
)
def test_stub_is_not_implemented(stub, argument_count):
    with pytest.raises(NotImplementedError):
        stub(*[None] * argument_count)
