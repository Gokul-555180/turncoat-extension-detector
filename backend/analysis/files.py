"""Turns what an extension's files say into findings, for both modes."""

from collections import defaultdict
from collections.abc import Iterable, Iterator

from backend import config
from backend.analysis.code_checks import scan_code
from backend.analysis.manifest import read_manifest
from backend.analysis.purpose import ALL_WEBSITES, is_mentioned
from backend.analysis.websites import covers, is_all_websites, is_website_pattern
from backend.integrity.text import clean_text
from backend.models import (
    Category,
    CodeSignal,
    ExtractedExtension,
    FileAnalysis,
    Finding,
    Manifest,
    Section,
)


def analyse_files(extension: ExtractedExtension) -> FileAnalysis:
    """Read the manifest and code of one extension. Never executes anything."""
    manifest = read_manifest(extension.root)
    signals, truncated = scan_code(extension.root, manifest)
    return FileAnalysis(extension.role, manifest, signals, truncated)


def list_abilities(analysis: FileAnalysis) -> tuple[Finding, ...]:
    """Return everything one extension can do, for a first-install check."""
    manifest = analysis.manifest
    findings = [
        *_describe_permissions(manifest.permissions),
        *_describe_websites(_required_websites(manifest), manifest),
        *_describe_optional(
            manifest.optional_permissions - manifest.permissions,
            manifest.optional_host_permissions - _required_websites(manifest),
        ),
        *_describe_mismatches(manifest),
        # First, so that the limit on findings cannot hide this warning.
        *_describe_truncated(analysis),
        *(_describe_signal(signal) for signal in analysis.signals),
    ]
    return cap_findings(findings)


def compare_files(old: FileAnalysis, new: FileAnalysis) -> tuple[Finding, ...]:
    """Return what the new version can do that the old one could not."""
    before, after = old.manifest, new.manifest
    old_websites, new_websites = _required_websites(before), _required_websites(after)

    added = {p for p in new_websites if not _is_covered(p, old_websites)}
    if any(map(is_all_websites, added)):
        # A narrower pattern adds nothing to one that already includes it.
        broad = {p for p in added if is_all_websites(p)}
        added = broad | {p for p in added if not _is_covered(p, broad)}
    had_all_websites = any(map(is_all_websites, old_websites))

    known_permissions = before.permissions | before.optional_permissions
    known_websites = old_websites | new_websites | before.optional_host_permissions
    seen = {(signal.category, signal.excerpt) for signal in old.signals}
    findings = [
        *_describe_permissions(after.permissions - before.permissions, "New: "),
        *_describe_websites(added, after, "New: ", had_all_websites),
        *_describe_optional(
            after.optional_permissions - known_permissions - after.permissions,
            {
                p
                for p in after.optional_host_permissions
                if not _is_covered(p, known_websites)
            },
            "New: ",
        ),
        *_describe_truncated(new),
        *(
            _describe_signal(signal, "New: ")
            for signal in new.signals
            if (signal.category, signal.excerpt) not in seen
        ),
    ]
    return cap_findings(findings)


def cap_findings(findings: Iterable[Finding]) -> tuple[Finding, ...]:
    """Limit each type on its own, so a flood of one can never hide another.

    What was left out is always stated.
    """
    by_category: dict[Category, list[Finding]] = defaultdict(list)
    for finding in findings:
        by_category[finding.category].append(finding)
    result: list[Finding] = []
    for category in Category:
        group = by_category[category]
        result += group[: config.MAX_FINDINGS_PER_TYPE]
        left_out = len(group) - config.MAX_FINDINGS_PER_TYPE
        if left_out > 0:
            result.append(
                _finding(
                    category,
                    "Not every finding of this type is listed",
                    f"and {left_out} more",
                )
            )
    return tuple(result)


def _finding(
    category: Category, title: str, evidence: str, file_path: str = "manifest.json"
) -> Finding:
    """Everything shown comes from an untrusted file, so clean all of it."""
    return Finding(
        Section.CAN_DO, category, title, clean_text(evidence), clean_text(file_path)
    )


