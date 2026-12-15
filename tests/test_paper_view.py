"""SPEC section 11: the HTML report view."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from aitells.paper import PaperReport, analyze_paper, load_paper, paper_from_text, render_html
from aitells.paper.build import build_paper
from aitells.paper.plain import read_markdown
from aitells.registry import get_signal
from aitells.report import DISCLAIMER

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "sample-paper.md"

VOID = {"meta", "input", "br", "hr", "img", "link"}


class Page(HTMLParser):
    """Just enough of a DOM to check the view against the spec."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.ids: list[str] = []
        self.hrefs: list[str] = []
        self.attribute_names: set[str] = set()
        self.marks: list[tuple[list[int], str]] = []  # (finding numbers, text)
        self.text_by_id: dict[str, str] = {}
        self.style = ""
        self.script = ""
        self.text = ""
        self._stack: list[tuple[str, str | None]] = []  # (tag, id)
        self._mark: tuple[list[int], list[str]] | None = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        self.tags.append(tag)
        self.attribute_names.update(values)
        element_id = values.get("id")
        if element_id is not None:
            self.ids.append(element_id)
            self.text_by_id[element_id] = ""
        if values.get("href") is not None:
            self.hrefs.append(values["href"] or "")
        if tag == "mark":
            numbers = [int(n) for n in (values.get("data-findings") or "").split()]
            self._mark = (numbers, [])
        if tag not in VOID:
            self._stack.append((tag, element_id))

    def handle_endtag(self, tag: str) -> None:
        if tag == "mark" and self._mark is not None:
            self.marks.append((self._mark[0], "".join(self._mark[1])))
            self._mark = None
        while self._stack:
            if self._stack.pop()[0] == tag:
                break

    def handle_data(self, data: str) -> None:
        open_tags = [tag for tag, _ in self._stack]
        if "style" in open_tags:
            self.style += data
            return
        if "script" in open_tags:
            self.script += data
            return
        self.text += data
        if self._mark is not None:
            self._mark[1].append(data)
        for _, element_id in self._stack:
            if element_id is not None:
                self.text_by_id[element_id] += data

    def marked_text(self, number: int) -> str:
        return "".join(text for numbers, text in self.marks if number in numbers)


def _view(report: PaperReport) -> tuple[Page, dict[str, Any], str]:
    html = render_html(report)
    return Page(html), report.to_dict(), html


def _markdown_report(content: str, name: str = "paper.md") -> PaperReport:
    return analyze_paper(build_paper(name, "markdown", None, read_markdown(content)))


@pytest.fixture(scope="module")
def sample() -> tuple[Page, dict[str, Any], str]:
    return _view(analyze_paper(load_paper(SAMPLE)))


