"""T04 demo: audio file or microphone -> timestamped transcript.

Shows the ASR part on its own, without frontend or backend. The audio is
processed exactly like in the app: 20-second chunks, session offsets, the
previous text passed as prompt.

Examples (run from the repo root, after `pip install -r backend/requirements-asr.txt`):

    python scripts/asr/transcribe_demo.py private/recordings/dialogue_1.m4a
    python scripts/asr/transcribe_demo.py meeting.webm --provider local
    python scripts/asr/transcribe_demo.py --mic                 # record until Enter
    python scripts/asr/transcribe_demo.py --mic --seconds 30 --out private/transcripts/test.txt

Provider settings come from .env (ASR_PROVIDER, ASR_FALLBACK, GROQ_API_KEY)
unless --provider / --fallback are given.

Owner: T04. This is a test/demo tool for the ASR module, not the app's UI.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from _common import PRIVATE_DIR, bootstrap, fmt_ms

bootstrap()

from app.services.asr import ASRError, get_asr_adapter  # noqa: E402
from app.services.asr.chunking import CHUNK_MS, LongTranscript, transcribe_long  # noqa: E402
from app.services.asr.preprocess import SAMPLE_RATE, PreparedAudio  # noqa: E402


# How long to wait for the microphone stream to stop before giving up on it.
STOP_TIMEOUT_S = 3.0
# Set when the stream did not stop in time (see record_microphone).
_STUCK_STREAM = threading.Event()


def _stop_stream(stream) -> None:
    try:
        stream.stop()
        stream.close()
    except Exception:  # closing is best effort; the recording is already saved
        pass


def record_microphone(seconds: float | None) -> PreparedAudio:
    """Record from the default microphone and save the WAV to private/recordings.

    The WAV is written BEFORE the stream is stopped. On macOS, stopping a
    PortAudio stream can deadlock inside Core Audio (reported by a teammate
    on 30 Nov 2026, not reproduced on Windows); with the old order a freeze
    lost the whole recording. The stop now runs in a background thread with
    a time limit, so a stuck stop no longer blocks the transcription.
    """
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError:
        sys.exit("Microphone recording needs 'sounddevice': pip install -r backend/requirements-asr.txt")

    blocks = []

    def callback(indata, frames, time_info, status):  # runs in an audio thread
        blocks.append(indata[:, 0].copy())

    try:
        stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=callback)
        stream.start()
    except Exception as exc:
        sys.exit(f"Could not open the microphone: {exc}")

    try:
        if seconds:
            print(f"Recording for {seconds:.0f} s ... speak now.")
            time.sleep(seconds)
        else:
            input("Recording ... speak now. Press Enter to stop. ")
    except KeyboardInterrupt:
        print("\nStopped.")
    captured = list(blocks)  # snapshot: the callback may still append

    samples = np.concatenate(captured) if captured else np.zeros(0, dtype="float32")
    prepared = PreparedAudio(samples.astype("float32"))
    rec_dir = PRIVATE_DIR / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)
    path = rec_dir / f"mic_{datetime.now():%Y%m%d_%H%M%S}.wav"
    path.write_bytes(prepared.to_wav_bytes())
    print(f"Saved the recording to {path.relative_to(PRIVATE_DIR.parent)} (git-ignored).")

    stopper = threading.Thread(target=_stop_stream, args=(stream,), daemon=True)
    stopper.start()
    stopper.join(STOP_TIMEOUT_S)
    if stopper.is_alive():
        _STUCK_STREAM.set()
        print(f"Note: the microphone did not stop within {STOP_TIMEOUT_S:.0f} s (a known PortAudio "
              "problem on macOS). The recording is saved; continuing without it.")
    return prepared


def print_transcript(out: LongTranscript, adapter_label: str) -> None:
    print()
    print(f"Provider: {adapter_label}")
    print("-" * 60)
    for seg in out.segments:
        print(f"[{fmt_ms(seg.start_ms)} - {fmt_ms(seg.end_ms)}] {seg.text}")
    print("-" * 60)
    dur = out.duration_ms / 1000
    proc = out.processing_ms / 1000
    rtf = proc / dur if dur else 0.0
    fallbacks = sum(1 for c in out.chunks if c.fallback_from)
    print(f"Audio {dur:.1f} s | recognition {proc:.1f} s | RTF {rtf:.2f} | "
          f"chunks {len(out.chunks)} ok, {len(out.skipped)} silent, {len(out.errors)} failed"
          + (f" | fallback used {fallbacks}x" if fallbacks else ""))
    for err in out.errors:
        print(f"  ! chunk at {fmt_ms(err['offset_ms'])}: {err['error_code']} - {err['message']}")


def save(out: LongTranscript, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".json":
        data = {
            "duration_ms": out.duration_ms,
            "processing_ms": out.processing_ms,
            "segments": [s.to_dict() for s in out.segments],
            "chunks": [c.to_dict() for c in out.chunks],
            "skipped": out.skipped,
            "errors": out.errors,
        }
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        lines = [f"[{fmt_ms(s.start_ms)} - {fmt_ms(s.end_ms)}] {s.text}" for s in out.segments]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved transcript to {path}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", nargs="?", help="audio file (webm, m4a, mp3, wav, ...)")
    p.add_argument("--mic", action="store_true", help="record from the microphone instead of a file")
    p.add_argument("--seconds", type=float, help="with --mic: record this long instead of until Enter")
    p.add_argument("--provider", help="groq | local | mock | name:model (default: ASR_PROVIDER or groq)")
    p.add_argument("--fallback", help="none | local (default: ASR_FALLBACK or none)")
    p.add_argument("--chunk-s", type=float, default=CHUNK_MS / 1000, help="chunk length in seconds, 0 = whole file")
    p.add_argument("--out", type=Path, help="save transcript (.txt or .json)")
    args = p.parse_args()

    if bool(args.file) == bool(args.mic):
        p.error("give an audio file or --mic (not both)")

    try:
        adapter = get_asr_adapter(args.provider, args.fallback)
    except ValueError as exc:
        p.error(str(exc))
    label = f"{adapter.name} ({adapter.model})"
    fallback_name = getattr(adapter, "fallback_name", None)
    if fallback_name:
        label += f", fallback: {fallback_name}"

    audio = record_microphone(args.seconds) if args.mic else Path(args.file)
    print(f"Transcribing with {label} in {args.chunk_s:g} s chunks ...")
    try:
        out = transcribe_long(adapter, audio, chunk_ms=int(args.chunk_s * 1000))
    except ASRError as err:
        print(f"Failed: {err.code.value} - {err.message}")
        return 2

    print_transcript(out, label)
    if args.out:
        save(out, args.out)
    return 1 if out.errors and not out.chunks else 0


if __name__ == "__main__":
    code = main()
    if _STUCK_STREAM.is_set():
        # A stuck stream makes PortAudio's own shutdown hang as well, so skip
        # Python's normal exit only in this case. Output is flushed first.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    raise SystemExit(code)