def _required_websites(manifest: Manifest) -> frozenset[str]:
    # A content script can read the pages it runs on, so it counts the same.
    return manifest.host_permissions | manifest.content_script_matches


def _is_covered(pattern: str, others: Iterable[str]) -> bool:
    return any(
        other == pattern or (is_all_websites(other) and covers(other, pattern))
        for other in others
    )


def _describe_permissions(
    permissions: Iterable[str], prefix: str = ""
) -> Iterator[Finding]:
    for permission in sorted(permissions):
        if permission in config.SENSITIVE_PERMISSIONS:
            category, title = Category.SENSITIVE_PERMISSION, "sensitive permission"
        elif is_website_pattern(permission):
            # Tested in Chromium: a Manifest V3 extension gets nothing for it.
            category = Category.OTHER_PERMISSION
            title = "website pattern in the wrong field, which Chrome ignores"
        else:
            category, title = Category.OTHER_PERMISSION, "permission"
        yield _finding(category, _title(prefix, title), permission)


def _describe_websites(
    patterns: Iterable[str],
    manifest: Manifest,
    prefix: str = "",
    had_all_websites: bool = False,
) -> Iterator[Finding]:
    for pattern in sorted(patterns):
        category, title = Category.WEBSITE_ACCESS, "access to websites"
        if is_all_websites(pattern) and had_all_websites:
            title = "wider access than the all-websites access it already had"
        elif is_all_websites(pattern):
            category, title = Category.ALL_WEBSITES, "access to all websites"
        sources = []
        if pattern in manifest.host_permissions:
            sources.append("host_permissions")
        if pattern in manifest.content_script_matches:
            sources.append("content_scripts")
        evidence = f"{clean_text(pattern)[:200]} (in {' and '.join(sources)})"
        yield _finding(category, _title(prefix, title), evidence)


def _describe_optional(
    permissions: Iterable[str], patterns: Iterable[str], prefix: str = ""
) -> Iterator[Finding]:
    """Chrome asks the user before granting these, so they never score."""

    def important_first(value: str) -> tuple[bool, str]:
        important = value in config.SENSITIVE_PERMISSIONS or is_all_websites(value)
        return not important, value

    for value in sorted({*permissions, *patterns}, key=important_first):
        title = "can ask for this permission later"
        if value in config.SENSITIVE_PERMISSIONS:
            title = "can ask for this sensitive permission later"
        elif is_all_websites(value):
            title = "can ask for access to all websites later"
        elif is_website_pattern(value):
            title = "can ask for access to these websites later"
        yield _finding(Category.OPTIONAL_ACCESS, _title(prefix, title), value)


def _describe_mismatches(manifest: Manifest) -> Iterator[Finding]:
    """Warn about access that the name and description do not mention.

    A mention is never reported, because the author could have added it only
    to avoid this warning.
    """
    wanted = sorted(manifest.permissions & config.SENSITIVE_PERMISSIONS)
    if any(map(is_all_websites, _required_websites(manifest))):
        wanted.append(ALL_WEBSITES)
    for access in wanted:
        if not is_mentioned(access, manifest):
            yield _finding(
                Category.UNUSUAL_PERMISSION,
                "Its name and description do not mention a reason for this access",
                access,
            )


def _describe_signal(signal: CodeSignal, prefix: str = "") -> Finding:
    # An address stands alone. For code, the line helps to find it.
    evidence = signal.excerpt
    if signal.category is not Category.HARDCODED_SERVER:
        evidence = f"Line {signal.line}: {signal.excerpt}"
    title = signal.title[0].lower() + signal.title[1:]
    return _finding(signal.category, _title(prefix, title), evidence, signal.file_path)


def _describe_truncated(analysis: FileAnalysis) -> Iterator[Finding]:
    for category in sorted(analysis.truncated):
        yield Finding(
            Section.CAN_DO,
            category,
            "Too many matches of this type to read them all",
            f"Turncoat stopped after {config.MAX_MATCHES_PER_TYPE}.",
        )


def _title(prefix: str, title: str) -> str:
    return f"{prefix}{title}" if prefix else title[0].upper() + title[1:]
