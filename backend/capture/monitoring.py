"""Findings about traffic that Turncoat could not fully record."""

import ipaddress

from backend.capture.summary import mask_decoys
from backend.models import Capture, Category, Decoys, Finding, ObservedRequest, Section

VERSION = {"old": "Old version: ", "new": "", "baseline": "Clean browser: "}


def monitoring_findings(
    captures: tuple[Capture, ...], decoys: Decoys
) -> tuple[Finding, ...]:
    """Report every sign of avoided recording, and new contacts it cannot read.

    `captures` holds the comparison run first and the new version last.
    """
    findings = [
        Finding(
            Section.DID,
            Category.MONITORING_DISABLED,
            "High risk: tried to turn off monitoring",
            VERSION[capture.browser_run] + mask_decoys(evidence, decoys),
            browser_run=capture.browser_run,
        )
        for capture in captures
        for evidence in capture.bypasses
    ]
    before = {_target(request) for request in captures[0].requests}
    reported = set()
    for request in captures[-1].requests:
        target = _target(request)
        if not _is_unseen_contact(request) or target in before | reported:
            continue
        reported.add(target)
        findings.append(
            Finding(
                Section.DID,
                Category.UNSEEN_CONTACT,
                "Tried to contact a server in a way Turncoat cannot read",
                mask_decoys(f"{request.host}, port {request.port}", decoys)
                + " (UDP, which WebRTC uses). It was blocked, and what it would"
                " have sent is unknown.",
                request_sequence=request.sequence,
                browser_run=request.browser_run,
            )
        )
    return tuple(findings)


def _target(request: ObservedRequest) -> tuple[str, str, int]:
    return request.method, request.host, request.port


def _is_unseen_contact(request: ObservedRequest) -> bool:
    if request.method != "UDP":
        return False
    try:
        # Used to find devices on the same network, not to reach a server.
        return not ipaddress.ip_address(request.host).is_multicast
    except ValueError:
        return True  # a host name
