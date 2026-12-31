from backend.models import Capture, Decoys, Finding


def compare_behaviour(
    baseline: Capture, candidate: Capture, decoys: Decoys
) -> tuple[Finding, ...]:
    """Return what happened only in the candidate run.

    The baseline is the old version for an update check and a clean browser
    for a first-install check. Both captures must be complete.
    """
    raise NotImplementedError("Phase 5: behaviour comparison")
