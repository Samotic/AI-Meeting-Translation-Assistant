"""Security exceptions for session ownership, input validation, and rate limiting."""

from __future__ import annotations


class SecurityError(Exception):
    """Base security exception mapped to standardized JSON error responses."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 403,
        error_code: str = "SECURITY_ERROR",
    ) -> None:
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        super().__init__(message)


class SessionForbiddenError(SecurityError):
    """Raised when a request lacks a valid X-Session-Token for the session."""

    def __init__(
        self, message: str = "Missing or invalid session token."
    ) -> None:
        super().__init__(
            message,
            status_code=403,
            error_code="SESSION_FORBIDDEN",
        )


class InputValidationError(SecurityError):
    """Raised when request parameters or uploaded audio fail security checks."""


class RateLimitExceededError(SecurityError):
    """Raised when an IP or session exceeds the configured request rate limit."""

    def __init__(
        self,
        retry_after_seconds: int,
        message: str = "Too many requests. Please retry later.",
    ) -> None:
        self.retry_after_seconds = max(1, retry_after_seconds)
        super().__init__(
            message,
            status_code=429,
            error_code="RATE_LIMIT_EXCEEDED",
        )
