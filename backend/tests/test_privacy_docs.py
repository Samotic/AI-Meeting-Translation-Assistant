"""Tests verifying docs/privacy.md traceability, checklists, and non-legal wording."""

from __future__ import annotations

import re
from pathlib import Path

from app.models import Base, MeetingSession, MeetingSummary, TranscriptSegment

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
PRIVACY_DOC = REPO_ROOT / "docs" / "privacy.md"
CHECKLIST_DOC = REPO_ROOT / "docs" / "privacy-checklist.md"
PR_TEMPLATE = REPO_ROOT / ".github" / "pull_request_template.md"


def test_privacy_docs_and_pr_template_exist_with_required_sections() -> None:
    """docs/privacy.md includes every required privacy section, R4/R5 TBDs, and TR/EN copy."""
    assert PRIVACY_DOC.is_file()
    assert CHECKLIST_DOC.is_file()
    assert PR_TEMPLATE.is_file()

    text = PRIVACY_DOC.read_text(encoding="utf-8")

    required_markers = (
        "## 1. Microphone Permission",
        "## 2. Processing Location",
        "TBD — R4",
        "TBD — R5",
        "## 3. What Data Is Stored / Not Stored",
        "## 4. Retention Period and Automatic Deletion",
        "purge_expired",
        "## 5. User Deletion Flow",
        "DELETE /api/sessions/",
        "## 6. Secret Management",
        "## 7. Logging and Error Response Policy",
        "SensitiveDataFilter",
        "## 8. Threat Model",
        "## 9. Known Limitations",
        "## 10. Code-to-Commitment Traceability Summary",
        "## 11. Short Frontend (R2) Privacy Notice Copy",
        "- **TR:**",
        "- **EN:**",
    )
    for marker in required_markers:
        assert marker in text, f"Missing required section/marker: {marker}"


def test_privacy_docs_make_no_legal_compliance_claims() -> None:
    """Documents describe technical controls only and avoid KVKK/GDPR compliance claims."""
    forbidden_re = re.compile(
        r"(?i)(?:kvkk(?:'ya|'a)?\s+uyumlu|gdpr(?:'a|'e)?\s+uyumlu|"
        r"kvkk\s+compliant|gdpr\s+compliant|hukuken\s+uyumlu|legally\s+compliant)"
    )

    for path in (PRIVACY_DOC, CHECKLIST_DOC, PR_TEMPLATE):
        content = path.read_text(encoding="utf-8")
        assert forbidden_re.search(content) is None, (
            f"Unexpected legal compliance claim found in {path}"
        )


def test_privacy_doc_lists_every_orm_column_and_existing_traceability_files() -> None:
    """Every ORM column and traceability file path referenced in docs/privacy.md exists."""
    text = PRIVACY_DOC.read_text(encoding="utf-8")

    for model_cls in (MeetingSession, TranscriptSegment, MeetingSummary):
        table = Base.metadata.tables[model_cls.__tablename__]
        for col in table.columns:
            assert f"`{col.name}`" in text, (
                f"Column {model_cls.__tablename__}.{col.name} missing from docs/privacy.md"
            )

    start_idx = text.index("## 10. Code-to-Commitment Traceability Summary")
    end_idx = text.index("## 11. Short Frontend (R2)")
    traceability_section = text[start_idx:end_idx]

    referenced_paths = re.findall(
        r"`((?:backend|docs|data)/[A-Za-z0-9_./-]+|\.(?:gitignore|env\.example|pre-commit-config\.yaml))`",
        traceability_section,
    )
    assert len(referenced_paths) >= 15

    for rel_path in referenced_paths:
        target = REPO_ROOT / rel_path
        assert target.is_file(), (
            f"Traceability path in docs/privacy.md does not exist on disk: {rel_path}"
        )


def test_checklists_contain_actionable_privacy_checkboxes() -> None:
    """Both docs/privacy-checklist.md and PR template have checkable privacy items."""
    checklist_text = CHECKLIST_DOC.read_text(encoding="utf-8")
    pr_text = PR_TEMPLATE.read_text(encoding="utf-8")

    for doc_name, content in (
        ("docs/privacy-checklist.md", checklist_text),
        (".github/pull_request_template.md", pr_text),
    ):
        checkboxes = re.findall(r"^- \[ \] .+", content, flags=re.MULTILINE)
        assert len(checkboxes) >= 8, f"Too few checkboxes in {doc_name}"

        lowered = content.lower()
        for keyword in (
            "personal data",
            "raw audio",
            "delete /api/sessions/",
            "log",
            "secret",
        ):
            assert keyword in lowered, f"Missing {keyword!r} check in {doc_name}"
