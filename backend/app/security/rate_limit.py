"""Sliding-window rate limiter and FastAPI/Starlette middleware."""

from __future__ import annotations

import math
import re
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_SESSION_PATH_PATTERN = re.compile(r"^/api/sessions/([^/]+)(?:/.*)?$")


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by IP or session."""

    def __init__(
        self,
        *,
        max_requests: int = 60,
        window_seconds: int = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be >= 1.")
        if window_seconds < 1:
            raise ValueError("window_seconds must be >= 1.")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> tuple[bool, int]:
        """Record a request if allowed; return ``(allowed, retry_after_seconds)``."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                oldest = bucket[0]
                retry_after = max(1, math.ceil((oldest + self.window_seconds) - now))
                return False, retry_after

            bucket.append(now)
            return True, 0


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Enforce per-IP and per-session request limits with standard 429 JSON."""

    def __init__(
        self,
        app,
        *,
        limiter: SlidingWindowRateLimiter,
        enabled: bool = True,
    ) -> None:
        super().__init__(app)
        self._limiter = limiter
        self._enabled = enabled

    async def dispatch(self, request: Request, call_next):
        if not self._enabled or request.method == "OPTIONS":
            return await call_next(request)

        client_host = request.client.host if request.client else "unknown"
        allowed, retry_after = self._limiter.check(f"ip:{client_host}")
        if not allowed:
            return self._rate_limit_response(retry_after)

        match = _SESSION_PATH_PATTERN.match(request.url.path)
        if match:
            session_id = match.group(1)
            allowed, retry_after = self._limiter.check(f"session:{session_id}")
            if not allowed:
                return self._rate_limit_response(retry_after)

        return await call_next(request)

    @staticmethod
    def _rate_limit_response(retry_after: int) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={
                "error_code": "RATE_LIMIT_EXCEEDED",
                "message": "Too many requests. Please retry later.",
            },
            headers={"Retry-After": str(retry_after)},
        )
