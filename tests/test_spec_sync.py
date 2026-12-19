"""The spec and the code must say the same thing (SPEC section 5.1)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aitells import analyze
from aitells.languages import COMMON_WORDS
from aitells.measures import HEDGES, HEDGES_FR, MEASURES
from aitells.model import Scope, Signal
from aitells.registry import all_signals
from aitells.signals import content, formatting, lexical

ROOT = Path(__file__).resolve().parents[1]
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")

_ROW_RE = re.compile(
    r"^\| ([A-Z]{3}\d{3}) \| ([\w-]+) \| (\w+) \| (\w+) \| (\w+) \| (\w+) \|$", re.MULTILINE
)
_LIST_RE = re.compile(r"```text list=(\w+)\n(.*?)\n```", re.DOTALL)

CODE_LISTS = {
    "LEX001": lexical.STOCK_VOCABULARY,
    "LEX002": lexical.STOCK_PHRASES,
    "FMT001": formatting.CHATBOT_BOILERPLATE,
    "HEDGES": HEDGES,
    "LEX001_FR": lexical.STOCK_VOCABULARY_FR,
    "LEX002_FR": lexical.STOCK_PHRASES_FR,
    "FMT001_FR": formatting.CHATBOT_BOILERPLATE_FR,
    "HEDGES_FR": HEDGES_FR,
    "COMMON_EN": tuple(COMMON_WORDS["en"]),
    "COMMON_FR": tuple(COMMON_WORDS["fr"]),
}


def _catalogue() -> dict[str, tuple[str, str, str, str, str]]:
    rows = {
        m.group(1): (m.group(2), m.group(3), m.group(4), m.group(5), m.group(6))
        for m in _ROW_RE.finditer(SPEC)
    }
    assert rows, "catalogue table not found in SPEC.md"
    return rows


def test_implemented_rows_match_the_registry() -> None:
    implemented = {
        signal_id: row[:4] for signal_id, row in _catalogue().items() if row[4] == "implemented"
    }
    registry = {
        s.id: (s.name, s.group.value, s.scope.value, s.strength.value) for s in all_signals()
    }
    assert registry == implemented


def test_catalogue_statuses_are_known() -> None:
    assert {row[4] for row in _catalogue().values()} <= {"implemented", "planned", "retired"}


def test_spec_lists_match_the_code() -> None:
    spec_lists = {m.group(1): m.group(2).split("\n") for m in _LIST_RE.finditer(SPEC)}
    assert spec_lists.keys() == CODE_LISTS.keys()
    for signal_id, entries in spec_lists.items():
        assert len(entries) == len(set(entries)), f"{signal_id}: duplicate entry in SPEC.md"
        assert sorted(entries) == sorted(CODE_LISTS[signal_id]), signal_id


def test_the_lists_of_cnt001_match_the_code() -> None:
    """SPEC section 5.10 gives the lists its forms are built from in one table."""
    section = SPEC[SPEC.index("### 5.10 CNT001") : SPEC.index("### 5.11 ")]
    table = section[section.index("| List | Entries |") : section.index("Rules:")]
    rows = re.findall(r"^\| ([a-z ]+) \| ([^|]+) \|$", table, flags=re.MULTILINE)
    spec_lists = {name: tuple(entries.split(", ")) for name, entries in rows}
    assert spec_lists == content.CNT001_LISTS
    for name, entries in spec_lists.items():
        assert len(entries) == len(set(entries)), f"{name}: duplicate entry in SPEC.md"


@pytest.mark.parametrize("signal", all_signals(), ids=lambda s: s.id)
def test_registry_examples_behave_as_labelled(signal: Signal) -> None:
    if signal.models or signal.judges:
        # Its examples are a language model's ranks (SPEC section 13) or a judge's
        # answers (section 14), which a line of text cannot carry. The tests in
        # tests/test_predict.py and tests/test_judge.py cover its spec table.
        assert not signal.flagged_examples and not signal.clean_examples
        return
    if signal.scope is Scope.SPAN:
        assert signal.flagged_examples, "span signals need a flagged example"
        assert signal.clean_examples, "span signals need a clean example"
    for example in signal.flagged_examples:
        assert analyze(example, only=[signal.id]).findings, example
    for example in signal.clean_examples:
        assert not analyze(example, only=[signal.id]).findings, example


_MEASURE_ROW_RE = re.compile(
    r"^\| `(\w+)` \| ([^|]+) \| [^|]+ \| ([^|]+) \| (\d) \| ([^|]+) \|$", re.MULTILINE
)


def test_measurement_table_matches_the_code() -> None:
    users = {s.measure_id: s for s in all_signals() if s.measure_id}
    expected = []
    for measure in MEASURES:
        user = users.get(measure.id)
        if user is None or user.threshold is None:
            signal = "none"
        else:
            direction = "below" if user.flag_when == "below" else "at or above"
            signal = f"{user.id} {direction} {user.threshold:.{measure.digits}f}"
        expected.append((measure.id, measure.name, measure.needs, str(measure.digits), signal))
    rows = [
        (m.group(1), m.group(2), f"at least {m.group(3)}", m.group(4), m.group(5))
        for m in _MEASURE_ROW_RE.finditer(SPEC)
    ]
    assert rows == expected


def test_document_signals_with_a_threshold_use_a_measurement() -> None:
    for signal in all_signals():
        if signal.scope is Scope.DOCUMENT:
            assert signal.measure_id, f"{signal.id} has no measurement"
        else:
            assert not signal.measure_id


def test_the_french_lists_of_cnt001_match_the_code() -> None:
    """SPEC section 5.10 gives the French lists in a table of their own."""
    section = SPEC[SPEC.index("### 5.10 CNT001") : SPEC.index("### 5.11 ")]
    table = section[section.index("| French list | Entries |") : section.index("French rules:")]
    rows = re.findall(r"^\| ([^|]+) \| ([^|]+) \|$", table, flags=re.MULTILINE)[2:]
    spec_lists = {name: tuple(entries.split(", ")) for name, entries in rows}
    assert spec_lists == content.CNT001_LISTS_FR
    for name, entries in spec_lists.items():
        assert len(entries) == len(set(entries)), f"{name}: duplicate entry in SPEC.md"
    # Every list is used by a form, and the forms carry the letters of the spec's table.
    assert list(content.FORMS_FR) == list("bcdefgh")
    assert re.findall(r"^\| ([a-h])\. ", section, flags=re.MULTILINE) == list("abcdefgh")


def test_the_language_table_matches_the_registry() -> None:
    """SPEC section 15.2 says which signals run in which language."""
    section = SPEC[SPEC.index("### 15.2 ") :]
    rows = dict(re.findall(r"^\| ([A-Z]{3}\d{3}) \| ([a-z, ]+) \|$", section, flags=re.MULTILINE))
    assert rows == {signal.id: ", ".join(signal.languages) for signal in all_signals()}


def test_french_thresholds_in_the_spec_match_the_code() -> None:
    by_id = {signal.id: signal for signal in all_signals()}
    assert by_id["STA004"].other_thresholds == (("fr", 0.75),)
    assert "at or above 0.78, or at or above 0.75 in a text\nread in French" in SPEC
    assert by_id["STR005"].other_thresholds == ()
    assert by_id["STR005"].threshold_for("fr") == by_id["STR005"].threshold == 0.30
    for signal in all_signals():
        for language, _ in signal.other_thresholds:
            assert language in signal.languages
