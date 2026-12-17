import os
from dataclasses import dataclass, field


def _flag(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    mode: str = field(default_factory=lambda: os.getenv("BACKEND_MODE", "real"))
    cors_origins: list[str] = field(default_factory=lambda: [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip()])
    max_audio_bytes: int = field(default_factory=lambda: int(os.getenv("MAX_AUDIO_BYTES", "26214400")))
    timeout: float = field(default_factory=lambda: float(os.getenv("SERVICE_TIMEOUT_SECONDS", "60")))
    # Off in this dataclass so unit tests can build a bare app; create_live_app
    # (what uvicorn serves) turns both on unless the environment says otherwise.
    require_session_token: bool = False
    rate_limit_per_minute: int = 0  # 0 = no rate limit
    summary_timeout: float = field(default_factory=lambda: float(os.getenv("SUMMARY_TIMEOUT_SECONDS", "900")))
    #: Questions, translated summaries and PDF reports per meeting per minute (0 = no limit).
    ai_requests_per_minute: int = field(default_factory=lambda: int(os.getenv("AI_REQUESTS_PER_MINUTE", "20")))


def live_settings() -> Settings:
    """Settings for the served app (environment wins; secure defaults)."""
    return Settings(
        require_session_token=_flag("REQUIRE_SESSION_TOKEN", "true"),
        rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", "120")),
    )
