"""Why a browser run could not be done or trusted."""


class SandboxUnavailable(Exception):
    """This computer cannot run extensions safely, so none was started."""

    def __init__(self, problems: tuple[str, ...]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class BrowserRunFailed(Exception):
    """A browser run did not finish, so its check has no result."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
