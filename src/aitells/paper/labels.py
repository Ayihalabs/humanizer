"""A model's labels for the blocks of a PDF, and the checking of them (SPEC section 9.11).

A PDF does not say what its pieces are. The rules of section 9.7 decide from
type and position. A model that reads the words can correct them: it is shown
the start and the end of every block and names what each block is.

The model's answer can change what a block counts as, and nothing else. No
text from the model enters the paper.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Protocol

from aitells.paper.model import BlockKind, Help, RawBlock
from aitells.paper.pdf import DISPLAY, SMALL_PRINT
from aitells.text import WORD_RE

# What a block can be, and how the question describes it.
LABELS = {
    "prose": "running text of the paper: sentences in a paragraph, whatever section they belong to",
    "heading": "the title of a section or subsection",
    "caption": "the caption or legend of a figure or table",
    "table": "rows, columns or cells of a table, or data listed in columns",
    "formula": "an equation, formula, pseudo-code or program code",
    "reference": "an entry of the reference list",
    "front": "the paper's title, author names, affiliations, addresses, keywords, dates, "
    "journal or licence notes",
    "other": "anything else: page furniture, fragments, text inside a figure",
}
# The reason a block is excluded for, by the label that excludes it.
REASONS = {
    "caption": "caption",
    "table": "table",
    "formula": "formula",
    "reference": "references",
    "front": "front-matter",
    "other": "other",
}
BATCH = 60
HEAD_WORDS, TAIL_WORDS = 30, 8
MIN_PROSE_WORDS = 15
TRIED_WITH = ("ollama:gemma4:e4b", "claude:claude-opus-5-5")

_SET = {
    BlockKind.HEADING: "set apart, short",
    BlockKind.PARAGRAPH: "body type",
    SMALL_PRINT: "small type",
    DISPLAY: "large type",
}


class LabellerError(ValueError):
    """The model could not be asked."""


class LabellerDeclined(LabellerError):
    """The model would not answer this question."""


class Labeller(Protocol):
    @property
    def name(self) -> str:
        """What reports call the model, for example ``ollama:gemma4:e4b``."""

    @property
    def identity(self) -> str:
        """Changes whenever the same question could get another kind of answer."""

    @property
    def remote(self) -> bool:
        """Whether asking the model sends the question off this computer."""

    def label(self, question: str, numbers: Sequence[int]) -> str:
        """The model's answer to one question, which is about the pieces ``numbers``."""


def excerpt(text: str) -> str:
    """The first words of a block, and its last words if it is long."""
    words = text.split()
    if len(words) <= HEAD_WORDS + TAIL_WORDS:
        return " ".join(words)
    return " ".join(words[:HEAD_WORDS]) + " … " + " ".join(words[-TAIL_WORDS:])


def question(blocks: Sequence[RawBlock], first: int) -> str:
    """The question about ``blocks``, which are numbered from ``first``."""
    lines = [
        "Below are numbered pieces of text taken from the PDF of a research paper, in reading "
        "order. Say what each piece is, with one of these labels:",
        "",
        *(f"{name}: {meaning}" for name, meaning in LABELS.items()),
        "",
        "Each piece is given as its number, how it is set, its length, then its first words "
        '(and its last words after "…").',
        "Answer with JSON only, one entry for every number: "
        '{"labels": {"1": "prose", "2": "heading"}}',
        "",
    ]
    for number, block in enumerate(blocks, start=first):
        how = _SET.get(block.kind) or _SET.get(block.reason, "set apart")
        count = len(WORD_RE.findall(block.text))
        lines.append(f"{number} [{how}, {count} words] {excerpt(block.text)}")
    return "\n".join(lines)


def parse(answer: str, first: int, count: int) -> list[str] | None:
    """The labels of pieces ``first`` to ``first + count - 1``.

    None unless the answer names exactly those pieces and gives each a label
    from the list.
    """
    start, end = answer.find("{"), answer.rfind("}")
    try:
        given = json.loads(answer[start : end + 1])["labels"]
        labels = [given[str(first + offset)] for offset in range(count)]
    except (ValueError, KeyError, TypeError):
        return None
    if len(given) != count or not all(
        isinstance(label, str) and label in LABELS for label in labels
    ):
        return None
    return labels


def apply(block: RawBlock, label: str) -> RawBlock:
    """The block as the label makes it; the block itself when the label changes nothing."""
    if block.kind is BlockKind.PARAGRAPH:
        if label in REASONS:
            return replace(block, kind=BlockKind.EXCLUDED, reason=REASONS[label])
    elif block.kind is BlockKind.HEADING:
        if label == "prose":
            return replace(block, kind=BlockKind.PARAGRAPH, level=0)
        if label in REASONS:
            return replace(block, kind=BlockKind.EXCLUDED, level=0, reason=REASONS[label])
    elif (
        block.reason in (SMALL_PRINT, DISPLAY)
        and label == "prose"
        and len(WORD_RE.findall(block.text)) >= MIN_PROSE_WORDS
    ):
        return replace(block, kind=BlockKind.PARAGRAPH, reason="")
    return block


def relabel(
    blocks: Sequence[RawBlock], labeller: Labeller, cache: Path | None = None
) -> tuple[list[RawBlock], Help]:
    """The blocks as the model's labels make them, and what the labels did.

    Raises ``ValueError`` when the model cannot be asked.
    """
    result = list(blocks)
    changed = batches = unanswered = 0
    for start in range(0, len(blocks), BATCH):
        part = blocks[start : start + BATCH]
        batches += 1
        labels = _labels(part, start + 1, labeller, cache)
        if labels is None:
            unanswered += 1
            continue
        for offset, (block, label) in enumerate(zip(part, labels, strict=True)):
            relabelled = apply(block, label)
            if relabelled is not block:
                result[start + offset] = relabelled
                changed += 1
    return result, Help(labeller.name, labeller.remote, len(blocks), changed, batches, unanswered)


def _labels(
    part: Sequence[RawBlock], first: int, labeller: Labeller, cache: Path | None
) -> list[str] | None:
    """The model's labels for one batch; None if it gave no usable answer.

    The answer is kept in the cache as the model gave it, so a batch is asked about once.
    """
    asked = question(part, first)
    path = None
    if cache is not None:
        key = json.dumps([labeller.identity, asked], ensure_ascii=False)
        path = cache / (hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")
        try:
            stored: Any = json.loads(path.read_text(encoding="utf-8"))
            if stored is None:
                return None
            if isinstance(stored, str):
                return parse(stored, first, len(part))
        except (OSError, ValueError):
            pass  # absent or unreadable: ask the model
    answer: str | None
    try:
        answer = labeller.label(asked, range(first, first + len(part)))
    except LabellerDeclined:
        answer = None
    if cache is not None and path is not None:
        cache.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(f".{os.getpid()}.tmp")
        partial.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
        partial.replace(path)
    return None if answer is None else parse(answer, first, len(part))
