"""Download and convert the offline meeting-summary model (one-time setup).

The offline summarizer runs Qwen2.5-1.5B-Instruct (Apache-2.0) with
CTranslate2, which is already installed for the T04 local Whisper fallback.
It is used when no GROQ_API_KEY is configured, or as the fallback when Groq
fails. Conversion needs PyTorch and Transformers (not needed at runtime):

    .venv/bin/python -m pip install -r backend/requirements-mt-convert.txt
    .venv/bin/python scripts/summary/prepare_local_model.py

Output: model_cache/summary/qwen2.5-1.5b-instruct/ (git-ignored, ~1.6 GB).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_ID = "Qwen/Qwen2.5-1.5B-Instruct"
DEFAULT_OUT = REPO_ROOT / "model_cache" / "summary" / "qwen2.5-1.5b-instruct"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--quantization", default="int8", help="int8 (default) or float32")
    p.add_argument("--force", action="store_true")
    args = p.parse_args()
    if (args.out / "model.bin").is_file() and not args.force:
        print(f"Already prepared: {args.out}")
        return
    try:
        from ctranslate2.converters import TransformersConverter
    except ImportError as exc:  # pragma: no cover
        sys.exit(f"Missing package: {exc.name}. Run: pip install -r backend/requirements-mt-convert.txt")
    print(f"Downloading and converting {MODEL_ID} ({args.quantization}) ...")
    TransformersConverter(MODEL_ID, copy_files=["tokenizer.json", "tokenizer_config.json", "generation_config.json"]).convert(
        str(args.out), quantization=args.quantization, force=True)
    print(f"Ready: {args.out}")


if __name__ == "__main__":
    main()
