from backend.models import ExtractedExtension, FileAnalysis, Finding


def analyse_files(extension: ExtractedExtension) -> FileAnalysis:
    """Read the manifest and code of one extension. Never executes anything."""
    raise NotImplementedError("Phase 3: file analysis")


def compare_files(old: FileAnalysis, new: FileAnalysis) -> tuple[Finding, ...]:
    """Return what the new version can do that the old one could not."""
    raise NotImplementedError("Phase 3: file comparison")
