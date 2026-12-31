"""Unbuilt modules must fail loudly, never return an empty result."""

import pytest

from backend.analysis.behaviour import compare_behaviour
from backend.scoring.update_score import score_update


@pytest.mark.parametrize(
    ("stub", "argument_count"),
    [
        (compare_behaviour, 3),
        (score_update, 1),
    ],
)
def test_stub_is_not_implemented(stub, argument_count):
    with pytest.raises(NotImplementedError):
        stub(*[None] * argument_count)
