"""SPEC section 10: the paper report."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from aitells import analyze
from aitells.paper import analyze_paper, load_paper, paper_from_text
from aitells.paper.build import build_paper
from aitells.paper.plain import read_markdown
from aitells.paper.report import render_text
from aitells.registry import all_signals
from aitells.report import DISCLAIMER

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "sample-paper.md"
GOLDEN = Path(__file__).parent / "golden" / "sample-paper.report.json"

MARKDOWN = (
    "Opening words before any heading.\n\n"
    "# Introduction\n\n"
    "We delve into it. Studies show it works.\n\n"
    "Figure 1: A caption with a tapestry.\n\n"
    "A **bold** claim about a rich tapestry.\n\n"
    "# Method\n\n"
    "Plain description of what was done.\n\n"
    "# References\n\n"
    "[1] Author, A. Delve: a testament to tapestry.\n"
)


def _report(content: str = MARKDOWN) -> dict[str, Any]:
    paper = build_paper("paper.md", "markdown", None, read_markdown(content))
    return analyze_paper(paper).to_dict()


def test_shape() -> None:
    data = _report()
    assert list(data) == [
        "schema_version",
        "source",
        "stats",
        "language",
        "model",
        "judge",
        "reader",
        "measurements",
        "signals_run",
        "sections",
        "blocks",
        "findings",
        "summary",
    ]
    assert data["reader"] is None
    assert data["source"] == {"name": "paper.md", "format": "markdown", "pages": None}
    assert list(data["sections"][0]) == [
        "index",
        "title",
        "level",
        "words",
        "findings",
        "per_1000_words",
    ]
    assert list(data["blocks"][0]) == [
        "index",
        "kind",
        "text",
        "level",
        "page",
        "reason",
        "section",
        "start",
        "end",
    ]
    assert list(data["findings"][0])[-3:] == ["block", "section", "page"]


def test_stats_findings_and_summary_are_those_of_the_analysed_text() -> None:
    paper = build_paper("paper.md", "markdown", None, read_markdown(MARKDOWN))
    data = analyze_paper(paper).to_dict()
    plain = analyze(paper.text, disable=["FMT002"]).to_dict()
    assert data["stats"] == plain["stats"]
    assert data["measurements"] == plain["measurements"]
    assert data["summary"] == plain["summary"]
    assert [{k: f[k] for k in plain["findings"][0]} for f in data["findings"]] == plain["findings"]


def test_excluded_and_heading_text_is_not_analysed() -> None:
    data = _report()
    excerpts = [f["excerpt"] for f in data["findings"]]
    assert excerpts == ["delve", "Studies show", "rich tapestry", "tapestry"]
    assert "testament" not in " ".join(excerpts)


def test_findings_point_at_their_block_and_section() -> None:
    data = _report()
    for finding in data["findings"]:
        block = data["blocks"][finding["block"]]
        assert block["kind"] == "paragraph"
        assert block["start"] <= finding["start"] < block["end"]
        assert finding["section"] == block["section"]
        assert finding["page"] is None
        local = finding["start"] - block["start"]
        assert block["text"][local : local + len(finding["excerpt"])] == finding["excerpt"]
    assert {data["sections"][f["section"]]["title"] for f in data["findings"]} == {"Introduction"}


def test_section_counts() -> None:
    data = _report()
    sections = {s["title"]: s for s in data["sections"]}
    assert list(sections) == ["", "Introduction", "Method", "References"]
    assert sections[""]["words"] == 5
    assert sections["Introduction"]["findings"] == 4
    assert sections["Introduction"]["words"] == 15
    assert sections["Introduction"]["per_1000_words"] == round(4 / 15 * 1000, 2)
    assert sections["Method"] == {
        "index": 2,
        "title": "Method",
        "level": 1,
        "words": 6,
        "findings": 0,
        "per_1000_words": 0.0,
    }
    assert sections["References"]["words"] == 0
    assert sections["References"]["per_1000_words"] == 0.0
    assert sum(s["words"] for s in data["sections"]) == data["stats"]["words"]
    assert sum(s["findings"] for s in data["sections"]) == data["summary"]["total"]


def test_markdown_papers_skip_fmt002() -> None:
    data = _report()
    everything = [s.id for s in all_signals() if not s.models and not s.judges]
    assert data["signals_run"] == [i for i in everything if i != "FMT002"]
    assert "FMT002" not in data["summary"]["by_signal"]


def test_text_papers_run_every_signal() -> None:
    data = analyze_paper(paper_from_text("A **bold** claim.")).to_dict()
    # Every signal but those that need a language model (SPEC section 13) or a
    # judge (section 14).
    plain = [s.id for s in all_signals() if not s.models and not s.judges]
    assert data["signals_run"] == plain
    assert [s.id for s in all_signals() if s.models] == ["STA001", "STA005"]
    judged = ["CNT003", "CNT004", "CNT005", "STR003", "STR007"]
    assert [s.id for s in all_signals() if s.judges] == judged
    assert data["summary"]["by_signal"] == {"FMT002": 1}


def test_only_and_disable() -> None:
    paper = paper_from_text("We delve. Studies show it.")
    assert analyze_paper(paper, only=["LEX001"]).to_dict()["signals_run"] == ["LEX001"]
    assert "LEX001" not in analyze_paper(paper, disable=["LEX001"]).to_dict()["signals_run"]
    with pytest.raises(ValueError, match="unknown signal ID"):
        analyze_paper(paper, only=["NOPE"])


def test_document_findings_have_no_block() -> None:
    sentences = " ".join("word word word word word." for _ in range(12))
    data = analyze_paper(paper_from_text(sentences)).to_dict()
    (finding,) = data["findings"]
    assert finding["signal_id"] == "STR002"
    assert (finding["block"], finding["section"], finding["page"]) == (None, None, None)
    assert data["sections"][0]["findings"] == 0


def test_empty_paper() -> None:
    data = analyze_paper(paper_from_text("")).to_dict()
    assert data["blocks"] == [] and data["sections"] == [] and data["findings"] == []
    assert data["stats"]["words"] == 0


def test_text_rendering() -> None:
    paper = build_paper("paper.md", "markdown", None, read_markdown(MARKDOWN))
    rendered = render_text(analyze_paper(paper))
    assert rendered.startswith("paper.md (markdown): 4 findings in ")
    not_run = "CNT003, CNT004, CNT005, FMT002, STA001, STA005, STR003, STR007"
    assert f"Signals not run: {not_run}" in rendered
    assert "  Front matter: 0 in 5 words" in rendered
    assert "[Introduction]  LEX001 stock-vocabulary [weak]" in rendered
    assert DISCLAIMER in rendered


def test_sample_paper_matches_golden() -> None:
    actual = analyze_paper(load_paper(SAMPLE)).to_dict()
    if os.environ.get("AITELLS_UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(actual, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert actual == json.loads(GOLDEN.read_text(encoding="utf-8"))
