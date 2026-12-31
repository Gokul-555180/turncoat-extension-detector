from enum import StrEnum


class RejectionCode(StrEnum):
    """The error codes promised in docs/API.md."""

    INVALID_REQUEST = "invalid_request"
    HASH_MISMATCH = "hash_mismatch"
    DAMAGED_ARCHIVE = "damaged_archive"
    UNSAFE_ARCHIVE = "unsafe_archive"
    UNSUPPORTED_EXTENSION = "unsupported_extension"
    TOO_LARGE = "too_large"


class RejectedUpload(Exception):
    """An upload that will not be analysed. The message is shown to the user."""

    def __init__(self, code: RejectionCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
