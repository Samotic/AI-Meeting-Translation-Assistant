"""Tests for synthetic EN<->TR test set, dataset docs, consent form, and download script."""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
JSON_PATH = REPO_ROOT / "data" / "samples" / "synthetic_meeting_en_tr.json"
CSV_PATH = REPO_ROOT / "data" / "samples" / "synthetic_meeting_en_tr.csv"
DATA_README = REPO_ROOT / "data" / "README.md"
CONSENT_DOC = REPO_ROOT / "docs" / "consent-and-recording-protocol.md"
DOWNLOAD_SCRIPT = REPO_ROOT / "data" / "scripts" / "download_open_datasets.py"

EXPECTED_CATEGORIES = {
    "greeting",
    "action_item",
    "date_time",
    "numbers",
    "named_entity",
    "technical_term",
}


def test_synthetic_json_and_csv_are_valid_and_synchronized() -> None:
    """Both JSON and CSV synthetic samples exist, match identically, and span all categories."""
    assert JSON_PATH.is_file()
    assert CSV_PATH.is_file()

    json_rows = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    assert isinstance(json_rows, list)
    assert 30 <= len(json_rows) <= 50
    assert len(json_rows) == 40

    with CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))

    assert csv_rows == json_rows

    ids = [row["id"] for row in json_rows]
    assert len(set(ids)) == len(json_rows)
    assert all(re.fullmatch(r"SYN-\d{3}", item_id) for item_id in ids)

    categories = {row["category"] for row in json_rows}
    assert categories == EXPECTED_CATEGORIES

    directions = {row["source_direction"] for row in json_rows}
    assert directions == {"en->tr", "tr->en"}

    for row in json_rows:
        assert row["en"].strip()
        assert row["tr"].strip()
        assert row["en"] != row["tr"]


def test_synthetic_dataset_contains_no_pii_or_secrets() -> None:
    """Synthetic dataset must not contain emails, phones, national IDs, or API keys."""
    raw_json = JSON_PATH.read_text(encoding="utf-8")
    raw_csv = CSV_PATH.read_text(encoding="utf-8")
    combined = raw_json + "\n" + raw_csv

    email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    phone_re = re.compile(r"(?:\+\d{1,3}[\s-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}")
    national_id_re = re.compile(r"\b\d{11}\b")
    api_key_re = re.compile(r"\b(?:sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b")

    assert email_re.search(combined) is None
    assert phone_re.search(combined) is None
    assert national_id_re.search(combined) is None
    assert api_key_re.search(combined) is None


def test_data_readme_and_consent_protocol_document_required_sections() -> None:
    """data/README.md and consent doc cover all 5 datasets, licenses, and deletion rules."""
    assert DATA_README.is_file()
    readme_text = DATA_README.read_text(encoding="utf-8")
    for expected in (
        "Mozilla Common Voice",
        "Google FLEURS",
        "CoVoST 2",
        "FLORES+",
        "MuST-C",
        "CC0-1.0",
        "CC BY 4.0",
        "CC BY-SA 4.0",
        "CC BY-NC-ND 4.0",
    ):
        assert expected in readme_text

    assert CONSENT_DOC.is_file()
    consent_text = CONSENT_DOC.read_text(encoding="utf-8").lower()
    for expected in (
        "explicit consent",
        "24 hours",
        "7 days",
        "data/recordings/",
        "r6",
    ):
        assert expected in consent_text


