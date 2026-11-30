"""One segment per sentence, for every provider.

Both providers return the same kind of segments, one per sentence:
- Groq: ``group_words`` - a new segment starts after a word ending in ``.``,
  ``?`` or ``!`` and after a pause longer than ``WORD_GAP_S``. Commas never
  split. Words may be dicts (Groq JSON) or objects with the same attributes.
- local fallback: ``split_sentences`` - Whisper's own segments are split at
  the same marks; times inside a segment are estimated (see below).

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import re
from typing import Any

# Start a new segment after a pause this long between two words (seconds).
WORD_GAP_S = 1.0
SENTENCE_END = ".?!"


def get_field(item: Any, key: str, default: Any = None) -> Any:
    """``item[key]`` for dicts, ``item.key`` for objects."""
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def group_words(words: list[Any]) -> list[tuple[float, float, str]]:
    """Group word timestamps into ``(start_s, end_s, text)`` segments."""
    out: list[tuple[float, float, str]] = []
    cur: list[str] = []
    seg_start = seg_end = 0.0
    for w in words:
        token = str(get_field(w, "word", "")).strip()
        if not token:
            continue
        start = float(get_field(w, "start", seg_end))
        end = float(get_field(w, "end", start))
        if cur and start - seg_end > WORD_GAP_S:
            out.append((seg_start, seg_end, " ".join(cur)))
            cur = []
        if not cur:
            seg_start = start
        cur.append(token)
        seg_end = end
        if token[-1:] in SENTENCE_END:
            out.append((seg_start, seg_end, " ".join(cur)))
            cur = []
    if cur:
        out.append((seg_start, seg_end, " ".join(cur)))
    return out


_SENTENCE_SPLIT = re.compile(r"(?<=[.?!])\s+")


def split_sentences(start_s: float, end_s: float, text: str) -> list[tuple[float, float, str]]:
    """Split one segment into sentences without word timestamps.

    The segment's time span is shared out by character count, so the inner
    borders are estimates (good to about a second for normal speech). Used by
    the local fallback: asking faster-whisper for word timestamps in 20 s
    chunks made it re-decode the end of each chunk (measured 30 Nov 2026:
    about 5x slower and WER 31% instead of 9% on one recording).
    """
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text.strip()) if s.strip()]
    if len(sentences) <= 1:
        return [(start_s, end_s, text.strip())] if text.strip() else []
    total = sum(len(s) for s in sentences)
    span = max(end_s - start_s, 0.0)
    out, done = [], 0
    for s in sentences:
        a = start_s + span * done / total
        done += len(s)
        b = start_s + span * done / total
        out.append((round(a, 3), round(b, 3), s))
    return out
