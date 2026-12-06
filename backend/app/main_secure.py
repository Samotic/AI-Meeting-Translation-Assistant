"""T06 secure FastAPI app (database, session tokens, rate limit, export).

Kept beside app.main (member 3 API used by the frontend) until the team
merges the two backends into one. Run: uvicorn app.main_secure:app
"""

from __future__ import annotations

import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.error_handlers import register_error_handlers
from app.api.secure_sessions import router as sessions_router
from app.core.config import Settings, get_settings
from app.security import (
    SESSION_TOKEN_HEADER,
    RateLimitMiddleware,
    SlidingWindowRateLimiter,
    install_sensitive_data_filter,
)

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    install_sensitive_data_filter()
    active_settings = settings or get_settings()

    application = FastAPI(
        title="AI Meeting Translation Assistant API",
        version="0.1.0",
    )
    application.state.settings = active_settings

    limiter = rate_limiter or SlidingWindowRateLimiter(
        max_requests=active_settings.rate_limit_per_minute,
        window_seconds=active_settings.rate_limit_window_seconds,
    )

    # Innermost metadata logging middleware (never logs headers, tokens, or bodies).
    @application.middleware("http")
    async def log_request_metadata(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.info(
            "HTTP request method=%s path=%s status=%d duration_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

    application.add_middleware(
        RateLimitMiddleware,
        limiter=limiter,
        enabled=active_settings.rate_limit_enabled,
    )
    # Registered last so CORSMiddleware is outermost and decorates 429/error responses too.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", SESSION_TOKEN_HEADER],
        expose_headers=["Content-Disposition"],
    )

    register_error_handlers(application)
    application.include_router(sessions_router)

    logger.info("Application configured settings=%s", active_settings.public_summary())
    return application


app = create_app()
