"""Run signals over a text and build the report (SPEC section 4)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aitells.judge import LANGUAGES as JUDGE_LANGUAGES
from aitells.judge import Judge
from aitells.judge import read as read_with
from aitells.languages import DEFAULT, NAMES, Language, choose, describe
from aitells.measures import MEASURES, get_measure
from aitells.model import Finding, Scope, Signal
from aitells.predict import Predictor, score
from aitells.registry import all_signals, get_signal
from aitells.text import Document

SCHEMA_VERSION = 1
DISCLAIMER = (
    "Findings are features that AI-writing detectors key on. "
    "They are not proof of who or what wrote the text."
)
_EXCERPT_WIDTH = 80
_ENGLISH_AS_ASKED = Language(DEFAULT, False, None)


@dataclass(frozen=True, slots=True)
class Report:
    document: Document
    findings: tuple[Finding, ...]
    signals_run: tuple[str, ...] = ()  # IDs of the signals that were run, ascending
    model: str | None = None  # the language model that scored the words, if one did
    judge: str | None = None  # the judge that read the text, if one did
    language: Language = _ENGLISH_AS_ASKED  # the language it was read in

    def to_dict(self) -> dict[str, Any]:
        doc = self.document
        words = len(doc.words)
        total = len(self.findings)
        by_signal = Counter(f.signal_id for f in self.findings)
        by_group = Counter(get_signal(f.signal_id).group.value for f in self.findings)
        return {
            "schema_version": SCHEMA_VERSION,
            "stats": {
                "characters": len(doc.text),
                "words": words,
                "sentences": len(doc.sentences),
            },
            "language": self.language.to_dict(),
            "model": self.model,
            "judge": self._judge(),
            "measurements": self._measurements(),
            "findings": [self._finding_dict(f) for f in self.findings],
            "summary": {
                "total": total,
                "by_signal": dict(sorted(by_signal.items())),
                "by_group": dict(sorted(by_group.items())),
                "per_1000_words": round(total / words * 1000, 2) if words else 0.0,
            },
        }

    def _judge(self) -> dict[str, Any] | None:
        reading = self.document.reading
        if self.judge is None or reading is None:
            return None
        return {"name": self.judge, "blocks": reading.blocks, "not_read": reading.unread}

    def _measurements(self) -> list[dict[str, Any]]:
        """Every measurement, with its signal's threshold where that signal was run."""
        users = {}
        for signal_id in self.signals_run:
            signal = get_signal(signal_id)
            if signal.measure_id:
                users[signal.measure_id] = signal
        flagged = {finding.signal_id for finding in self.findings}
        rows = []
        for measure in MEASURES:
            value = measure.compute(self.document)
            user = users.get(measure.id)
            rows.append(
                {
                    "id": measure.id,
                    "name": measure.name,
                    "value": None if value is None else round(value, measure.digits),
                    "signal_id": user.id if user else None,
                    "threshold": user.threshold_for(self.language.code) if user else None,
                    "flag_when": user.flag_when if user else None,
                    "flagged": bool(user and user.id in flagged),
                }
            )
        return rows

    def _finding_dict(self, finding: Finding) -> dict[str, Any]:
        signal = get_signal(finding.signal_id)
        line, column = self.document.line_col(finding.start)
        is_span = signal.scope is Scope.SPAN
        return {
            "signal_id": signal.id,
            "name": signal.name,
            "group": signal.group.value,
            "scope": signal.scope.value,
            "strength": signal.strength.value,
            "start": finding.start,
            "end": finding.end,
            "line": line,
            "column": column,
            "excerpt": self.document.text[finding.start : finding.end] if is_span else "",
            "message": finding.message,
        }


def analyze(
    text: str,
    *,
    only: Collection[str] | None = None,
    disable: Collection[str] = (),
    predictor: Predictor | None = None,
    cache: Path | None = None,
    judge: Judge | None = None,
    judge_cache: Path | None = None,
    language: str | None = None,
) -> Report:
    """Run the selected signals over ``text``.

    The text is read in ``language`` (``"en"`` or ``"fr"``), or in the language
    detected from it when none is given. Only the signals set for that language
    are run.

    With a ``predictor``, a language model scores every word first, and the
    signals that need those scores are run too; ``cache`` is a folder that keeps
    the model's answers between runs. With a ``judge``, the text is sent to that
    model, which points out passages, and the signals that report them are run
    too; ``judge_cache`` keeps its answers.

    Raises ``ValueError`` for an unknown language, for an unknown signal ID in
    ``only`` or ``disable``, for a signal in ``only`` that is not set for the
    text's language or that needs a model or a judge when the right one is not
    given, for a judge with a text in a language its questions were not tried
    on, and when the model or the judge cannot be asked.
    """
    chosen = choose(text, language)
    model = predictor.name if predictor is not None else None
    judged_by = judge.name if judge is not None else None
    if judge is not None and chosen.code not in JUDGE_LANGUAGES:
        raise ValueError(
            f"the judge's questions were tried on English text only; this text is read as "
            f"{chosen.name}, so it is not sent"
        )
    signals = _select(only, disable, model, judged_by, chosen.code)
    document = Document(text, chosen.code)
    if predictor is not None:
        document.word_scores = score(document, predictor, cache)
    if judge is not None:
        document.reading = read_with(document, judge, judge_cache)
    findings: list[Finding] = []
    for signal in signals:
        for finding in signal.detect(document):
            _check(signal, finding, len(text))
            findings.append(finding)
    findings.sort(key=lambda f: (f.start, f.end, f.signal_id))
    return Report(
        document,
        tuple(findings),
        tuple(signal.id for signal in signals),
        model,
        judged_by,
        chosen,
    )


