"""SPEC sections 3 and 4: finding invariants and the report format."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import pairwise
from typing import Any

import pytest

from aitells import analyze
from aitells.report import DISCLAIMER, render_text

SAMPLE = (
    "## Overview\n\n"
    "In today's fast-paced world, it's not just a tool, but a testament to progress. "
    "Studies show it works. We delve deeper.\n\n"
    "I hope this helps!"
)

FORBIDDEN_KEYS = {"verdict", "probability", "score", "label", "is_ai", "ai_generated", "confidence"}


def _walk_keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _walk_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _walk_keys(inner)


def test_report_shape() -> None:
    data = analyze(SAMPLE).to_dict()
    assert list(data) == [
        "schema_version",
        "stats",
        "language",
        "model",
        "judge",
        "measurements",
        "findings",
        "summary",
    ]
    assert data["model"] is None and data["judge"] is None
    assert data["schema_version"] == 1
    assert list(data["stats"]) == ["characters", "words", "sentences"]
    assert list(data["summary"]) == ["total", "by_signal", "by_group", "per_1000_words"]
    assert list(data["findings"][0]) == [
        "signal_id",
        "name",
        "group",
        "scope",
        "strength",
        "start",
        "end",
        "line",
        "column",
        "excerpt",
        "message",
    ]


def test_report_has_no_verdict() -> None:
    assert not FORBIDDEN_KEYS & set(_walk_keys(analyze(SAMPLE).to_dict()))


def test_findings_are_sorted() -> None:
    findings = analyze(SAMPLE).to_dict()["findings"]
    keys = [(f["start"], f["end"], f["signal_id"]) for f in findings]
    assert keys == sorted(keys)
    assert len(findings) >= 5


def test_excerpts_and_positions_are_exact() -> None:
    report = analyze(SAMPLE)
    for finding in report.to_dict()["findings"]:
        if finding["scope"] == "span":
            assert finding["excerpt"] == SAMPLE[finding["start"] : finding["end"]]
            assert finding["excerpt"]
        else:
            assert finding["excerpt"] == ""
        assert (finding["line"], finding["column"]) == report.document.line_col(finding["start"])


def test_same_signal_findings_do_not_overlap() -> None:
    by_signal: dict[str, list[tuple[int, int]]] = {}
    for finding in analyze(SAMPLE).to_dict()["findings"]:
        by_signal.setdefault(finding["signal_id"], []).append((finding["start"], finding["end"]))
    for spans in by_signal.values():
        assert all(a_end <= b_start for (_, a_end), (b_start, _) in pairwise(spans))


def test_summary_counts() -> None:
    data = analyze(SAMPLE).to_dict()
    summary = data["summary"]
    assert summary["total"] == len(data["findings"])
    assert sum(summary["by_signal"].values()) == summary["total"]
    assert sum(summary["by_group"].values()) == summary["total"]
    assert list(summary["by_signal"]) == sorted(summary["by_signal"])
    assert list(summary["by_group"]) == sorted(summary["by_group"])
    assert all(count > 0 for count in summary["by_signal"].values())
    expected = round(summary["total"] / data["stats"]["words"] * 1000, 2)
    assert summary["per_1000_words"] == expected


def test_empty_text() -> None:
    data = analyze("").to_dict()
    assert data["stats"] == {"characters": 0, "words": 0, "sentences": 0}
    assert data["findings"] == []
    assert data["summary"] == {
        "total": 0,
        "by_signal": {},
        "by_group": {},
        "per_1000_words": 0.0,
    }


def test_only_and_disable() -> None:
    only = analyze(SAMPLE, only=["LEX001"]).to_dict()["summary"]["by_signal"]
    assert list(only) == ["LEX001"]
    disabled = analyze(SAMPLE, disable=["LEX001"]).to_dict()["summary"]["by_signal"]
    assert "LEX001" not in disabled
    assert disabled


@pytest.mark.parametrize("kwargs", [{"only": ["XXX999"]}, {"disable": ["LEX999"]}])
def test_unknown_signal_id_raises(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="unknown signal ID"):
        analyze(SAMPLE, **kwargs)


def test_text_rendering_states_the_limits() -> None:
    rendered = render_text(analyze(SAMPLE), "sample.txt")
    assert rendered.startswith("sample.txt: ")
    assert DISCLAIMER in rendered
    assert "not proof" in DISCLAIMER


def test_text_rendering_of_a_clean_text() -> None:
    rendered = render_text(analyze("A plain sentence."), "x")
    assert "0 findings in 3 words" in rendered
    assert "By signal" not in rendered
