"""SPEC sections 2.4 and 12: paragraphs and measurements."""

from __future__ import annotations

import random
from typing import Any

import pytest

from aitells import analyze
from aitells.measures import (
    MEASURES,
    count_hedges,
    crosses,
    get_measure,
    lexical_variety,
)
from aitells.registry import all_signals
from aitells.report import measurement_lines
from aitells.text import Document

EM_DASH = chr(0x2014)


def _words(count: int, word: str = "word") -> str:
    return " ".join([word] * count)


def _sentence(words: int) -> str:
    return _words(words) + "."


def _value(text: str, measure_id: str) -> float | None:
    return get_measure(measure_id).compute(Document(text))


def _row(text: str, measure_id: str, **kwargs: Any) -> dict[str, Any]:
    rows: list[dict[str, Any]] = analyze(text, **kwargs).to_dict()["measurements"]
    (row,) = [r for r in rows if r["id"] == measure_id]
    return row


# --- 2.4 paragraphs ---------------------------------------------------------


def test_paragraphs() -> None:
    text = "  First one.\nStill first.  \n\n * * * \n\n\n Second. \n"
    doc = Document(text)
    assert [text[p.start : p.end] for p in doc.paragraphs] == [
        "First one.\nStill first.",
        "Second.",
    ]
    assert doc.paragraph_word_counts == (4, 1)


def test_no_paragraphs() -> None:
    assert Document("").paragraphs == ()
    assert Document(" \n\n ... \n").paragraphs == ()


# --- 12 measurements --------------------------------------------------------


def test_mean_sentence_length() -> None:
    assert _value("One two three. Four five.", "mean_sentence_length") == 2.5
    assert _value("", "mean_sentence_length") is None


def test_sentence_length_cv_needs_ten_sentences() -> None:
    assert _value(" ".join(_sentence(5) for _ in range(9)), "sentence_length_cv") is None
    assert _value(" ".join(_sentence(5) for _ in range(10)), "sentence_length_cv") == 0.0
    # Lengths 13 and 27: mean 20, population sd 7.
    text = " ".join(_sentence(n) for n in [13, 27] * 6)
    assert _value(text, "sentence_length_cv") == pytest.approx(0.35)


def test_short_sentence_share() -> None:
    text = " ".join(_sentence(n) for n in [5, 7, 8, 20] * 3)
    assert _value(text, "short_sentence_share") == 0.5
    assert _value(" ".join(_sentence(5) for _ in range(9)), "short_sentence_share") is None


def test_paragraph_length_cv() -> None:
    def paragraphs(lengths: list[int]) -> str:
        return "\n\n".join(_sentence(n) for n in lengths)

    assert _value(paragraphs([50] * 5), "paragraph_length_cv") is None
    assert _value(paragraphs([50] * 6), "paragraph_length_cv") == 0.0
    assert _value(paragraphs([30, 50] * 3), "paragraph_length_cv") == pytest.approx(0.25)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" ".join(f"w{i}" for i in range(200)), 1.0),
        (_words(200), 0.01),
        (" ".join(["tick", "tock"] * 100), 0.02),
        (" ".join(["Tick", "tick", "TICK", "tick"] * 50), 0.01),  # case is ignored
        (_words(199), None),
    ],
)
def test_lexical_variety(text: str, expected: float | None) -> None:
    value = _value(text, "lexical_variety")
    assert value == expected if expected is None else value == pytest.approx(expected)


def test_lexical_variety_matches_the_definition() -> None:
    rng = random.Random(7)
    vocabulary = [f"w{i}" for i in range(60)]
    words = [rng.choice(vocabulary) for _ in range(431)]
    windows = [len(set(words[i : i + 100])) / 100 for i in range(len(words) - 99)]
    assert len(windows) == 431 - 99
    expected = sum(windows) / len(windows)
    assert lexical_variety(Document(" ".join(words))) == pytest.approx(expected)


def test_lexical_variety_does_not_fall_with_length() -> None:
    base = " ".join(f"w{i % 150}" for i in range(300))
    assert _value(base, "lexical_variety") == pytest.approx(
        _value(base + " " + base, "lexical_variety")
    )


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("It may rain in May. May we go?", 2),
        ("Often it seems to work; it tends  to.", 3),
        ("Maybe the likelihood is high.", 0),
        ("It is LIKELY, perhaps, in some cases.", 3),
        ("In May 2023 we began.", 0),
    ],
)
def test_count_hedges(text: str, count: int) -> None:
    assert count_hedges(Document(text)) == count


def test_hedges_per_1000_words() -> None:
    text = _words(246) + " may often tends to"
    assert _value(text, "hedges_per_1000_words") == pytest.approx(12.0)
    assert _value(_words(195) + " may often tends to", "hedges_per_1000_words") is None


