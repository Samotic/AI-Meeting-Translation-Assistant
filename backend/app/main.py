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
from app.upload_limit import UploadLimitMiddleware

log = logging.getLogger(__name__)

def create_app(settings=None, storage=None, asr=None, translator=None):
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
    app = FastAPI(title="Meeting Translation API", version="0.1.0")
    app.add_middleware(UploadLimitMiddleware, max_body_bytes=settings.max_audio_bytes + 1024 * 1024)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    app.state.storage = storage
    app.state.sessions = SessionService(storage)
    app.state.pipeline = Pipeline(storage, asr, translator, settings)
    app.include_router(router)

    @app.get("/health", tags=["health"])
    def health(): return {"status": "ok", "mode": settings.mode}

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

app = create_app()
