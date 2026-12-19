"""The languages a text can be read in, and how one is chosen (SPEC section 15)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

LANGUAGES = ("en", "fr")
NAMES = {"en": "English", "fr": "French"}
DEFAULT = "en"

# Words so common that any running text in the language is full of them. No word
# is on both lists, and none is a common word of the other language.
COMMON_WORDS: dict[str, frozenset[str]] = {
    "en": frozenset(
        {
            "the",
            "of",
            "and",
            "to",
            "in",
            "is",
            "that",
            "for",
            "with",
            "as",
            "was",
            "by",
            "are",
            "this",
            "be",
            "from",
            "or",
            "which",
            "were",
            "at",
            "not",
            "have",
            "it",
            "has",
            "been",
        }
    ),
    "fr": frozenset(
        {
            "le",
            "la",
            "les",
            "de",
            "des",
            "du",
            "et",
            "à",
            "un",
            "une",
            "est",
            "que",
            "qui",
            "dans",
            "pour",
            "par",
            "sur",
            "au",
            "aux",
            "ce",
            "cette",
            "il",
            "ne",
            "pas",
            "sont",
        }
    ),
}

MIN_WORDS_TO_CHECK = 50
MIN_COMMON_SHARE = 0.15

# The general word rule of SPEC section 2.2, which is the same for every language.
_WORD_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")


class LanguageError(ValueError):
    """A language this tool does not read was asked for."""


@dataclass(frozen=True, slots=True)
class Language:
    """The language a text was read in."""

    code: str
    detected: bool  # chosen from the text; False when the caller named it
    matches: bool | None  # whether the text looks like it; None when too short to tell

    @property
    def name(self) -> str:
        return NAMES[self.code]

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "detected": self.detected, "matches": self.matches}


def _counts(text: str) -> tuple[int, dict[str, int]]:
    """The number of words, and how many of them are common words of each language."""
    words = [match.group().lower() for match in _WORD_RE.finditer(text)]
    return len(words), {
        code: sum(1 for word in words if word in COMMON_WORDS[code]) for code in LANGUAGES
    }


def _detect(words: int, counts: dict[str, int]) -> str:
    """The language with the most common words; English on a tie.

    In a text long enough to check, a language other than English is detected
    only when its common words are a fair share of all words: a handful of
    look-alikes in some other language is not French.
    """
    best = max(LANGUAGES, key=lambda code: (counts[code], code == DEFAULT))
    if words >= MIN_WORDS_TO_CHECK and counts[best] < MIN_COMMON_SHARE * words:
        return DEFAULT
    return best


def detect(text: str) -> str:
    """The language ``text`` is read in when none is asked for."""
    return _detect(*_counts(text))


def choose(text: str, asked: str | None = None) -> Language:
    """The language to read ``text`` in: the one asked for, or else the one detected.

    Raises ``LanguageError`` when ``asked`` is not a language this tool reads.
    """
    if asked is not None and asked not in LANGUAGES:
        known = ", ".join(LANGUAGES)
        raise LanguageError(f"unknown language {asked!r}; the languages are: {known}")
    words, counts = _counts(text)
    code = asked or _detect(words, counts)
    matches = None if words < MIN_WORDS_TO_CHECK else counts[code] >= MIN_COMMON_SHARE * words
    return Language(code, asked is None, matches)


def describe(language: dict[str, Any]) -> str:
    """One line for a report, from the dictionary form of a ``Language``."""
    name = NAMES[language["code"]]
    line = f"Language: {name} ({'detected' if language['detected'] else 'as asked'})."
    if language["matches"] is False:
        percent = round(MIN_COMMON_SHARE * 100)
        line += (
            f" Fewer than {percent}% of the words are common {name} words: the text may be "
            "in another language, and then findings are missing."
        )
    return line
