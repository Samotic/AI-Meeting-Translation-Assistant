"""Standardized FastAPI exception handlers preventing internal error leakage."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.repositories.exceptions import RepositoryError
from app.security.exceptions import RateLimitExceededError, SecurityError

logger = logging.getLogger(__name__)


def _error_payload(error_code: str, message: str) -> dict[str, str]:
    return {"error_code": error_code, "message": message}


async def _handle_repository_error(
    _request: Request, exc: RepositoryError
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(exc.error_code, exc.message),
    )


async def _handle_security_error(
    _request: Request, exc: SecurityError
) -> JSONResponse:
    headers: dict[str, str] | None = None
    if isinstance(exc, RateLimitExceededError):
        headers = {"Retry-After": str(exc.retry_after_seconds)}
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(exc.error_code, exc.message),
        headers=headers,
    )


async def _handle_validation_error(
    _request: Request, _exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=_error_payload("VALIDATION_ERROR", "Request validation failed."),
    )


async def _handle_http_exception(
    _request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    message = (
        str(exc.detail)
        if exc.status_code < 500
        else "An unexpected internal error occurred."
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(f"HTTP_{exc.status_code}", message),
        headers=exc.headers,
    )


async def _handle_unexpected_exception(
    request: Request, exc: Exception
) -> JSONResponse:
    logger.error(
        "Unhandled server exception method=%s path=%s exc_type=%s",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content=_error_payload(
            "INTERNAL_SERVER_ERROR",
            "An unexpected internal error occurred.",
        ),
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register standardized JSON error handlers with zero stack-trace leakage."""
    app.add_exception_handler(RepositoryError, _handle_repository_error)  # type: ignore[arg-type]
    app.add_exception_handler(SecurityError, _handle_security_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _handle_unexpected_exception)


register_repository_exception_handlers = register_error_handlers
