"""Corpus evaluation: how each signal behaves on texts of known origin (SPEC section 7)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aitells.judge import Judge
from aitells.languages import LANGUAGES
from aitells.measures import MEASURES, get_measure
from aitells.predict import Predictor
from aitells.registry import all_signals, get_signal
from aitells.report import analyze, runs_with

LABELS = ("ai", "human")
_THRESHOLD_KEYS = {"max_human_hit_rate": "human", "min_ai_hit_rate": "ai"}


class ManifestError(ValueError):
    """The manifest or thresholds file is malformed."""


@dataclass(frozen=True, slots=True)
class Entry:
    path: Path
    label: str
    language: str | None = None  # the language the text is read in, when the row says


@dataclass(slots=True)
class ClassStats:
    documents: int = 0
    words: int = 0
    hits: int = 0
    findings: int = 0

    @property
    def hit_rate(self) -> float | None:
        return self.hits / self.documents if self.documents else None

    @property
    def per_1000_words(self) -> float | None:
        return round(self.findings / self.words * 1000, 2) if self.words else None

    def to_dict(self) -> dict[str, Any]:
        rate = self.hit_rate
        return {
            "hit_rate": None if rate is None else round(rate, 4),
            "per_1000_words": self.per_1000_words,
        }


@dataclass(slots=True)
class MeasureStats:
    """A measurement's values over one label's documents."""

    documents: int = 0  # documents for which the measurement has a value
    total: float = 0.0

    def mean(self, digits: int) -> float | None:
        return round(self.total / self.documents, digits) if self.documents else None


@dataclass(slots=True)
class EvalResult:
    documents: dict[str, int] = field(default_factory=lambda: dict.fromkeys(LABELS, 0))
    signals: dict[str, dict[str, ClassStats]] = field(default_factory=dict)
    measurements: dict[str, dict[str, MeasureStats]] = field(default_factory=dict)
    model: str | None = None  # the language model that scored the words, if one did
    judge: str | None = None  # the judge that read the texts, if one did
    judge_unread: int = 0  # texts about a part of which the judge declined a question

    def to_dict(self) -> dict[str, Any]:
        return {
            "documents": dict(self.documents),
            "model": self.model,
            "judge": self.judge,
            "judge_unread": self.judge_unread,
            "signals": {
                signal_id: {label: stats.to_dict() for label, stats in by_label.items()}
                for signal_id, by_label in self.signals.items()
            },
            "measurements": {
                measure_id: {
                    label: {
                        "documents": stats.documents,
                        "mean": stats.mean(get_measure(measure_id).digits + 1),
                    }
                    for label, stats in by_label.items()
                }
                for measure_id, by_label in self.measurements.items()
            },
        }


def load_manifest(manifest: Path) -> list[Entry]:
    entries = []
    for number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as error:
            raise ManifestError(f"{manifest}:{number}: invalid JSON: {error.msg}") from error
        if not isinstance(raw, dict):
            raise ManifestError(f"{manifest}:{number}: expected a JSON object")
        path, label = raw.get("path"), raw.get("label")
        if not isinstance(path, str) or not path:
            raise ManifestError(f"{manifest}:{number}: 'path' must be a non-empty string")
        if label not in LABELS:
            raise ManifestError(f"{manifest}:{number}: 'label' must be one of {LABELS}")
        language = raw.get("language")
        if language is not None and language not in LANGUAGES:
            raise ManifestError(f"{manifest}:{number}: 'language' must be one of {LANGUAGES}")
        entries.append(Entry(manifest.parent / path, label, language))
    return entries


def load_thresholds(path: Path) -> dict[str, dict[str, float]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ManifestError(f"{path}: invalid JSON: {error.msg}") from error
    if not isinstance(raw, dict):
        raise ManifestError(f"{path}: expected a JSON object")
    thresholds: dict[str, dict[str, float]] = {}
    for signal_id, limits in raw.items():
        try:
            get_signal(signal_id)
        except ValueError as error:
            raise ManifestError(f"{path}: {error}") from error
        if not isinstance(limits, dict):
            raise ManifestError(f"{path}: {signal_id}: expected a JSON object")
        for key, value in limits.items():
            if key not in _THRESHOLD_KEYS:
                raise ManifestError(f"{path}: {signal_id}: unknown threshold {key!r}")
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ManifestError(f"{path}: {signal_id}: {key} must be a number")
        thresholds[signal_id] = {key: float(value) for key, value in limits.items()}
    return thresholds


def evaluate(
    entries: list[Entry],
    predictor: Predictor | None = None,
    cache: Path | None = None,
    judge: Judge | None = None,
    judge_cache: Path | None = None,
    language: str | None = None,
) -> EvalResult:
    """Run the signals on every text.

    Those that need a language model or a judge run only when the right one is
    given. A text is read in the language its manifest row names, else in
    ``language``, else in the one detected from it. A signal's numbers cover
    the texts it was run on; one that was run on none is left out.
    """
    result = EvalResult(
        model=predictor.name if predictor is not None else None,
        judge=judge.name if judge is not None else None,
    )
    for signal in all_signals():
        if any(runs_with(signal, result.model, result.judge, code) for code in LANGUAGES):
            result.signals[signal.id] = {label: ClassStats() for label in LABELS}
    for measure in MEASURES:
        result.measurements[measure.id] = {label: MeasureStats() for label in LABELS}
    for entry in entries:
        try:
            text = entry.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise ManifestError(f"cannot read {entry.path}: {error}") from error
        report = analyze(
            text,
            predictor=predictor,
            cache=cache,
            judge=judge,
            judge_cache=judge_cache,
            language=entry.language or language,
        )
        reading = report.document.reading
        result.judge_unread += 1 if reading is not None and reading.unread else 0
        words = len(report.document.words)
        counts: dict[str, int] = {}
        for finding in report.findings:
            counts[finding.signal_id] = counts.get(finding.signal_id, 0) + 1
        result.documents[entry.label] += 1
        for signal_id, by_label in result.signals.items():
            if signal_id not in report.signals_run:
                continue  # not set for this text's language
            stats = by_label[entry.label]
            found = counts.get(signal_id, 0)
            stats.documents += 1
            stats.words += words
            stats.findings += found
            stats.hits += 1 if found else 0
        for measure in MEASURES:
            value = measure.compute(report.document)
            if value is not None:
                measured = result.measurements[measure.id][entry.label]
                measured.documents += 1
                measured.total += value
    result.signals = {
        signal_id: by_label
        for signal_id, by_label in result.signals.items()
        if any(stats.documents for stats in by_label.values()) or not entries
    }
    return result


def check_thresholds(
    result: EvalResult, thresholds: Mapping[str, Mapping[str, float]]
) -> list[str]:
    """Messages for every violated threshold; empty when all hold."""
    violations = []
    for signal_id, limits in sorted(thresholds.items()):
        if signal_id not in result.signals:
            continue  # not run: it needs a language model or a judge that was not given
        for key, limit in sorted(limits.items()):
            label = _THRESHOLD_KEYS[key]
            rate = result.signals[signal_id][label].hit_rate
            if rate is None:
                continue
            too_high = key.startswith("max_") and rate > limit
            too_low = key.startswith("min_") and rate < limit
            if too_high or too_low:
                violations.append(
                    f"{signal_id}: {label} hit rate {rate:.4f} violates {key} = {limit}"
                )
    return violations


def render_text(result: EvalResult) -> str:
    lines = [
        f"Documents: {result.documents['ai']} ai, {result.documents['human']} human",
        *([f"Language model: {result.model}"] if result.model else []),
        *(
            [
                f"Judge: {result.judge}. The texts were sent to this model."
                + (
                    f" It left a question unanswered about {result.judge_unread} of them."
                    if result.judge_unread
                    else ""
                )
            ]
            if result.judge
            else []
        ),
        "",
        f"{'signal':<8} {'ai hit':>8} {'human hit':>10} {'ai /1000w':>10} {'human /1000w':>13}",
    ]
    for signal_id, by_label in result.signals.items():
        ai, human = by_label["ai"], by_label["human"]
        lines.append(
            f"{signal_id:<8} {_fmt(ai.hit_rate, 2):>8} {_fmt(human.hit_rate, 2):>10} "
            f"{_fmt(ai.per_1000_words, 2):>10} {_fmt(human.per_1000_words, 2):>13}"
        )
    lines += [
        "",
        f"{'measurement (mean)':<26} {'ai':>8} {'ai docs':>8} {'human':>8} {'human docs':>11}",
    ]
    for measure_id, measured in result.measurements.items():
        digits = get_measure(measure_id).digits + 1
        ai_stats, human_stats = measured["ai"], measured["human"]
        lines.append(
            f"{measure_id:<26} {_fmt(ai_stats.mean(digits), digits):>8} {ai_stats.documents:>8} "
            f"{_fmt(human_stats.mean(digits), digits):>8} {human_stats.documents:>11}"
        )
    return "\n".join(lines) + "\n"


def _fmt(value: float | None, digits: int) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"
