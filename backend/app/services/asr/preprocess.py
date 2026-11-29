"""Audio preprocessing for ASR (T04).

* decodes any container/codec PyAV (bundled FFmpeg) understands:
  webm/opus (Chrome, Firefox), mp4/m4a/aac (Safari, Windows Voice Recorder),
  ogg, mp3, wav, flac, ...  No system ffmpeg install is needed.
* converts to 16 kHz mono float32, the format Whisper models expect
* rejects empty, undecodable, oversized and silent audio with a clear error

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import io
import logging
import os
import wave
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from .base import ASRError, ErrorCode

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
# Groq's upload limit (free tier) is 25 MB; we apply the same limit to inputs.
MAX_INPUT_BYTES = 25 * 1024 * 1024

# Silence check: a chunk counts as "has sound" when at least
# SPEECH_MIN_ACTIVE_MS of 30 ms frames are louder than SILENCE_DBFS.
# The threshold is deliberately low: it only drops chunks that are clearly
# silent. Quiet speech and background noise go on to the model, whose own
# filters handle them.
SILENCE_DBFS = float(os.getenv("ASR_SILENCE_DBFS", "-50"))
SPEECH_MIN_ACTIVE_MS = 300
_FRAME_MS = 30

# If decoding fails half-way (e.g. a recording cut off abruptly), keep what
# was decoded when it is at least this long; otherwise report INVALID_AUDIO.
_MIN_PARTIAL_MS = 500

_HEADERLESS_HINT = (
    " If this is a browser MediaRecorder chunk, note that only the first "
    "timeslice blob carries the WebM header: stop and restart the recorder "
    "for every chunk (see docs/asr/integration.md)."
)


@dataclass
class PreparedAudio:
    """Decoded, validated audio: 16 kHz mono float32 in [-1, 1]."""

    samples: np.ndarray
    sample_rate: int = SAMPLE_RATE

    @property
    def duration_ms(self) -> int:
        return int(round(len(self.samples) * 1000 / self.sample_rate))

    def slice_ms(self, start_ms: int, end_ms: int) -> "PreparedAudio":
        a = int(start_ms * self.sample_rate / 1000)
        b = int(end_ms * self.sample_rate / 1000)
        return PreparedAudio(self.samples[a:b], self.sample_rate)

    def to_wav_bytes(self) -> bytes:
        """16-bit PCM WAV, the smallest lossless format every provider accepts."""
        pcm = np.clip(self.samples, -1.0, 1.0)
        pcm = (pcm * 32767.0).astype("<i2")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm.tobytes())
        return buf.getvalue()


def prepare_audio(audio: Any, *, check_silence: bool = True) -> PreparedAudio:
    """Decode and validate one audio chunk.

    Raises:
        ASRError(EMPTY_AUDIO): no bytes or no samples
        ASRError(INVALID_AUDIO): missing file, too large, not decodable, no audio stream
        ASRError(NO_SPEECH): decoded but silent
    """
    if isinstance(audio, PreparedAudio):
        prepared = audio
    else:
        data = _read_bytes(audio)
        prepared = PreparedAudio(decode_to_mono16k(data))

    if prepared.samples.size == 0:
        raise ASRError(ErrorCode.EMPTY_AUDIO, "The audio contains no samples.")
    if check_silence and not has_sound(prepared.samples, prepared.sample_rate):
        raise ASRError(
            ErrorCode.NO_SPEECH,
            f"The audio is silent (no {SPEECH_MIN_ACTIVE_MS} ms above {SILENCE_DBFS:.0f} dBFS).",
        )
    return prepared


def _read_bytes(audio: Any) -> bytes:
    if isinstance(audio, (bytes, bytearray, memoryview)):
        data = bytes(audio)
    elif isinstance(audio, (str, os.PathLike)):
        path = os.fspath(audio)
        if not os.path.isfile(path):
            raise ASRError(ErrorCode.INVALID_AUDIO, f"Audio file not found: {path}")
        size = os.path.getsize(path)
        if size > MAX_INPUT_BYTES:
            raise ASRError(ErrorCode.INVALID_AUDIO, _too_large(size))
        with open(path, "rb") as fh:
            data = fh.read()
    elif hasattr(audio, "read"):
        data = audio.read()
        if isinstance(data, str):
            raise ASRError(ErrorCode.INVALID_AUDIO, "Audio file must be opened in binary mode.")
        data = bytes(data or b"")
    else:
        raise ASRError(
            ErrorCode.INVALID_AUDIO,
            f"Unsupported audio input type: {type(audio).__name__}",
        )

    if not data:
        raise ASRError(ErrorCode.EMPTY_AUDIO, "The audio is empty (0 bytes).")
    if len(data) > MAX_INPUT_BYTES:
        raise ASRError(ErrorCode.INVALID_AUDIO, _too_large(len(data)))
    return data


def _too_large(size: int) -> str:
    return (
        f"The audio is {size / 1_048_576:.1f} MB; the limit is "
        f"{MAX_INPUT_BYTES // 1_048_576} MB. Send shorter chunks."
    )


def decode_to_mono16k(data: bytes) -> np.ndarray:
    """Decode encoded audio bytes to 16 kHz mono float32 using PyAV."""
    import av  # imported here so the module can be imported without PyAV for docs/tools

    pieces: list[np.ndarray] = []
    decoded_samples = 0
    try:
        container = av.open(io.BytesIO(data), mode="r")
    except Exception as exc:  # FFmpeg raises many different error types
        raise ASRError(
            ErrorCode.INVALID_AUDIO,
            f"The audio could not be opened ({type(exc).__name__}).{_HEADERLESS_HINT}",
        ) from exc

    try:
        if not container.streams.audio:
            raise ASRError(ErrorCode.INVALID_AUDIO, "The file contains no audio stream.")
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        try:
            for frame in container.decode(stream):
                for out in resampler.resample(frame):
                    arr = out.to_ndarray().reshape(-1)
                    pieces.append(arr)
                    decoded_samples += arr.size
            for out in resampler.resample(None):  # flush
                arr = out.to_ndarray().reshape(-1)
                pieces.append(arr)
                decoded_samples += arr.size
        except ASRError:
            raise
        except Exception as exc:
            decoded_ms = decoded_samples * 1000 // SAMPLE_RATE
            if decoded_ms < _MIN_PARTIAL_MS:
                raise ASRError(
                    ErrorCode.INVALID_AUDIO,
                    f"The audio could not be decoded ({type(exc).__name__}).{_HEADERLESS_HINT}",
                ) from exc
            logger.warning(
                "Audio decoding stopped early after %d ms (%s); using the decoded part.",
                decoded_ms,
                type(exc).__name__,
            )
    finally:
        container.close()

    if not pieces:
        return np.zeros(0, dtype=np.float32)
    pcm = np.concatenate(pieces)
    return (pcm.astype(np.float32) / 32768.0).astype(np.float32)


def has_sound(
    samples: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    threshold_dbfs: Optional[float] = None,
    min_active_ms: int = SPEECH_MIN_ACTIVE_MS,
) -> bool:
    """Energy-based check: are there at least ``min_active_ms`` of frames
    louder than ``threshold_dbfs``?"""
    threshold = SILENCE_DBFS if threshold_dbfs is None else threshold_dbfs
    frame = max(1, sample_rate * _FRAME_MS // 1000)
    n_frames = len(samples) // frame
    if n_frames == 0:
        return False
    frames = samples[: n_frames * frame].astype(np.float64).reshape(n_frames, frame)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    dbfs = 20.0 * np.log10(np.maximum(rms, 1e-10))
    active_ms = int(np.count_nonzero(dbfs > threshold)) * _FRAME_MS
    return active_ms >= min_active_ms