def render_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"


def render_text(report: Report, source: str) -> str:
    data = report.to_dict()
    total = data["summary"]["total"]
    words = data["stats"]["words"]
    noun = "finding" if total == 1 else "findings"
    lines = [
        f"{source}: {total} {noun} in {words} words "
        f"({data['summary']['per_1000_words']:.2f} per 1000 words)",
        describe(data["language"]),
        "",
    ]
    for item in data["findings"]:
        where = (
            f"{item['line']}:{item['column']}" if item["scope"] == Scope.SPAN.value else "document"
        )
        lines.append(f"{where}  {item['signal_id']} {item['name']} [{item['strength']}]")
        if item["excerpt"]:
            lines.append(f'    "{shorten(item["excerpt"])}"')
        lines.append(f"    {item['message']}")
        lines.append("")
    if total:
        lines.append("By signal:")
        for signal_id, count in data["summary"]["by_signal"].items():
            lines.append(f"  {signal_id} {get_signal(signal_id).name}  {count}")
        lines.append("")
    lines += [
        *measurement_lines(data["measurements"], data["model"], data["judge"]),
        "",
        DISCLAIMER,
    ]
    return "\n".join(lines) + "\n"


def judge_line(judge: dict[str, Any]) -> str:
    """One line that names the judge and says the text was sent to it."""
    line = f"Judge: {judge['name']}. The text was sent to this model."
    if judge["not_read"]:
        line += (
            f" It left a question unanswered about {judge['not_read']} of {judge['blocks']} parts."
        )
    return line


def measurement_lines(
    measurements: list[dict[str, Any]],
    model: str | None = None,
    judge: dict[str, Any] | None = None,
) -> list[str]:
    """The measurements as lines of a text listing, with the model and the judge if used."""
    lines = ["Measurements:"]
    if model:
        lines.append(f"  Language model: {model}")
    if judge:
        lines.append(f"  {judge_line(judge)}")
    for item in measurements:
        measure = get_measure(item["id"])
        if item["value"] is None:
            lines.append(f"  {item['name']}: not measured (needs {measure.needs})")
            continue
        line = f"  {item['name']}: {format_value(item)}"
        if item["signal_id"]:
            line += f" ({item['signal_id']} flags {describe_threshold(item)})"
        if item["flagged"]:
            line += " FLAGGED"
        lines.append(line)
    return lines


def format_value(item: dict[str, Any]) -> str:
    """A measurement's value with its fixed decimals and its unit."""
    measure = get_measure(item["id"])
    value = f"{item['value']:.{measure.digits}f}"
    return f"{value} {measure.unit}" if measure.unit else value


def describe_threshold(item: dict[str, Any]) -> str:
    """For example 'below 0.35' or 'at or above 4.0'."""
    digits = get_measure(item["id"]).digits
    direction = "below" if item["flag_when"] == "below" else "at or above"
    return f"{direction} {item['threshold']:.{digits}f}"


def runs_with(
    signal: Signal, model: str | None, judge: str | None = None, language: str = DEFAULT
) -> bool:
    """Whether a signal can run.

    It needs a text read in a language it is set for; one that reads model
    scores needs a model it was set for; one that reports a judge's passages
    needs a judge it was tried with.
    """
    return (
        language in signal.languages
        and (not signal.models or model in signal.models)
        and (not signal.judges or judge in signal.judges)
    )


def _select(
    only: Collection[str] | None,
    disable: Collection[str],
    model: str | None = None,
    judge: str | None = None,
    language: str = DEFAULT,
) -> list[Signal]:
    for signal_id in (*(only or ()), *disable):
        get_signal(signal_id)  # raises ValueError if unknown
    for signal_id in only or ():
        signal = get_signal(signal_id)
        if signal_id in disable or runs_with(signal, model, judge, language):
            continue
        if language not in signal.languages:
            raise ValueError(f"{signal_id} is not set for {NAMES[language]} text")
        if signal.models:
            needed, given = f"the language model {' or '.join(signal.models)}", model
        else:
            needed, given = f"the judge {' or '.join(signal.judges)}", judge
        raise ValueError(f"{signal_id} needs {needed}, and {given or 'none'} was given")
    return [
        signal
        for signal in all_signals()
        if (only is None or signal.id in only)
        and signal.id not in disable
        and runs_with(signal, model, judge, language)
    ]


def _check(signal: Signal, finding: Finding, length: int) -> None:
    """Enforce the invariants of SPEC section 3 on a detector's output."""
    if finding.signal_id != signal.id:
        raise AssertionError(f"{signal.id} produced a finding labelled {finding.signal_id}")
    if signal.scope is Scope.SPAN:
        valid = 0 <= finding.start < finding.end <= length
    else:
        valid = finding.start == 0 and finding.end == length
    if not valid:
        raise AssertionError(f"{signal.id} produced an invalid span {finding.start}:{finding.end}")


def shorten(excerpt: str, width: int = _EXCERPT_WIDTH) -> str:
    """Collapse whitespace and cut to ``width`` characters, marking the cut."""
    flat = " ".join(excerpt.split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"
