"""Download and convert the offline translation models (one-time setup).

The local translator runs Helsinki-NLP OPUS-MT models with CTranslate2,
which is already installed for the T04 local Whisper fallback. The models
are published in Hugging Face format, so they are converted once here.

Conversion needs PyTorch and Transformers, which the app itself does not
use. Install them once (they can be removed afterwards):

    .venv/bin/python -m pip install -r backend/requirements-mt-convert.txt
    .venv/bin/python scripts/mt/prepare_local_models.py

Output: model_cache/mt/<name>/ (git-ignored), about 240 MB per direction.
Licence of the models: CC-BY-4.0 (Helsinki-NLP / Tatoeba Challenge).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "model_cache" / "mt"

# (source, target) -> Hugging Face model id. Must match LOCAL_MODELS in
# backend/app/services/translation/local_translator.py.
MODELS = {
    ("en", "tr"): "Helsinki-NLP/opus-mt-tc-big-en-tr",
    ("tr", "en"): "Helsinki-NLP/opus-mt-tc-big-tr-en",
}


def convert(model_id: str, out_dir: Path, quantization: str, force: bool) -> Path:
    try:
        from ctranslate2.converters import TransformersConverter
        from huggingface_hub import snapshot_download
    except ImportError as exc:  # pragma: no cover - depends on the environment
        sys.exit(f"Missing package: {exc.name}. Run: pip install -r backend/requirements-mt-convert.txt")

    target = out_dir / model_id.split("/")[-1]
    if (target / "model.bin").is_file() and not force:
        print(f"Already prepared: {target}")
        return target

    print(f"Downloading {model_id} ...")
    src = Path(snapshot_download(model_id, allow_patterns=[
        "config.json", "generation_config.json", "*.safetensors", "pytorch_model.bin",
        "source.spm", "target.spm", "vocab.json", "tokenizer_config.json", "special_tokens_map.json",
    ]))
    print(f"Converting to CTranslate2 ({quantization}) ...")
    TransformersConverter(str(src)).convert(str(target), quantization=quantization, force=True)
    for name in ("source.spm", "target.spm"):
        shutil.copy2(src / name, target / name)
    print(f"Ready: {target}")
    return target


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default: model_cache/mt)")
    p.add_argument("--quantization", default="int8", help="int8 (default, small and fast on CPU) or float32")
    p.add_argument("--pair", choices=["en-tr", "tr-en", "all"], default="all")
    p.add_argument("--force", action="store_true", help="convert again even if the model exists")
    args = p.parse_args()

    for (src, tgt), model_id in MODELS.items():
        if args.pair in ("all", f"{src}-{tgt}"):
            convert(model_id, args.out, args.quantization, args.force)


if __name__ == "__main__":
    main()
