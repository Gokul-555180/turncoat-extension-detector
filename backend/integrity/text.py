"""Makes text from an untrusted upload safe to store and show as plain text."""

MAX_LENGTH = 255


def clean_text(text: str) -> str:
    """Replace control and invisible characters, and shorten very long text.

    Characters that reverse the reading direction, for example, could make
    "exe.zip" look like something else.
    """
    shown = "".join(c if c.isprintable() else "\N{REPLACEMENT CHARACTER}" for c in text)
    return shown if len(shown) <= MAX_LENGTH else shown[: MAX_LENGTH - 1] + "…"


def clean_file_name(name: str) -> str:
    """Drop any folders the client sent along with the file name."""
    return clean_text(name.replace("\\", "/").rsplit("/", 1)[-1]) or "unnamed.zip"
