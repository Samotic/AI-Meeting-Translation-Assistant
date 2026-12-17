import logging
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.sessions import router
from app.config import Settings
from app.exceptions import ApiError
from app.services.adapters import MockASR, MockTranslator
from app.services.pipeline_service import Pipeline
from app.services.session_service import SessionService
from app.services.storage import MemoryStorage, SafeStorage
from app.services.summary_service import SummaryService
from app.upload_limit import UploadLimitMiddleware

log = logging.getLogger(__name__)

def create_app(settings=None, storage=None, asr=None, translator=None, summarizer=None, providers=None,
               languages=None, chat=None):
    settings = settings or Settings()
    if settings.mode not in {"mock", "real"}: raise ValueError("BACKEND_MODE must be mock or real")
    if settings.max_audio_bytes < 1 or settings.timeout <= 0:
        raise ValueError("Upload limit and service timeout must be positive")
    if settings.mode == "real" and (isinstance(asr, MockASR) or isinstance(translator, MockTranslator)):
        raise ValueError("Mock adapters require BACKEND_MODE=mock")
    if settings.mode == "real" and asr is not None and getattr(asr, "validates_audio", False) is not True:
        raise ValueError("Real ASR adapters must declare validates_audio=True and reject malformed audio")
    storage = SafeStorage(storage or MemoryStorage())
    if settings.mode == "mock":
        asr = asr or MockASR()
        translator = translator or MockTranslator()
        if summarizer is None:
            from app.services.summary.mock_summarizer import MockSummarizer
            summarizer = MockSummarizer()
    app = FastAPI(title="Meeting Translation API", version="0.2.0")
    app.add_middleware(UploadLimitMiddleware, max_body_bytes=settings.max_audio_bytes + 1024 * 1024)
    if settings.rate_limit_per_minute > 0:
        from app.security.rate_limit import RateLimitMiddleware, SlidingWindowRateLimiter
        app.add_middleware(RateLimitMiddleware, limiter=SlidingWindowRateLimiter(max_requests=settings.rate_limit_per_minute, window_seconds=60))
    # Added last = outermost, so error answers (e.g. 429) also carry CORS headers.
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False, allow_methods=["GET", "POST", "DELETE", "OPTIONS"], allow_headers=["Content-Type", "Accept", "X-Session-Token"])
    app.state.settings = settings
    app.state.storage = storage
    from app.services.session_service import LANGUAGES
    languages = list(languages or (("en", "tr", "fa") if settings.mode == "mock" else LANGUAGES))
    app.state.sessions = SessionService(storage, require_token=settings.require_session_token, languages=languages)
    app.state.pipeline = Pipeline(storage, asr, translator, settings)
    app.state.summaries = SummaryService(storage, summarizer, settings.summary_timeout, chat=chat)
    from app.services.intelligence.service import IntelligenceService
    app.state.intelligence = IntelligenceService(storage, chat, translator, settings.timeout * 3,
                                                 per_minute=settings.ai_requests_per_minute)
    app.include_router(router)

    @app.get("/health", tags=["health"])
    def health():
        body = {"status": "ok", "mode": settings.mode, "session_token_required": settings.require_session_token,
                "languages": languages}
        if asr is not None and translator is not None and settings.mode == "real":
            body["asr"] = getattr(asr, "name", type(asr).__name__)
            body["translation"] = getattr(translator, "name", type(translator).__name__)
        if summarizer is not None:
            body["summary"] = getattr(summarizer, "name", type(summarizer).__name__)
        body["questions"] = getattr(chat, "name", None)  # None: questions are not available
        if providers:
            body["providers"] = providers
        return body

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status, content={"error_code": exc.code, "message": exc.message})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error_code": "INVALID_REQUEST", "message": "The request is invalid."})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        log.error("Unhandled backend error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"error_code": "INTERNAL_ERROR", "message": "An internal error occurred."})
    return app

def create_live_app(settings=None, storage=None):
    """The app that `uvicorn app.main:app` serves.

    BACKEND_MODE=mock: labelled fake text, nothing loaded.
    BACKEND_MODE=real (default): T04 speech recognition, T05 translation and
    the end-of-meeting summary, chosen by ASR_PROVIDER / MT_PROVIDER /
    SUMMARY_PROVIDER (see app/services/live_adapters.py).
    Meetings are stored in the T06 database (DATABASE_URL, default SQLite
    backend/meeting_assistant.db); migrations run at start-up. Each meeting
    needs its X-Session-Token; requests are rate-limited.
    The repository's .env is read first if present; real environment
    variables win.
    """
    _load_dotenv()
    from app.config import live_settings
    from app.security.logging_filter import install_sensitive_data_filter

    install_sensitive_data_filter()
    settings = settings or live_settings()
    if storage is None:
        storage = open_database()
    if settings.mode != "real":
        return create_app(settings=settings, storage=storage, providers=_providers())
    from app.services.intelligence.llm import build_chat_model
    from app.services.live_adapters import available_languages, build_live_adapters, build_summarizer

    asr, translator = build_live_adapters()
    summarizer = build_summarizer()
    return create_app(settings=settings, storage=storage, asr=asr, translator=translator,
                      summarizer=summarizer, providers=_providers(), languages=available_languages(),
                      chat=build_chat_model(summarizer))


BACKEND_DIR = __import__("pathlib").Path(__file__).resolve().parents[1]


def database_url() -> str:
    """DATABASE_URL, with a relative SQLite path taken from backend/ (not the shell's folder)."""
    import os
    from pathlib import Path
    url = (os.getenv("DATABASE_URL") or "").strip() or "sqlite:///./meeting_assistant.db"
    prefix = "sqlite:///"
    if url.startswith(prefix) and url not in ("sqlite://", "sqlite:///:memory:"):
        path = Path(url[len(prefix):])
        if not path.is_absolute():
            url = prefix + str((BACKEND_DIR / path).resolve())
    return url


def migrate(url: str) -> None:
    """alembic upgrade head (without alembic.ini's logging setup)."""
    from alembic import command
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def open_database(url: str | None = None):
    from app.db.database import create_db_engine, create_session_factory
    from app.services.storage import DatabaseStorage
    url = url or database_url()
    migrate(url)
    store = DatabaseStorage(create_session_factory(create_db_engine(url)))
    interrupted = store.fail_interrupted_summaries()
    if interrupted:
        log.warning("Marked %d unfinished summaries as interrupted", interrupted)
    return store


def _providers():
    """What /health tells the browser, so it can say where audio is processed."""
    import os
    names = {k: os.getenv(k, "").strip().lower() or None for k in
             ("ASR_PROVIDER", "ASR_FALLBACK", "MT_PROVIDER", "MT_FALLBACK", "SUMMARY_PROVIDER", "SUMMARY_FALLBACK")}
    body = {k.lower(): v for k, v in names.items()}
    body["cloud"] = any((v or "").split(":")[0] == "groq" for v in names.values())
    return body


def _load_dotenv():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    from pathlib import Path
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)


_live_app = None


def __getattr__(name):
    # `uvicorn app.main:app` reads this attribute. Building it lazily keeps
    # `from app.main import create_app` (tests) from loading speech and
    # translation models.
    global _live_app
    if name == "app":
        if _live_app is None:
            _live_app = create_live_app()
        return _live_app
    raise AttributeError(name)
