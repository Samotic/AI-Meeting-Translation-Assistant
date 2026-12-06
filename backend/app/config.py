import os
from dataclasses import dataclass, field

@dataclass
class Settings:
    mode: str = field(default_factory=lambda: os.getenv("BACKEND_MODE", "real"))
    cors_origins: list[str] = field(default_factory=lambda: [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip()])
    max_audio_bytes: int = field(default_factory=lambda: int(os.getenv("MAX_AUDIO_BYTES", "26214400")))
    timeout: float = field(default_factory=lambda: float(os.getenv("SERVICE_TIMEOUT_SECONDS", "60")))