def test_download_script_list_dry_run_and_path_guard() -> None:
    """download_open_datasets.py supports --list / --dry-run and blocks unsafe output paths."""
    assert DOWNLOAD_SCRIPT.is_file()

    list_proc = subprocess.run(
        [sys.executable, str(DOWNLOAD_SCRIPT), "--list"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert list_proc.returncode == 0, list_proc.stderr
    assert "Google FLEURS" in list_proc.stdout
    assert "Mozilla Common Voice" in list_proc.stdout

    dry_proc = subprocess.run(
        [
            sys.executable,
            str(DOWNLOAD_SCRIPT),
            "--dataset",
            "fleurs",
            "--split",
            "test",
            "--languages",
            "en_us,tr_tr",
            "--max-samples",
            "25",
            "--dry-run",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry_proc.returncode == 0, dry_proc.stderr
    assert "DRY-RUN dataset=fleurs" in dry_proc.stdout
    assert "streaming=True" in dry_proc.stdout

    # Writing into tracked data/samples/ must be refused.
    unsafe_proc = subprocess.run(
        [
            sys.executable,
            str(DOWNLOAD_SCRIPT),
            "--dataset",
            "fleurs",
            "--output-dir",
            "data/samples/evil",
            "--dry-run",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert unsafe_proc.returncode != 0
    assert "Refusing to write outside" in unsafe_proc.stderr


def test_gitignore_allows_data_samples_and_ignores_raw_and_recordings(
    tmp_path: Path,
) -> None:
    """Verify .gitignore keeps data/samples/ tracked while ignoring raw/ and recordings/."""
    shutil.copy2(REPO_ROOT / ".gitignore", tmp_path / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)

    for ignored_rel in (
        "data/raw/fleurs/test.parquet",
        "data/recordings/spk01_syn001.wav",
    ):
        proc = subprocess.run(
            ["git", "check-ignore", "-q", ignored_rel],
            cwd=tmp_path,
            check=False,
        )
        assert proc.returncode == 0, f"Expected .gitignore to ignore {ignored_rel}"

    for tracked_rel in (
        "data/README.md",
        "data/samples/synthetic_meeting_en_tr.json",
        "data/samples/synthetic_meeting_en_tr.csv",
        "data/scripts/download_open_datasets.py",
    ):
        proc = subprocess.run(
            ["git", "check-ignore", "-q", tracked_rel],
            cwd=tmp_path,
            check=False,
        )
        assert proc.returncode == 1, f"Expected .gitignore NOT to ignore {tracked_rel}"


def test_download_fleurs_uses_streaming_and_pulls_only_max_samples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_download_fleurs streams only max_samples records instead of downloading the full split."""
    spec = importlib.util.spec_from_file_location(
        "download_open_datasets", DOWNLOAD_SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["download_open_datasets"] = module
    spec.loader.exec_module(module)

    calls: list[tuple[str, str, str, bool]] = []
    consumed_per_lang: dict[str, int] = {}
    saved_targets: list[tuple[Path, int]] = []

    class FakeDataset:
        def __init__(self, rows: list[dict[str, object]]) -> None:
            self._rows = rows

        @classmethod
        def from_list(cls, rows: list[dict[str, object]]) -> FakeDataset:
            return cls(rows)

        def save_to_disk(self, target_dir: str) -> None:
            path = Path(target_dir)
            path.mkdir(parents=True, exist_ok=True)
            saved_targets.append((path, len(self._rows)))

        def __len__(self) -> int:
            return len(self._rows)

    def fake_load_dataset(
        repo_id: str, lang: str, *, split: str, streaming: bool = False
    ):
        calls.append((repo_id, lang, split, streaming))
        consumed_per_lang[lang] = 0

        def _iter():
            for idx in range(100):
                consumed_per_lang[lang] += 1
                yield {"id": idx, "lang": lang, "transcription": f"sample {idx}"}

        return _iter()

    fake_datasets_mod = types.ModuleType("datasets")
    fake_datasets_mod.Dataset = FakeDataset  # type: ignore[attr-defined]
    fake_datasets_mod.load_dataset = fake_load_dataset  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "datasets", fake_datasets_mod)

    rc = module._download_fleurs(
        output_dir=tmp_path,
        split="test",
        languages=["en_us", "tr_tr"],
        max_samples=3,
    )
    assert rc == 0
    assert calls == [
        ("google/fleurs", "en_us", "test", True),
        ("google/fleurs", "tr_tr", "test", True),
    ]
    assert consumed_per_lang == {"en_us": 3, "tr_tr": 3}
    assert saved_targets == [
        (tmp_path / "fleurs_en_us_test", 3),
        (tmp_path / "fleurs_tr_tr_test", 3),
    ]
