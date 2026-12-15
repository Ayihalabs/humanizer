"""A language model's guesses for each next word of a text (SPEC section 13).

Nothing here talks to a model. A ``Predictor`` does, and ``aitells.ollama``
has the one that exists. This module decides what is asked, word by word,
and reads the answers.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from aitells.text import Document, Span

GUESSES = 20
BLOCK_WORDS = 800
# A word is expected when it is among this many of the model's best guesses.
EXPECTED_RANK = 5


class PredictorError(ValueError):
    """The model could not be asked, or did not answer as expected."""


@dataclass(frozen=True, slots=True)
class Guess:
    token: str
    logprob: float


@dataclass(frozen=True, slots=True)
class WordScore:
    start: int
    end: int
    rank: int  # the word's place among the guesses, 1 to GUESSES; 0 when it is not one
    logprob: float | None  # of the guess that is the word


class Predictor(Protocol):
    @property
    def name(self) -> str:
        """What reports call the model, for example ``ollama:gemma4:e4b``."""

    @property
    def identity(self) -> str:
        """Changes whenever the same context could get other guesses."""

    def guesses(self, context: str) -> Sequence[Guess]:
        """The most likely next tokens after ``context``, most likely first."""


def is_expected(item: WordScore) -> bool:
    return 0 < item.rank <= EXPECTED_RANK


def lettered(doc: Document) -> list[WordScore] | None:
    """The scores of the words that contain a letter; None when no model was asked.

    Numbers are left out: no model guesses them, and a text with many of them,
    such as one with numbered citations, would look less predictable for that
    reason alone.
    """
    if doc.word_scores is None:
        return None
    text = doc.text
    return [
        item
        for item in doc.word_scores
        if any(character.isalpha() for character in text[item.start : item.end])
    ]


def blocks(doc: Document) -> list[Span]:
    """Runs of whole paragraphs, each scored with no text before it."""
    spans: list[Span] = []
    start, end, words = -1, 0, 0
    for paragraph, count in zip(doc.paragraphs, doc.paragraph_word_counts, strict=True):
        if start >= 0 and words + count > BLOCK_WORDS:
            spans.append(Span(start, end))
            start, words = -1, 0
        if start < 0:
            start = paragraph.start
        end, words = paragraph.end, words + count
    if start >= 0:
        spans.append(Span(start, end))
    return spans


def cut_before(text: str, block_start: int, word_start: int) -> int:
    """Where the context for a word ends: before the one space that precedes it, if any."""
    before = word_start - 1
    if before > block_start and text[before] == " " and not text[before - 1].isspace():
        return before
    return word_start


def score(doc: Document, predictor: Predictor, cache: Path | None = None) -> tuple[WordScore, ...]:
    """One score per word of the text, in order."""
    text = doc.text
    scores: list[WordScore] = []
    words = iter(doc.words)
    word = next(words, None)
    for block in blocks(doc):
        inside: list[Span] = []
        while word is not None and word.start < block.end:
            inside.append(word)
            word = next(words, None)
        cuts = [cut_before(text, block.start, item.start) for item in inside]
        answers = _block_guesses(
            text[block.start : block.end], [cut - block.start for cut in cuts], predictor, cache
        )
        for item, cut, guesses in zip(inside, cuts, answers, strict=True):
            target = text[cut : item.end]
            rank, logprob = 0, None
            for place, guess in enumerate(guesses, start=1):
                if guess.token == target:
                    rank, logprob = place, guess.logprob
                    break
            scores.append(WordScore(item.start, item.end, rank, logprob))
    return tuple(scores)


def _block_guesses(
    block: str, cuts: Sequence[int], predictor: Predictor, cache: Path | None
) -> list[list[Guess]]:
    """The guesses at every cut of one block, from the cache when they are there."""
    path = None
    if cache is not None:
        key = json.dumps([predictor.identity, GUESSES, block, list(cuts)], ensure_ascii=False)
        path = cache / (hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, list) and len(stored) == len(cuts):
                return [[Guess(str(t), float(p)) for t, p in guesses] for guesses in stored]
        except (OSError, ValueError, TypeError):
            pass  # absent or unreadable: ask the model
    answers = [list(predictor.guesses(block[:cut]))[:GUESSES] for cut in cuts]
    if cache is not None and path is not None:
        cache.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(f".{os.getpid()}.tmp")
        rows = [[[guess.token, guess.logprob] for guess in guesses] for guesses in answers]
        partial.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        partial.replace(path)
    return answers
