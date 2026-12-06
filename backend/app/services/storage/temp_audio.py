"""Safe ephemeral audio handling ensuring raw audio is never persisted."""

from __future__ import annotations

import io
import logging
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

ALLOWED_AUDIO_SUFFIXES = frozenset(
    {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".pcm", ".tmp"}
)


@contextmanager
def temporary_audio_file(
    data: bytes | None = None,
    *,
    suffix: str = ".tmp",
    prefix: str = "amt_audio_",
) -> Iterator[Path]:
    """Create a private temporary audio file and always delete it on exit.

    The file handle is closed before yielding so downstream consumers (including
    external processes on Windows) can open it safely and ``unlink`` succeeds
    even when an exception is raised inside the context block.
    """
    normalized_suffix = suffix.lower()
    if normalized_suffix not in ALLOWED_AUDIO_SUFFIXES:
        raise ValueError(
            f"Unsupported temporary audio suffix {suffix!r}. "
            f"Allowed: {sorted(ALLOWED_AUDIO_SUFFIXES)}"
        )
    if "/" in prefix or "\\" in prefix or ".." in prefix:
        raise ValueError("Temporary file prefix must not contain path separators.")

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=prefix,
            suffix=normalized_suffix,
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            if data is not None:
                handle.write(data)
                handle.flush()

        byte_count = len(data) if data is not None else 0
        logger.debug(
            "Allocated temporary audio file name=%s suffix=%s bytes=%d",
            tmp_path.name,
            normalized_suffix,
            byte_count,
        )
        yield tmp_path
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
            logger.debug("Cleaned up temporary audio file name=%s", tmp_path.name)


@contextmanager
def in_memory_audio_buffer(data: bytes = b"") -> Iterator[io.BytesIO]:
    """Yield an in-memory binary buffer for audio chunks and close it on exit."""
    buf = io.BytesIO(data)
    try:
        logger.debug("Allocated in-memory audio buffer bytes=%d", len(data))
        yield buf
    finally:
        buf.close()
        logger.debug("Closed in-memory audio buffer")
