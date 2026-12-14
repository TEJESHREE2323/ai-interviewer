"""Shared application errors mapped to consistent JSON error responses."""

from __future__ import annotations


class AppError(Exception):
    """An expected failure that is safe to show to the client."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class NotFoundError(AppError):
    def __init__(self, message: str = "The interview session was not found.") -> None:
        super().__init__("SESSION_NOT_FOUND", message, 404)


class InvalidResumeError(AppError):
    def __init__(self, message: str, code: str = "INVALID_RESUME", status_code: int = 400) -> None:
        super().__init__(code, message, status_code)


class ScannedResumeError(InvalidResumeError):
    def __init__(self) -> None:
        super().__init__(
            "This PDF contains no extractable text. OCR is not supported yet. "
            "Please upload a text-based PDF.",
            code="SCANNED_PDF",
            status_code=422,
        )


class LLMError(AppError):
    def __init__(self, code: str, message: str, status_code: int = 502) -> None:
        super().__init__(code, message, status_code)


class LLMNotConfiguredError(LLMError):
    def __init__(self) -> None:
        super().__init__(
            "LLM_NOT_CONFIGURED",
            "The interviewer service is not configured. Set GROQ_API_KEY on the server.",
            503,
        )


class LLMUnavailableError(LLMError):
    def __init__(self, message: str = "The AI service is temporarily unavailable. Please retry.") -> None:
        super().__init__("LLM_UNAVAILABLE", message, 503)


class VideoUnavailableError(AppError):
    def __init__(self, message: str = "Video interviews are temporarily unavailable. Please use text mode.") -> None:
        super().__init__("VIDEO_UNAVAILABLE", message, 503)


class ConflictingStateError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__("INVALID_SESSION_STATE", message, 409)
