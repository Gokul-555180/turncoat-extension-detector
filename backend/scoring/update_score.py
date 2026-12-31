from collections.abc import Iterable

from backend.models import Finding, UpdateScore


def score_update(findings: Iterable[Finding]) -> UpdateScore:
    """Score an update check, counting each category at most once.

    Not for first-install checks, which have no score.
    """
    raise NotImplementedError("Phase 5: scoring")
