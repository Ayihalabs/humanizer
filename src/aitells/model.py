"""Core data types: signals and findings (SPEC sections 3 and 5.1)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aitells.text import Document


class Group(StrEnum):
    LEXICAL = "lexical"
    STRUCTURAL = "structural"
    STATISTICAL = "statistical"
    FORMATTING = "formatting"
    CONTENT = "content"


GROUP_PREFIXES: dict[Group, str] = {
    Group.LEXICAL: "LEX",
    Group.STRUCTURAL: "STR",
    Group.STATISTICAL: "STA",
    Group.FORMATTING: "FMT",
    Group.CONTENT: "CNT",
}


class Scope(StrEnum):
    SPAN = "span"
    DOCUMENT = "document"


class Strength(StrEnum):
    WEAK = "weak"
    MODERATE = "moderate"
    STRONG = "strong"


@dataclass(frozen=True, slots=True)
class Finding:
    signal_id: str
    start: int
    end: int
    message: str


Detector = Callable[["Document"], list[Finding]]


@dataclass(frozen=True, slots=True)
class Signal:
    """A named kind of evidence and the function that finds it.

    ``flagged_examples`` and ``clean_examples`` are single-line texts used in the
    generated reference and checked by the tests. They are only meaningful for
    span signals; document signals need texts too long to quote.
    """

    id: str
    name: str
    group: Group
    scope: Scope
    strength: Strength
    description: str
    caveat: str
    detect: Detector
    flagged_examples: tuple[str, ...] = ()
    clean_examples: tuple[str, ...] = ()
    # For a document signal backed by a measurement (SPEC section 12): the
    # measurement's ID, the threshold, and "below" or "at_or_above".
    measure_id: str = ""
    threshold: float | None = None
    flag_when: str = ""
    # For a signal that reads a language model's word scores (SPEC section 13):
    # the models its numbers were set for. It runs only with one of them.
    models: tuple[str, ...] = ()
    # For a signal that reports what a judge pointed out (SPEC section 14): the
    # judges it was tried with. It runs only with one of them.
    judges: tuple[str, ...] = ()
    # The languages its lists and numbers were set for (SPEC section 15). It runs
    # only on a text read in one of them.
    languages: tuple[str, ...] = ("en",)
    # Where a language's threshold differs from ``threshold``: (language, value) pairs.
    other_thresholds: tuple[tuple[str, float], ...] = ()

    def threshold_for(self, language: str) -> float | None:
        """The threshold for a text read in ``language``."""
        return dict(self.other_thresholds).get(language, self.threshold)
