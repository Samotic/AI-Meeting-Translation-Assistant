"""T04 evaluation: accuracy (WER), latency and speed of the ASR providers.

For every recording whose name ends with a dialogue name (dialogue_1.m4a,
tts_dialogue_1.wav, ...) it runs each provider in two modes:

  chunked  20 s chunks with offsets and prompt, exactly like the live app
  full     the whole recording in one request (upper bound for accuracy)

and reports WER, median / p95 latency per request and real-time factor (RTF).
Results go to private/eval/ (git-ignored): results.json, results.md and the
transcripts. Copy the summary table into docs/asr/evaluation.md.

    python scripts/asr/evaluate.py
    python scripts/asr/evaluate.py --providers groq groq:whisper-large-v3 local local:small.en
    python scripts/asr/evaluate.py --audio-dir private/recordings --modes chunked

Groq free tier: ~6 requests per recording and provider; requests are spaced
3.1 s apart to stay under 20 requests per minute.

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import datetime
from importlib import metadata
from pathlib import Path
from typing import Any, Optional

from _common import DIALOGUE_DIR, PRIVATE_DIR, bootstrap, normalize, read_dialogue

bootstrap()

from app.services.asr import ASRAdapter, ASRError, create_adapter  # noqa: E402
from app.services.asr.chunking import CHUNK_MS, transcribe_long  # noqa: E402

AUDIO_EXTS = {".wav", ".m4a", ".mp3", ".mp4", ".webm", ".ogg", ".flac"}
GROQ_MIN_INTERVAL_S = 3.1


class Paced(ASRAdapter):
    """Waits between requests (free-tier rate limit). The wait happens outside
    the timed part, so latency numbers are not affected."""

    def __init__(self, inner: ASRAdapter, min_interval_s: float) -> None:
        self.inner = inner
        self.name = inner.name
        self.model = inner.model
        self.min_interval_s = min_interval_s
        self._last = 0.0

    def transcribe(self, audio, language="en", offset_ms=0, prompt=None):
        wait = self.min_interval_s - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        try:
            return self.inner.transcribe(audio, language, offset_ms, prompt)
        finally:
            self._last = time.monotonic()

    def _transcribe_prepared(self, *a, **k):  # pragma: no cover - not used
        raise NotImplementedError


def find_pairs(audio_dir: Path) -> list[tuple[Path, Path]]:
    dialogues = sorted(DIALOGUE_DIR.glob("dialogue_*.txt"))
    pairs = []
    for audio in sorted(p for p in audio_dir.glob("*") if p.suffix.lower() in AUDIO_EXTS):
        for ref in dialogues:
            if audio.stem.lower().endswith(ref.stem.lower()):
                pairs.append((audio, ref))
    return pairs


def wer_details(reference: str, hypothesis: str) -> dict[str, Any]:
    import jiwer

    ref, hyp = normalize(reference), normalize(hypothesis)
    if not hyp:
        n = len(ref.split())
        return {"wer": 1.0, "ref_words": n, "substitutions": 0, "deletions": n, "insertions": 0}
    m = jiwer.process_words(ref, hyp)
    return {
        "wer": m.wer,
        "ref_words": m.hits + m.substitutions + m.deletions,
        "substitutions": m.substitutions,
        "deletions": m.deletions,
        "insertions": m.insertions,
    }


def percentile(values: list[float], q: float) -> Optional[float]:
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def run_one(adapter: ASRAdapter, audio: Path, reference: str, mode: str, chunk_ms: int) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        out = transcribe_long(adapter, audio, chunk_ms=chunk_ms if mode == "chunked" else 0)
    except ASRError as err:
        return {"error": err.to_dict()}
    latencies = [c.processing_ms for c in out.chunks]
    duration_s = out.duration_ms / 1000
    row = {
        "duration_s": round(duration_s, 2),
        "requests": len(out.chunks) + len(out.errors),
        "latencies_ms": latencies,
        "processing_s": round(out.processing_ms / 1000, 3),
        "rtf": round(out.processing_ms / out.duration_ms, 4) if out.duration_ms else None,
        "wall_s": round(time.perf_counter() - started, 2),
        "skipped_chunks": len(out.skipped),
        "failed_chunks": out.errors,
        "fallback_chunks": sum(1 for c in out.chunks if c.fallback_from),
        "timestamp_sources": sorted({str(c.extra.get("timestamp_source")) for c in out.chunks}),
        "hypothesis": out.text,
        "segments": [s.to_dict() for s in out.segments],
    }
    row.update(wer_details(reference, out.text))
    return row


def summarize(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for r in runs:
        if "error" in r["result"]:
            continue
        groups.setdefault((r["provider"], r["mode"], r["source"]), []).append(r["result"])
    rows = []
    for (provider, mode, source), results in sorted(groups.items()):
        ref_words = sum(x["ref_words"] for x in results)
        errors = sum(x["substitutions"] + x["deletions"] + x["insertions"] for x in results)
        lat = [v for x in results for v in x["latencies_ms"]]
        rows.append(
            {
                "provider": provider,
                "mode": mode,
                "source": source,
                "files": len(results),
                "audio_s": round(sum(x["duration_s"] for x in results), 1),
                "wer_pooled": errors / ref_words if ref_words else None,
                "wer_mean": statistics.mean(x["wer"] for x in results),
                "latency_median_ms": statistics.median(lat) if lat else None,
                "latency_p95_ms": percentile(lat, 0.95),
                "rtf": sum(x["processing_s"] for x in results) / sum(x["duration_s"] for x in results),
                "requests": sum(x["requests"] for x in results),
                "failed": sum(len(x["failed_chunks"]) for x in results),
                "fallback": sum(x["fallback_chunks"] for x in results),
            }
        )
    return rows


def environment() -> dict[str, Any]:
    pkgs = {}
    for name in ("faster-whisper", "ctranslate2", "av", "groq", "jiwer", "numpy", "onnxruntime"):
        try:
            pkgs[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pkgs[name] = None
    return {
        "date": datetime.now().isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor() or platform.machine(),
        "packages": pkgs,
    }


def markdown(summary: list[dict[str, Any]], env: dict[str, Any], chunk_s: float) -> str:
    def f(v, pattern):
        return "-" if v is None else pattern.format(v)

    lines = [
        f"# ASR evaluation results ({env['date']})",
        "",
        f"Machine: {env['platform']}, {env['processor']}, Python {env['python']}",
        f"Packages: {', '.join(f'{k} {v}' for k, v in env['packages'].items() if v)}",
        f"Chunk length: {chunk_s:g} s. WER is pooled over all files (errors / reference words).",
        "",
        "| Provider | Mode | Audio | Files | WER | Median latency | p95 latency | RTF | Requests | Failed | Fallback |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in summary:
        lines.append(
            f"| {r['provider']} | {r['mode']} | {r['source']} | {r['files']} | "
            f"{f(r['wer_pooled'], '{:.1%}')} | {f(r['latency_median_ms'], '{:.0f} ms')} | "
            f"{f(r['latency_p95_ms'], '{:.0f} ms')} | {f(r['rtf'], '{:.3f}')} | {r['requests']} | "
            f"{r['failed']} | {r['fallback']} |"
        )
    lines += [
        "",
        "Latency = time for one request (one chunk in chunked mode, the whole file in full mode).",
        "RTF = recognition time / audio duration (below 1 means faster than real time).",
        "Audio 'human' = recordings read by a person; 'tts' = synthetic Windows TTS voice (sanity check only).",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--audio-dir", type=Path, default=PRIVATE_DIR / "recordings")
    p.add_argument("--providers", nargs="+", default=["groq", "local"],
                   help="e.g. groq groq:whisper-large-v3 local local:small.en mock")
    p.add_argument("--modes", nargs="+", choices=["chunked", "full"], default=["chunked", "full"])
    p.add_argument("--chunk-s", type=float, default=CHUNK_MS / 1000)
    p.add_argument("--out-dir", type=Path, default=PRIVATE_DIR / "eval")
    p.add_argument("--rescore", type=Path, metavar="RESULTS_JSON",
                   help="recompute WER from a saved results.json (no API calls), e.g. after a normaliser change")
    args = p.parse_args()

    if args.rescore:
        data = json.loads(args.rescore.read_text(encoding="utf-8"))
        for r in data["runs"]:
            if "error" not in r["result"]:
                reference = read_dialogue(DIALOGUE_DIR / r["reference"])
                r["result"].update(wer_details(reference, r["result"]["hypothesis"]))
        env = data["environment"]
        env["rescored"] = datetime.now().isoformat(timespec="seconds")
        summary = summarize(data["runs"])
        data["summary"] = summary
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "results.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        md = markdown(summary, env, data.get("chunk_s", CHUNK_MS / 1000))
        md = md.replace("\n\n", f"\n\nWER recomputed on {env['rescored']} from the saved transcripts.\n\n", 1)
        (args.out_dir / "results.md").write_text(md, encoding="utf-8")
        print(md)
        return 0

    pairs = find_pairs(args.audio_dir)
    if not pairs:
        print(f"No recordings found in {args.audio_dir}. Name them like dialogue_1.m4a "
              "(see scripts/asr/dialogues/), or run scripts/asr/make_tts_samples.ps1 first.")
        return 1
    print(f"{len(pairs)} recording(s): " + ", ".join(a.name for a, _ in pairs))

    runs = []
    for spec in args.providers:
        adapter = create_adapter(spec)
        if adapter.name == "groq":
            adapter = Paced(adapter, GROQ_MIN_INTERVAL_S)
        label = f"{adapter.name}:{adapter.model}"
        for audio, ref_path in pairs:
            reference = read_dialogue(ref_path)
            source = "tts" if audio.stem.lower().startswith("tts") else "human"
            for mode in args.modes:
                print(f"- {label:32} {mode:8} {audio.name} ... ", end="", flush=True)
                result = run_one(adapter, audio, reference, mode, int(args.chunk_s * 1000))
                if "error" in result:
                    print(f"FAILED {result['error']['error_code']}: {result['error']['message'][:120]}")
                else:
                    print(f"WER {result['wer']:.1%}, RTF {result['rtf']:.3f}, requests {result['requests']}")
                runs.append({"provider": label, "mode": mode, "source": source, "audio": audio.name,
                             "reference": ref_path.name, "result": result})

    env = environment()
    summary = summarize(runs)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(
        json.dumps({"environment": env, "chunk_s": args.chunk_s, "summary": summary, "runs": runs},
                   indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    md = markdown(summary, env, args.chunk_s)
    (args.out_dir / "results.md").write_text(md, encoding="utf-8")
    print()
    print(md)
    print(f"Saved to {args.out_dir}")
    failed = [r for r in runs if "error" in r["result"]]
    return 1 if failed and len(failed) == len(runs) else 0


if __name__ == "__main__":
    sys.exit(main())
