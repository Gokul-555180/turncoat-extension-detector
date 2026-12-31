from backend.models import BrowserRun, Capture


class TrafficRecorder:
    """Records one browser run. Never forwards a request to the internet."""

    def __init__(self, browser_run: BrowserRun) -> None:
        self.browser_run = browser_run

    def start(self) -> None:
        """Start the proxy and return once it is ready for requests."""
        raise NotImplementedError("Phase 4: traffic capture")

    def stop(self) -> Capture:
        """Stop the proxy and return everything it recorded."""
        raise NotImplementedError("Phase 4: traffic capture")