def test_em_dashes_per_1000_words() -> None:
    assert _value(_words(250) + f" {EM_DASH}" * 3, "em_dashes_per_1000_words") == pytest.approx(
        12.0
    )
    assert _value(_words(199) + f" {EM_DASH}" * 3, "em_dashes_per_1000_words") is None
    assert _value(_words(250), "em_dashes_per_1000_words") == 0.0


# --- measurements in a report ----------------------------------------------


def test_report_lists_every_measurement_in_order() -> None:
    rows = analyze("A short text.").to_dict()["measurements"]
    assert [row["id"] for row in rows] == [m.id for m in MEASURES]
    assert [row["name"] for row in rows] == [m.name for m in MEASURES]
    for row in rows:
        assert list(row) == [
            "id",
            "name",
            "value",
            "signal_id",
            "threshold",
            "flag_when",
            "flagged",
        ]
    assert [row["value"] for row in rows] == [3.0, *[None] * 8]
    assert not any(row["flagged"] for row in rows)


def test_values_are_rounded_to_the_measurements_decimals() -> None:
    text = " ".join(_sentence(n) for n in [3, 4, 4] * 4)
    assert _row(text, "mean_sentence_length")["value"] == 3.7
    assert _row(text, "sentence_length_cv")["value"] == 0.13


def test_measurement_with_a_signal() -> None:
    uniform = " ".join(_sentence(12) for _ in range(12))
    row = _row(uniform, "sentence_length_cv")
    assert row == {
        "id": "sentence_length_cv",
        "name": "Sentence length variation",
        "value": 0.0,
        "signal_id": "STR002",
        "threshold": 0.3,
        "flag_when": "below",
        "flagged": True,
    }
    varied = " ".join(_sentence(n) for n in [2, 14, 5, 25, 3, 9, 30, 4, 12, 7, 20, 3])
    assert _row(varied, "sentence_length_cv")["flagged"] is False


def test_measurement_without_a_signal() -> None:
    row = _row(_words(250), "hedges_per_1000_words")
    assert (row["value"], row["signal_id"], row["threshold"], row["flag_when"]) == (
        0.0,
        None,
        None,
        None,
    )
    assert row["flagged"] is False


def test_threshold_is_hidden_when_the_signal_was_not_run() -> None:
    uniform = " ".join(_sentence(12) for _ in range(12))
    for kwargs in ({"disable": ["STR002"]}, {"only": ["LEX001"]}):
        row = _row(uniform, "sentence_length_cv", **kwargs)
        assert row["value"] == 0.0
        assert (row["signal_id"], row["threshold"], row["flag_when"]) == (None, None, None)
        assert row["flagged"] is False


def test_em_dashes_above_the_threshold_but_too_few_to_flag() -> None:
    row = _row(_words(250) + f" {EM_DASH}" * 2, "em_dashes_per_1000_words")
    assert (row["value"], row["threshold"], row["flag_when"]) == (8.0, 4.0, "at_or_above")
    assert row["flagged"] is False


def test_a_flagged_measurement_is_on_the_flagged_side() -> None:
    texts = [
        " ".join(_sentence(12) for _ in range(12)),
        "\n\n".join(_sentence(40) for _ in range(8)),
        _words(250) + f" {EM_DASH}" * 5,
        " ".join(_sentence(n) for n in [2, 14, 5, 25, 3, 9, 30, 4, 12, 7, 20, 3]),
        " ".join(a + b + c for a in "bdfghjklmnprstv" for b in "aeiou" for c in "nst"),
    ]
    signals = {s.id: s for s in all_signals()}
    seen = set()
    for text in texts:
        for row in analyze(text).to_dict()["measurements"]:
            if row["flagged"]:
                seen.add(row["signal_id"])
                assert crosses(row["value"], row["threshold"], row["flag_when"])
                assert signals[row["signal_id"]].measure_id == row["id"]
    assert seen == {"STR002", "STR005", "FMT003", "STA004"}


def test_measurements_do_not_count_as_findings() -> None:
    data = analyze(_words(250)).to_dict()
    assert data["summary"]["total"] == len(data["findings"]) == 0


def test_text_lines() -> None:
    text = "\n\n".join(_sentence(40) for _ in range(8)) + f" {EM_DASH}" * 4
    lines = measurement_lines(analyze(text).to_dict()["measurements"])
    assert lines[0] == "Measurements:"
    assert "  Mean sentence length: 40.0 words" in lines
    assert "  Sentence length variation: not measured (needs at least 10 sentences)" in lines
    assert "  Paragraph length variation: 0.00 (STR005 flags below 0.30) FLAGGED" in lines
    assert "  Lexical variety: 0.01 (STA004 flags at or above 0.78)" in lines
    assert "  Em dashes: 12.5 per 1000 words (FMT003 flags at or above 4.0) FLAGGED" in lines


def test_unknown_measurement() -> None:
    with pytest.raises(ValueError, match="unknown measurement"):
        get_measure("nope")
