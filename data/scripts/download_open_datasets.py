"""Helper CLI for inspecting and downloading legally safe open EN<->TR datasets.

Downloads are strictly restricted to ``data/raw/`` (gitignored) so large corpora
or gated datasets are never accidentally staged inside tracked directories.
"""

from __future__ import annotations

import argparse
import itertools
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DATA_ROOT = (REPO_ROOT / "data" / "raw").resolve()


@dataclass(frozen=True, slots=True)
class DatasetInfo:
    """Catalog entry describing a legally vetted public evaluation dataset."""

    key: str
    name: str
    license: str
    url: str
    languages: str
    notes: str


DATASET_CATALOG: dict[str, DatasetInfo] = {
    "fleurs": DatasetInfo(
        key="fleurs",
        name="Google FLEURS",
        license="CC BY 4.0",
        url="https://huggingface.co/datasets/google/fleurs",
        languages="en_us, tr_tr (n-way parallel speech + text)",
        notes="Recommended primary benchmark for EN<->TR ASR and MT evaluation.",
    ),
    "common_voice": DatasetInfo(
        key="common_voice",
        name="Mozilla Common Voice",
        license="CC0-1.0",
        url="https://commonvoice.mozilla.org/",
        languages="en, tr (speech + transcript, no parallel translation)",
        notes="Download manually via Mozilla Data Collective (https://mozilladatacollective.com/).",
    ),
    "covost2": DatasetInfo(
        key="covost2",
        name="CoVoST 2",
        license="CC0-1.0",
        url="https://huggingface.co/datasets/facebook/covost2",
        languages="en_tr, tr_en (speech translation paired with Common Voice)",
        notes="Requires pairing with locally downloaded Mozilla Common Voice audio.",
    ),
    "flores_plus": DatasetInfo(
        key="flores_plus",
        name="FLORES+ (OLDI)",
        license="CC BY-SA 4.0 (gated)",
        url="https://huggingface.co/datasets/openlanguagedata/flores_plus",
        languages="eng_Latn, tur_Latn (text-only MT benchmark)",
        notes="Gated Hugging Face dataset; accept terms and authenticate locally before downloading.",
    ),
    "must_c": DatasetInfo(
        key="must_c",
        name="MuST-C",
        license="CC BY-NC-ND 4.0",
        url="https://ict.fbk.eu/must-c/",
        languages="en->tr only (TED talks speech + translation)",
        notes="Non-commercial / NoDerivatives license; request archive via FBK portal.",
    ),
}


def resolve_safe_output_dir(output_dir: str | Path) -> Path:
    """Ensure download target resides strictly under ``data/raw/``."""
    raw_path = Path(output_dir)
    resolved = (
        raw_path.resolve()
        if raw_path.is_absolute()
        else (REPO_ROOT / raw_path).resolve()
    )
    if resolved != RAW_DATA_ROOT and RAW_DATA_ROOT not in resolved.parents:
        raise ValueError(
            f"Refusing to write outside gitignored raw directory ({RAW_DATA_ROOT}): {resolved}"
        )
    return resolved


def print_catalog() -> None:
    """Print available dataset metadata without making network requests."""
    for entry in DATASET_CATALOG.values():
        print(
            f"[{entry.key}] {entry.name}\n"
            f"  License   : {entry.license}\n"
            f"  URL       : {entry.url}\n"
            f"  Languages : {entry.languages}\n"
            f"  Notes     : {entry.notes}"
        )


def _download_fleurs(
    *,
    output_dir: Path,
    split: str,
    languages: list[str],
    max_samples: int | None,
) -> int:
    try:
        from datasets import Dataset, load_dataset  # type: ignore[import-not-found]
    except ImportError:
        print(
            "Hugging Face 'datasets' package is required for automated FLEURS download.\n"
            "Install it locally (outside tracked code) with:\n"
            "  pip install datasets soundfile librosa",
            file=sys.stderr,
        )
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)
    use_streaming = max_samples is not None and max_samples > 0
    for lang in languages:
        target = output_dir / f"fleurs_{lang}_{split}"
        if use_streaming:
            stream = load_dataset(
                "google/fleurs", lang, split=split, streaming=True
            )
            records = list(itertools.islice(stream, max_samples))
            ds = Dataset.from_list(records)
        else:
            ds = load_dataset("google/fleurs", lang, split=split)
        ds.save_to_disk(str(target))
        print(f"Saved {len(ds)} records to {target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for open dataset inspection and download."""
    parser = argparse.ArgumentParser(
        description="Inspect and download open EN<->TR datasets into gitignored data/raw/."
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List vetted open datasets, licenses, and official URLs.",
    )
    parser.add_argument(
        "--dataset",
        choices=sorted(DATASET_CATALOG.keys()),
        default=None,
        help="Dataset key to inspect or download.",
    )
    parser.add_argument(
        "--split",
        default="test",
        help="Dataset split (default: test).",
    )
    parser.add_argument(
        "--languages",
        default="en_us,tr_tr",
        help="Comma-separated language subset codes (default: en_us,tr_tr).",
    )
    parser.add_argument(
        "--max-samples",
        type=int,
        default=50,
        help="Maximum number of samples per language split (default: 50).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Target directory under data/raw/ (default: data/raw/<dataset>).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate paths and print the download plan without network calls.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list or args.dataset is None:
        print_catalog()
        if args.dataset is None:
            return 0

    entry = DATASET_CATALOG[args.dataset]
    requested_out = args.output_dir or f"data/raw/{entry.key}"
    try:
        safe_out = resolve_safe_output_dir(requested_out)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    languages = [item.strip() for item in args.languages.split(",") if item.strip()]
    use_streaming = args.max_samples is not None and args.max_samples > 0
    if args.dry_run:
        print(
            f"DRY-RUN dataset={entry.key} license={entry.license!r} "
            f"split={args.split} languages={languages} "
            f"max_samples={args.max_samples} streaming={use_streaming} "
            f"output_dir={safe_out}"
        )
        return 0

    if entry.key == "fleurs":
        return _download_fleurs(
            output_dir=safe_out,
            split=args.split,
            languages=languages,
            max_samples=args.max_samples,
        )

    print(
        f"[{entry.key}] {entry.name} ({entry.license}) requires portal/gated access or base audio pairing.\n"
        f"Official source: {entry.url}\n"
        f"Notes: {entry.notes}\n"
        f"Store any downloaded files strictly inside: {safe_out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
