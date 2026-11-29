"""Shared helpers for the T04 scripts (not part of the backend).

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
DIALOGUE_DIR = Path(__file__).resolve().parent / "dialogues"
PRIVATE_DIR = REPO_ROOT / "private"  # git-ignored: recordings, results, notes


def bootstrap() -> None:
    """Make ``app.services.asr`` importable and load the repo's .env file."""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    try:
        from dotenv import load_dotenv
    except ImportError:
        print("note: python-dotenv not installed; .env is not loaded", file=sys.stderr)
        return
    load_dotenv(REPO_ROOT / ".env", override=False)


def fmt_ms(ms: int) -> str:
    """12345 -> '00:12.3'"""
    total_s = ms / 1000.0
    minutes = int(total_s // 60)
    return f"{minutes:02d}:{total_s - minutes * 60:04.1f}"


# ------------------------------------------------------------------ dialogues
def read_dialogue(path: Path) -> str:
    """Spoken text of a dialogue file: drops '#' comment lines and the
    'Speaker:' label at the start of each line."""
    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^[A-Z][A-Za-z]*:\s*", "", line)
        words.append(line)
    return " ".join(words)


# ---------------------------------------------------------------- normalizer
_NUMBERS = {
    w: str(i)
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}
_SPELLING = {"ok": "okay", "alright": "all right", "mhm": "", "um": "", "uh": ""}
# Contractions are expanded on both sides, as in Whisper's English text
# normaliser: "I'll" vs "I will" is a writing choice, not a recognition error.
_CONTRACTIONS = {
    "i'm": "i am", "i'll": "i will", "i've": "i have", "i'd": "i would",
    "you're": "you are", "you'll": "you will", "you've": "you have",
    "we're": "we are", "we'll": "we will", "we've": "we have",
    "they're": "they are", "they'll": "they will", "they've": "they have",
    "it's": "it is", "that's": "that is", "what's": "what is", "there's": "there is",
    "here's": "here is", "let's": "let us", "he's": "he is", "she's": "she is",
    "don't": "do not", "doesn't": "does not", "didn't": "did not", "isn't": "is not",
    "aren't": "are not", "wasn't": "was not", "weren't": "were not", "can't": "can not",
    "cannot": "can not", "won't": "will not", "wouldn't": "would not", "shouldn't": "should not",
    "couldn't": "could not", "haven't": "have not", "hasn't": "has not", "hadn't": "had not",
}


def normalize(text: str) -> str:
    """Text normalisation applied to both reference and hypothesis before WER.

    lower-case; curly quotes -> '; hyphens/slashes -> space; drop punctuation
    (keep apostrophes inside words); contractions expanded (i'll -> i will);
    number words 0-20 -> digits; a few spelling variants unified; filler
    words (um, uh) removed.
    """
    t = text.lower().replace("’", "'").replace("‘", "'").replace("e-mail", "email")
    t = re.sub(r"[-–—/]", " ", t)
    t = re.sub(r"[^\w\s']", " ", t)
    t = re.sub(r"(?<!\w)'|'(?!\w)", " ", t)
    out = []
    for w in t.split():
        w = _SPELLING.get(w, w)
        w = _CONTRACTIONS.get(w, w)
        w = _NUMBERS.get(w, w)
        if w:
            out.extend(w.split())
    return " ".join(out)
