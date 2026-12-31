from backend.models import BrowserRun, Capture, Decoys, ExtractedExtension


def run_browser(
    browser_run: BrowserRun, extension: ExtractedExtension | None, decoys: Decoys
) -> Capture:
    """Run the scripted actions once in a fresh profile, then delete it.

    `extension` is None only for the baseline run.
    """
    raise NotImplementedError("Phase 4: sandbox runs")
