"""Sentence grouping of word timestamps.

These tests were written BEFORE the grouping moved into a shared helper
(used by Groq and by the local fallback), against the Groq code as it was in
commit 547395d. They pin that behaviour: the refactor must not change a
single segment text or timestamp.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.asr.groq_adapter import _group_words


def w(word, start, end):
    return {"word": word, "start": start, "end": end}


def test_splits_after_sentence_end_marks():
    words = [w("Is", 0.0, 0.2), w("it", 0.2, 0.3), w("ready?", 0.3, 0.7),
             w("Yes!", 0.9, 1.2), w("Great.", 1.4, 1.8)]
    assert _group_words(words) == [(0.0, 0.7, "Is it ready?"), (0.9, 1.2, "Yes!"), (1.4, 1.8, "Great.")]


def test_comma_does_not_split():
    words = [w("Okay,", 0.0, 0.3), w("so,", 0.4, 0.6), w("next", 0.7, 0.9), w("item.", 0.9, 1.3)]
    assert _group_words(words) == [(0.0, 1.3, "Okay, so, next item.")]


def test_long_pause_splits_without_punctuation():
    # a gap of more than 1.0 s between words starts a new segment
    words = [w("first", 0.0, 0.4), w("part", 0.4, 0.8), w("second", 1.81, 2.2), w("part", 2.2, 2.6)]
    assert _group_words(words) == [(0.0, 0.8, "first part"), (1.81, 2.6, "second part")]


def test_pause_of_exactly_one_second_does_not_split():
    words = [w("one", 0.0, 0.5), w("two", 1.5, 1.9)]
    assert _group_words(words) == [(0.0, 1.9, "one two")]


def test_unpunctuated_tail_becomes_last_segment():
    # the chunk was cut mid-sentence at the 20 s border
    words = [w("Done.", 0.0, 0.5), w("Now", 0.7, 0.9), w("the", 0.9, 1.0), w("budget", 1.0, 1.4)]
    assert _group_words(words) == [(0.0, 0.5, "Done."), (0.7, 1.4, "Now the budget")]


def test_blank_tokens_are_skipped_and_spaces_stripped():
    words = [w(" Hello", 0.0, 0.3), w("   ", 0.3, 0.4), w("", 0.4, 0.5), w(" team. ", 0.5, 0.9)]
    assert _group_words(words) == [(0.0, 0.9, "Hello team.")]


def test_abbreviation_period_splits_too():
    # known limitation, pinned on purpose: "Mr." ends a segment
    words = [w("Ask", 0.0, 0.2), w("Mr.", 0.2, 0.5), w("Smith.", 0.5, 0.9)]
    assert _group_words(words) == [(0.0, 0.5, "Ask Mr."), (0.5, 0.9, "Smith.")]


def test_missing_times_fall_back_to_previous_end():
    words = [w("Hi", 0.0, 0.3), {"word": "there."}]
    assert _group_words(words) == [(0.0, 0.3, "Hi there.")]


def test_attribute_objects_work_like_dicts():
    # faster-whisper returns Word objects with attributes, not dicts
    words = [SimpleNamespace(word=" Good", start=0.0, end=0.3, probability=0.9),
             SimpleNamespace(word=" morning.", start=0.3, end=0.8, probability=0.9)]
    assert _group_words(words) == [(0.0, 0.8, "Good morning.")]


def test_empty_input():
    assert _group_words([]) == []


@pytest.mark.parametrize("n", [1, 50, 400])
def test_many_words_keep_order_and_cover_all_words(n):
    words = []
    t = 0.0
    for i in range(n):
        token = f"w{i}." if i % 7 == 6 else f"w{i}"
        words.append(w(token, t, t + 0.3))
        t += 0.35
    out = _group_words(words)
    assert " ".join(text for _, _, text in out).split() == [x["word"] for x in words]
    assert [s for s, _, _ in out] == sorted(s for s, _, _ in out)
    assert all(a <= b for a, b, _ in out)


# ---------------------------------------- split_sentences (local fallback)
from app.services.asr.segmenting import split_sentences  # noqa: E402


def test_split_sentences_shares_time_by_characters():
    out = split_sentences(10.0, 14.0, " Hi there. How are you today? ")
    assert [t for _, _, t in out] == ["Hi there.", "How are you today?"]
    assert out[0][0] == 10.0 and out[-1][1] == 14.0
    assert out[0][1] == out[1][0] == round(10.0 + 4.0 * 9 / 27, 3)


def test_split_sentences_leaves_single_sentences_and_commas_alone():
    assert split_sentences(0.0, 2.0, " Okay, so next item") == [(0.0, 2.0, "Okay, so next item")]
    assert split_sentences(0.0, 2.0, "   ") == []
    assert split_sentences(0.0, 2.0, "Version 2.5 is out.") == [(0.0, 2.0, "Version 2.5 is out.")]
