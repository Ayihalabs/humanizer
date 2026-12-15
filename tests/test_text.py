"""SPEC section 2: words, sentences, offsets."""

from __future__ import annotations

import pytest

from aitells.text import Document


def _words(text: str) -> list[str]:
    return [text[w.start : w.end] for w in Document(text).words]


def _sentences(text: str) -> list[str]:
    return [text[s.start : s.end] for s in Document(text).sentences]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("don't stop", ["don't", "stop"]),
        ("don’t stop", ["don’t", "stop"]),
        ("state-of-the-art", ["state-of-the-art"]),
        ("3.14", ["3", "14"]),
        ("snake_case", ["snake", "case"]),
        ("café naïve", ["café", "naïve"]),
        ("a -- b", ["a", "b"]),
        ("", []),
    ],
)
def test_words(text: str, expected: list[str]) -> None:
    assert _words(text) == expected


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("Dr. Smith arrived. He sat down.", 2),
        ("Is it true? Yes! It is.", 3),
        ("The value is 3.14 exactly.", 1),
        ('She said "stop." Then she left.', 2),
        ("Use a list, e.g. this one.", 1),
        ("J. K. Rowling wrote it.", 1),
        ("First paragraph\n\nSecond paragraph", 2),
        ("", 0),
        ("   \n\n  ", 0),
    ],
)
def test_sentence_counts(text: str, count: int) -> None:
    assert len(_sentences(text)) == count


def test_sentence_spans_are_trimmed_and_exact() -> None:
    assert _sentences("  Dr. Smith arrived.  He sat down. ") == [
        "Dr. Smith arrived.",
        "He sat down.",
    ]


def test_closing_quote_belongs_to_the_sentence() -> None:
    assert _sentences("She said “stop.” Then she left.") == [
        "She said “stop.”",
        "Then she left.",
    ]


def test_single_line_break_is_not_a_boundary() -> None:
    assert _sentences("one line\nsame sentence.") == ["one line\nsame sentence."]


def test_blank_lines_with_spaces_break_paragraphs() -> None:
    assert _sentences("alpha\n   \nbeta") == ["alpha", "beta"]


def test_spans_without_words_are_dropped() -> None:
    assert _sentences("Hello. ... !!! World.") == ["Hello.", "World."]


def test_abbreviation_rule_needs_a_single_period() -> None:
    # "?!" after an abbreviation-like token still ends the sentence.
    assert len(_sentences("Is that Dr? Yes.")) == 2


def test_sentence_word_counts() -> None:
    assert Document("One two three. Four five.").sentence_word_counts == (3, 2)


def test_line_col() -> None:
    doc = Document("ab\ncd\n\nef")
    assert doc.line_col(0) == (1, 1)
    assert doc.line_col(1) == (1, 2)
    assert doc.line_col(3) == (2, 1)
    assert doc.line_col(7) == (4, 1)
    assert doc.line_col(8) == (4, 2)


def test_sentence_at() -> None:
    text = "First one. Second one."
    doc = Document(text)
    first, second = doc.sentences
    assert doc.sentence_at(0) == first
    assert doc.sentence_at(text.index("Second")) == second
    assert doc.sentence_at(len("First one.")) is None  # the space between sentences
