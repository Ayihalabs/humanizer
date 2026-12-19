"""Text segmentation: words, sentences and offsets (SPEC section 2).

The rules for words and sentences depend on the language the text is read in
(SPEC section 15); offsets, lines and paragraphs do not.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING

from aitells.languages import DEFAULT, LANGUAGES

if TYPE_CHECKING:
    from aitells.judge import Reading
    from aitells.predict import WordScore

WORD_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")

_PARAGRAPH_BREAK_RE = re.compile(r"\n\s*\n")
_CLOSERS = "\"'”’)]"
_TERMINATOR_RE = re.compile(r"[.!?]+[\"'”’)\]]*(?=\s|$)")
_LAST_TOKEN_RE = re.compile(r"[^\W_]+(?:\.[^\W_]+)*$")

ABBREVIATIONS = frozenset(
    {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "e.g", "i.e", "fig", "al", "cf"}
)

# French: an elided form and the word after its apostrophe are two words.
ELIDED_FR = ("jusqu", "lorsqu", "puisqu", "quoiqu", "qu", "c", "d", "j", "l", "m", "n", "s", "t")
WORD_RE_FR = re.compile(
    rf"(?<![^\W_])(?:{'|'.join(ELIDED_FR)})(?=['’][^\W_])|[^\W_]+(?:['’\-][^\W_]+)*",
    re.IGNORECASE,
)
# French: a closing guillemet, alone or after one space, also closes a sentence.
_TERMINATOR_RE_FR = re.compile(r"[.!?]+(?:[\"'”’)\]]|[ \u00a0\u202f]?»)*(?=\s|$)")
_CLOSERS_FR = _CLOSERS + "» \u00a0\u202f"
ABBREVIATIONS_FR = frozenset(
    {
        "mm",
        "mme",
        "mlle",
        "dr",
        "pr",
        "prof",
        "st",
        "ste",
        "vs",
        "e.g",
        "i.e",
        "fig",
        "tab",
        "al",
        "cf",
        "p",
        "pp",
        "vol",
        "chap",
        "art",
        "éd",
        "env",
        "ex",
        "ibid",
    }
)


@dataclass(frozen=True, slots=True)
class _Rules:
    word: re.Pattern[str]
    terminator: re.Pattern[str]
    closers: str
    abbreviations: frozenset[str]


_RULES = {
    "en": _Rules(WORD_RE, _TERMINATOR_RE, _CLOSERS, ABBREVIATIONS),
    "fr": _Rules(WORD_RE_FR, _TERMINATOR_RE_FR, _CLOSERS_FR, ABBREVIATIONS_FR),
}
assert set(_RULES) == set(LANGUAGES)


@dataclass(frozen=True, slots=True)
class Span:
    start: int
    end: int


class Document:
    """A text plus lazily computed segmentation."""

    def __init__(self, text: str, language: str = DEFAULT) -> None:
        self.text = text
        self.language = language
        self._rules = _RULES[language]
        # One score per word when a language model was asked (SPEC section 13).
        self.word_scores: tuple[WordScore, ...] | None = None
        # What a judge pointed out, when one was asked (SPEC section 14).
        self.reading: Reading | None = None

    @cached_property
    def words(self) -> tuple[Span, ...]:
        return tuple(Span(m.start(), m.end()) for m in self._rules.word.finditer(self.text))

    @cached_property
    def paragraphs(self) -> tuple[Span, ...]:
        spans: list[Span] = []
        for start, end in self._paragraph_bounds:
            self._emit(start, end, spans)
        return tuple(spans)

    @cached_property
    def sentences(self) -> tuple[Span, ...]:
        spans: list[Span] = []
        for start, end in self._paragraph_bounds:
            self._split_paragraph(start, end, spans)
        return tuple(spans)

    @cached_property
    def paragraph_word_counts(self) -> tuple[int, ...]:
        return tuple(self.count_words(p.start, p.end) for p in self.paragraphs)

    @cached_property
    def sentence_word_counts(self) -> tuple[int, ...]:
        return tuple(self.count_words(s.start, s.end) for s in self.sentences)

    @cached_property
    def _paragraph_bounds(self) -> tuple[tuple[int, int], ...]:
        """The pieces between paragraph breaks, untrimmed."""
        bounds = []
        start = 0
        for brk in _PARAGRAPH_BREAK_RE.finditer(self.text):
            bounds.append((start, brk.start()))
            start = brk.end()
        bounds.append((start, len(self.text)))
        return tuple(bounds)

    def count_words(self, start: int, end: int) -> int:
        return sum(1 for _ in self._rules.word.finditer(self.text, start, end))

    def sentence_at(self, offset: int) -> Span | None:
        """The sentence whose span contains ``offset``, if any."""
        starts = self._sentence_starts
        index = bisect_right(starts, offset) - 1
        if index < 0:
            return None
        sentence = self.sentences[index]
        return sentence if offset < sentence.end else None

    def line_col(self, offset: int) -> tuple[int, int]:
        """1-based line and column of ``offset``."""
        index = bisect_right(self._line_starts, offset) - 1
        return index + 1, offset - self._line_starts[index] + 1

    @cached_property
    def _sentence_starts(self) -> list[int]:
        return [s.start for s in self.sentences]

    @cached_property
    def _line_starts(self) -> list[int]:
        return [0, *(m.end() for m in re.finditer(r"\n", self.text))]

    def _split_paragraph(self, start: int, end: int, out: list[Span]) -> None:
        cursor = start
        for match in self._rules.terminator.finditer(self.text, start, end):
            if self._is_abbreviation(cursor, match):
                continue
            self._emit(cursor, match.end(), out)
            cursor = match.end()
        self._emit(cursor, end, out)

    def _is_abbreviation(self, cursor: int, terminator: re.Match[str]) -> bool:
        if terminator.group().rstrip(self._rules.closers) != ".":
            return False
        token = _LAST_TOKEN_RE.search(self.text, cursor, terminator.start())
        if token is None:
            return False
        word = token.group()
        return word.lower() in self._rules.abbreviations or (len(word) == 1 and word.isupper())

    def _emit(self, start: int, end: int, out: list[Span]) -> None:
        while start < end and self.text[start].isspace():
            start += 1
        while end > start and self.text[end - 1].isspace():
            end -= 1
        if start < end and self._rules.word.search(self.text, start, end):
            out.append(Span(start, end))
