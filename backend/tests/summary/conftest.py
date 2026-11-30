"""Test setup for the meeting summary service (T04).

* puts ``backend/`` on sys.path (namespace packages, no shared config)
* live tests call the real Groq API: set ASR_RUN_LIVE=1 (same switch as the
  ASR live tests) and GROQ_API_KEY

    python -m pytest backend/tests/summary

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_SUMMARY_ENV = ["SUMMARY_PROVIDER", "SUMMARY_GROQ_MODEL", "SUMMARY_TPM", "SUMMARY_TIMEOUT_S", "SUMMARY_MAX_RETRIES"]


def pytest_configure(config):
    config.addinivalue_line("markers", "live: calls the real Groq API (set ASR_RUN_LIVE=1 and GROQ_API_KEY)")


def pytest_collection_modifyitems(config, items):
    if os.getenv("ASR_RUN_LIVE") == "1":
        return
    skip_live = pytest.mark.skip(reason="live Groq test: set ASR_RUN_LIVE=1 to run")
    for item in items:
        if "summary" in Path(str(item.fspath)).parts and "live" in item.keywords:
            item.add_marker(skip_live)


@pytest.fixture(autouse=True)
def _clean_summary_env(monkeypatch, request):
    """Offline tests must not depend on the developer's .env settings."""
    if "live" in request.keywords:
        return
    for name in _SUMMARY_ENV:
        monkeypatch.delenv(name, raising=False)