def test_self_contained(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, _, html = sample
    assert html.startswith("<!DOCTYPE html>")
    assert "src" not in page.attribute_names
    assert page.hrefs and all(href.startswith("#") for href in page.hrefs)
    assert "url(" not in page.style and "@import" not in page.style
    assert not {"link", "img", "iframe", "object", "embed"} & set(page.tags)
    assert page.tags.count("script") == 1 and page.tags.count("style") == 1


def test_links_resolve_and_ids_are_unique(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, _, _ = sample
    assert len(page.ids) == len(set(page.ids))
    assert {href[1:] for href in page.hrefs} <= set(page.ids)


def test_every_block_is_shown_in_order(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, data, _ = sample
    expected = [
        f"s-{b['section']}" if b["kind"] == "heading" else f"b-{b['index']}" for b in data["blocks"]
    ]
    assert [i for i in page.ids if i.startswith(("b-", "s-"))] == expected
    for block in data["blocks"]:
        if block["kind"] == "heading":
            assert page.text_by_id[f"s-{block['section']}"] == block["text"]
    excluded = [b for b in data["blocks"] if b["kind"] == "excluded"]
    assert {b["reason"] for b in excluded} == {"code", "caption", "table", "references"}
    for reason in ("code", "caption", "table"):
        assert f"Not analysed: {reason}" in page.text
    assert "Not analysed: references (2 blocks)" in page.text
    for block in excluded:
        assert page.text_by_id[f"b-{block['index']}"] == block["text"]


def test_span_findings_are_marked_exactly(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, data, _ = sample
    spans = 0
    for number, finding in enumerate(data["findings"], start=1):
        if finding["scope"] == "span":
            spans += 1
            assert page.marked_text(number) == finding["excerpt"].replace("\n\n", "")
            assert f"m-{number}" in page.ids
            assert f"#p-{number}" in page.hrefs and f"#m-{number}" in page.hrefs
        else:
            assert page.marked_text(number) == ""
            assert f"m-{number}" not in page.ids
    assert spans >= 20


def test_paragraph_text_is_unchanged_by_marking(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, data, _ = sample
    numbers = {str(n) for n in range(1, len(data["findings"]) + 1)}
    for block in data["blocks"]:
        if block["kind"] == "paragraph":
            shown = page.text_by_id[f"b-{block['index']}"]
            # The only additions are the finding numbers after the marks.
            assert _without_refs(shown, block["text"], numbers) == block["text"]


def _without_refs(shown: str, original: str, numbers: set[str]) -> str:
    """Remove inserted finding numbers by walking both strings together."""
    out = []
    i = 0
    for char in original:
        while shown[i] != char:
            i += 1
        out.append(shown[i])
        i += 1
    assert set(_digit_runs(shown[i:])) <= numbers
    return "".join(out)


def _digit_runs(text: str) -> list[str]:
    return "".join(c if c.isdigit() else " " for c in text).split()


def test_every_finding_is_listed(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, data, _ = sample
    assert data["findings"][0]["scope"] == "document"
    for number, finding in enumerate(data["findings"], start=1):
        entry = page.text_by_id[f"p-{number}"]
        assert entry.startswith(f"{number}{finding['signal_id']} {finding['name']}")
        assert f"{finding['group']} · {finding['strength']}" in entry
        assert finding["message"] in entry
        assert " ".join(finding["excerpt"].split()) in entry


def test_signals_are_explained(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, data, _ = sample
    for signal_id in data["summary"]["by_signal"]:
        signal = get_signal(signal_id)
        assert signal.description in page.text
        assert signal.caveat in page.text
    assert "FMT002 markdown-residue (the input is Markdown)" in page.text
    assert "Not run: CNT003 unsupported-claim (needs the judge claude:claude-opus-5-5)" in (
        page.text
    )
    for section in data["sections"]:
        assert f"s-{section['index']}" in page.ids


def test_honest(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, _, _ = sample
    assert DISCLAIMER in page.text
    lowered = page.text.lower()
    for phrase in ("ai-generated probability", "likely ai", "verdict", "% ai", "written by ai"):
        assert phrase not in lowered


def test_script_holds_no_paper_text(sample: tuple[Page, dict[str, Any], str]) -> None:
    page, data, _ = sample
    for block in data["blocks"]:
        assert block["text"].split("\n")[0] not in page.script


def test_hostile_text_is_escaped() -> None:
    attack = "<script>alert(1)</script><img src=x onerror=alert(2)>\"'&"
    content = (
        f"# Heading {attack}\n\n"
        f"We delve {attack} into it.\n\n"
        f"Figure 1: {attack}\n\n"
        f"```\n{attack}\n```\n"
    )
    report = _markdown_report(content, name=f"{attack}.md")
    page, data, html = _view(report)
    assert page.tags.count("script") == 1
    assert "img" not in page.tags
    assert "onerror" not in page.attribute_names and "src" not in page.attribute_names
    assert "<img" not in html and "<script>alert" not in html
    assert "alert(" not in page.script
    numbers = {str(n) for n in range(1, len(data["findings"]) + 1)}
    for block in data["blocks"]:
        if block["kind"] == "heading":
            assert page.text_by_id[f"s-{block['section']}"] == block["text"]
        elif block["kind"] == "paragraph":
            shown = page.text_by_id[f"b-{block['index']}"]
            assert _without_refs(shown, block["text"], numbers) == block["text"]
        else:
            assert page.text_by_id[f"b-{block['index']}"] == block["text"]
    assert f"{attack}.md" in page.text
    (number,) = [n for n, f in enumerate(data["findings"], 1) if f["excerpt"] == "delve"]
    assert page.marked_text(number) == "delve"


def test_overlapping_findings_share_a_mark() -> None:
    report = analyze_paper(paper_from_text("It is a rich tapestry of evidence."))
    page, data, _ = _view(report)
    by_excerpt = {f["excerpt"]: n for n, f in enumerate(data["findings"], 1)}
    phrase, word = by_excerpt["rich tapestry"], by_excerpt["tapestry"]
    assert ([phrase], "rich ") in page.marks
    assert (sorted([phrase, word]), "tapestry") in page.marks
    assert page.marked_text(phrase) == "rich tapestry"
    assert page.marked_text(word) == "tapestry"


def test_a_finding_that_spans_two_paragraphs() -> None:
    report = analyze_paper(paper_from_text("It's not a bug.\n\nIt's a feature."))
    page, data, _ = _view(report)
    (finding,) = data["findings"]
    assert finding["excerpt"] == "It's not a bug.\n\nIt's a feature."
    assert [text for _, text in page.marks] == ["It's not a bug.", "It's a feature."]
    assert page.marked_text(1) == "It's not a bug.It's a feature."
    assert page.ids.count("m-1") == 1 and page.hrefs.count("#p-1") == 1


def test_long_excerpts_are_cut_in_the_list() -> None:
    second = "It is " + " ".join(["really"] * 60) + " good."
    report = analyze_paper(paper_from_text(f"It is not bad. {second}"))
    page, data, _ = _view(report)
    (finding,) = data["findings"]
    assert len(finding["excerpt"]) > 160
    entry = page.text_by_id["p-1"]
    assert finding["excerpt"] not in entry
    assert finding["excerpt"][:159] + "…" in entry
    assert page.marked_text(1) == finding["excerpt"]


def test_pages_are_marked() -> None:
    from aitells.paper.model import BlockKind, RawBlock

    raw = [
        RawBlock(BlockKind.PARAGRAPH, "First page text.", page=1),
        RawBlock(BlockKind.PARAGRAPH, "More first page text.", page=1),
        RawBlock(BlockKind.PARAGRAPH, "Second page text with a tapestry.", page=2),
    ]
    page, data, _ = _view(analyze_paper(build_paper("p.pdf", "pdf", 2, raw)))
    assert page.text.count("Page 1") == 1 and page.text.count("Page 2") == 1
    assert "PDF · 2 pages" in page.text
    assert "· p. 2" in page.text_by_id["p-1"]
    assert data["findings"][0]["page"] == 2


def test_a_paper_with_no_findings() -> None:
    page, data, _ = _view(analyze_paper(paper_from_text("A plain note about the garden.")))
    assert data["findings"] == []
    assert "None of the signals that were run found anything." in page.text
    assert page.marks == []
    assert "input" not in page.tags


def test_an_empty_paper() -> None:
    page, _, _ = _view(analyze_paper(paper_from_text("")))
    assert "No text was found in this file." in page.text
    assert DISCLAIMER in page.text


def test_measurements_are_shown(sample: tuple[Page, dict[str, Any], str]) -> None:
    from aitells.measures import get_measure

    page, data, _ = sample
    assert data["measurements"][0]["id"] == "mean_sentence_length"
    for row in data["measurements"]:
        # Only the measurements that need a language model or a judge have no value.
        needs_help = row["id"] in ("expected_word_share", "unsupported_per_1000_words")
        assert (row["value"] is None) == needs_help
        assert row["name"] in page.text
        assert get_measure(row["id"]).reading in page.text
    assert "12.3 words" in page.text
    assert "STR002 flags below 0.30 · not flagged" in page.text
    assert "STR005 flags below 0.30 · not flagged" in page.text
    assert "FMT003 flags at or above 4.0 · Flagged, finding 1" in page.text
    assert page.text.count("No threshold yet.") == 3
    assert "Not measured: needs at least 200 words and a language model." in page.text
    assert "Not measured: needs at least 200 words and a judge that answered the" in page.text
    assert "Language model:" not in page.text and "Judge:" not in page.text
    assert data["findings"][0]["signal_id"] == "FMT003"


def test_a_measurement_that_could_not_be_taken() -> None:
    page, data, _ = _view(analyze_paper(paper_from_text("A plain note about the garden.")))
    assert data["measurements"][1]["value"] is None
    assert "Not measured: needs at least 10 sentences." in page.text
    assert "Not measured: needs at least 200 words." in page.text
    assert "6.0 words" in page.text


def test_threshold_is_not_shown_for_a_signal_that_was_not_run() -> None:
    text = " ".join(
        "word word word word word word word word word word word word." for _ in range(12)
    )
    page, _, _ = _view(analyze_paper(paper_from_text(text), disable=["STR002"]))
    assert "STR002 flags" not in page.text
    flagged, _, _ = _view(analyze_paper(paper_from_text(text)))
    assert "STR002 flags below 0.30 · Flagged, finding 1" in flagged.text
