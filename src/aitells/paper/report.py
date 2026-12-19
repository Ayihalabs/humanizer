"""Analyse a paper and build its report (SPEC section 10)."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aitells.judge import Judge
from aitells.languages import describe
from aitells.model import Scope
from aitells.paper.model import Block, BlockKind, Paper
from aitells.predict import Predictor
from aitells.registry import all_signals
from aitells.report import DISCLAIMER, Report, analyze, measurement_lines, shorten

# Signals that are not run for Markdown papers (SPEC section 9.5).
MARKDOWN_SKIPPED = ("FMT002",)


@dataclass(frozen=True, slots=True)
class PaperReport:
    paper: Paper
    report: Report

    @property
    def signals_not_run(self) -> tuple[str, ...]:
        run = set(self.report.signals_run)
        return tuple(signal.id for signal in all_signals() if signal.id not in run)

    def to_dict(self) -> dict[str, Any]:
        paper = self.paper
        base = self.report.to_dict()
        paragraphs = [block for block in paper.blocks if block.kind is BlockKind.PARAGRAPH]
        starts = [_span(block)[0] for block in paragraphs]

        findings = []
        per_section: Counter[int] = Counter()
        for item in base["findings"]:
            block: Block | None = None
            if item["scope"] == Scope.SPAN.value and paragraphs:
                block = paragraphs[max(bisect_right(starts, item["start"]) - 1, 0)]
                per_section[block.section] += 1
            findings.append(
                {
                    **item,
                    "block": block.index if block else None,
                    "section": block.section if block else None,
                    "page": block.page if block else None,
                }
            )

        sections = []
        for section in paper.sections:
            words = sum(
                self.report.document.count_words(*_span(block))
                for block in paper.blocks[section.first_block : section.end_block]
                if block.kind is BlockKind.PARAGRAPH
            )
            found = per_section[section.index]
            sections.append(
                {
                    "index": section.index,
                    "title": section.title,
                    "level": section.level,
                    "words": words,
                    "findings": found,
                    "per_1000_words": round(found / words * 1000, 2) if words else 0.0,
                }
            )

        return {
            "schema_version": base["schema_version"],
            "source": {"name": paper.name, "format": paper.format, "pages": paper.pages},
            "stats": base["stats"],
            "language": base["language"],
            "model": base["model"],
            "judge": base["judge"],
            "reader": paper.reader.to_dict() if paper.reader else None,
            "measurements": base["measurements"],
            "signals_run": list(self.report.signals_run),
            "sections": sections,
            "blocks": [
                {
                    "index": block.index,
                    "kind": block.kind.value,
                    "text": block.text,
                    "level": block.level,
                    "page": block.page,
                    "reason": block.reason,
                    "section": block.section,
                    "start": block.start,
                    "end": block.end,
                }
                for block in paper.blocks
            ],
            "findings": findings,
            "summary": base["summary"],
        }


def analyze_paper(
    paper: Paper,
    *,
    only: Collection[str] | None = None,
    disable: Collection[str] = (),
    predictor: Predictor | None = None,
    cache: Path | None = None,
    judge: Judge | None = None,
    judge_cache: Path | None = None,
    language: str | None = None,
) -> PaperReport:
    """Run the signals on the paper's analysed text.

    ``predictor``, ``cache``, ``judge`` and ``judge_cache`` are as for
    ``analyze``. Raises ``ValueError`` as ``analyze`` does.
    """
    disabled = set(disable)
    if paper.format == "markdown":
        disabled.update(MARKDOWN_SKIPPED)
    report = analyze(
        paper.text,
        only=only,
        disable=disabled,
        predictor=predictor,
        cache=cache,
        judge=judge,
        judge_cache=judge_cache,
        language=language,
    )
    return PaperReport(paper, report)


def render_text(paper_report: PaperReport) -> str:
    data = paper_report.to_dict()
    source, summary = data["source"], data["summary"]
    pages = f", {source['pages']} pages" if source["pages"] else ""
    noun = "finding" if summary["total"] == 1 else "findings"
    lines = [
        f"{source['name']} ({source['format']}{pages}): {summary['total']} {noun} in "
        f"{data['stats']['words']} words analysed ({summary['per_1000_words']:.2f} per 1000 words)",
        describe(data["language"]),
    ]
    if paper_report.signals_not_run:
        lines.append(f"Signals not run: {', '.join(paper_report.signals_not_run)}")
    if data["reader"]:
        lines.append(reader_line(data["reader"]))
    lines += ["", "Sections:"]
    for section in data["sections"]:
        lines.append(
            f"  {section_label(section['title'])}: {section['findings']} in "
            f"{section['words']} words ({section['per_1000_words']:.2f} per 1000 words)"
        )
    lines.append("")
    for item in data["findings"]:
        if item["scope"] == Scope.SPAN.value:
            where = section_label(data["sections"][item["section"]]["title"])
            if item["page"]:
                where += f", p. {item['page']}"
        else:
            where = "Whole document"
        lines.append(f"[{where}]  {item['signal_id']} {item['name']} [{item['strength']}]")
        if item["excerpt"]:
            lines.append(f'    "{shorten(item["excerpt"])}"')
        lines.append(f"    {item['message']}")
        lines.append("")
    lines += [
        *measurement_lines(data["measurements"], data["model"], data["judge"]),
        "",
        DISCLAIMER,
    ]
    return "\n".join(lines) + "\n"


def reader_line(reader: dict[str, Any]) -> str:
    """One line that names the model that helped to read the PDF, and says what it was given."""
    if reader["sent"]:
        line = (
            f"Reader: {reader['name']}. The first and last words of every block of the PDF "
            "were sent to this model, which said what each block is."
        )
    else:
        line = f"Reader: {reader['name']}, on this computer, said what each block of the PDF is."
    line += f" Its labels changed {reader['changed']} of {reader['blocks']} blocks."
    if reader["unanswered"]:
        line += (
            f" It gave no usable answer for {reader['unanswered']} of {reader['batches']} "
            "batches of blocks; there the rules decided alone."
        )
    return line


def section_label(title: str) -> str:
    return title or "Front matter"


def _span(block: Block) -> tuple[int, int]:
    if block.start is None or block.end is None:
        raise AssertionError(f"block {block.index} has no span in the analysed text")
    return block.start, block.end
