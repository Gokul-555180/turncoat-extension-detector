"""Reduces a recording to the part that may be stored. Built in Phase 4."""

from backend.models import Capture, RequestSummary


def summarise_requests(
    capture: Capture, decoys: tuple[str, ...]
) -> tuple[RequestSummary, ...]:
    """Drop headers, bodies and query strings, and mask decoys in host and path."""
    raise NotImplementedError("Request summaries are built in Phase 4")
