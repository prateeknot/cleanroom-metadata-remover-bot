"""Typed domain errors.

Every error carries a stable machine-readable ``code`` so handlers and tests can
map failures to localized messages without parsing exception strings.
"""

from __future__ import annotations


class CleanroomError(Exception):
    """Base class for all expected, user-facing failures."""

    code = "error"

    def __init__(self, message: str = "", *, code: str | None = None, detail: str = "") -> None:
        super().__init__(message or self.code)
        if code:
            self.code = code
        self.detail = detail


class UnsupportedFormatError(CleanroomError):
    code = "unsupported_format"


class AnimatedImageError(CleanroomError):
    code = "animated_image"


class ImageTooLargeError(CleanroomError):
    code = "image_too_large"


class CorruptImageError(CleanroomError):
    code = "corrupt_image"


class OutputTooLargeError(CleanroomError):
    code = "output_too_large"


class CleanError(CleanroomError):
    code = "clean_failed"


class VerificationError(CleanError):
    code = "verification_failed"


class BatchError(CleanroomError):
    code = "batch_failed"


class FileTooLargeError(CleanroomError):
    code = "file_too_large"
