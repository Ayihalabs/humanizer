"""Turn extracted blocks into a paper: exclusions, sections, analysed text
(SPEC sections 9.2, 9.8, 9.9, 9.10).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace

from aitells.paper.headings import FLOAT_NUMBER, FLOAT_WORDS, REFERENCE_HEADINGS, bare_title
from aitells.paper.model import Block, BlockKind, Help, Paper, RawBlock, Section
from aitells.text import WORD_RE

PARAGRAPH_SEPARATOR = "\n\n"

# `Fig` needs its period here: `Fig 2:` is too rare to tell from prose.
_CAPTION_RE = re.compile(
    rf"(?!fig\s){FLOAT_WORDS}\s+{FLOAT_NUMBER}[ \u00a0\u202f]?[.:]", re.IGNORECASE
)
_FLOAT_LABEL_RE = re.compile(rf"{FLOAT_WORDS}\s+{FLOAT_NUMBER}", re.IGNORECASE)
# Reasons a reader gives to blocks set in another size than the body's.
SET_APART = frozenset({"small-print", "display"})


def build_paper(
    name: str, fmt: str, pages: int | None, raw: Iterable[RawBlock], reader: Help | None = None
) -> Paper:
    cleaned = [replace(block, text=block.text.strip()) for block in raw]
    cleaned = [block for block in cleaned if WORD_RE.search(block.text)]
    classified = apply_exclusions(cleaned)

    blocks: list[Block] = []
    sections: list[Section] = []
    parts: list[str] = []
    offset = 0
    for index, raw_block in enumerate(classified):
        if raw_block.kind is BlockKind.HEADING or not sections:
            if sections:
                sections[-1] = replace(sections[-1], end_block=index)
            is_heading = raw_block.kind is BlockKind.HEADING
            sections.append(
                Section(
                    index=len(sections),
                    title=raw_block.text if is_heading else "",
                    level=raw_block.level if is_heading else 0,
                    first_block=index,
                    end_block=index,
                )
            )
        start = end = None
        if raw_block.kind is BlockKind.PARAGRAPH:
            if parts:
                offset += len(PARAGRAPH_SEPARATOR)
            start, end = offset, offset + len(raw_block.text)
            offset = end
            parts.append(raw_block.text)
        blocks.append(
            Block(
                index=index,
                kind=raw_block.kind,
                text=raw_block.text,
                level=raw_block.level if raw_block.kind is BlockKind.HEADING else 0,
                page=raw_block.page,
                reason=raw_block.reason if raw_block.kind is BlockKind.EXCLUDED else "",
                section=len(sections) - 1,
                start=start,
                end=end,
            )
        )
    if sections:
        sections[-1] = replace(sections[-1], end_block=len(blocks))
    return Paper(
        name=name,
        format=fmt,
        pages=pages,
        blocks=tuple(blocks),
        sections=tuple(sections),
        text=PARAGRAPH_SEPARATOR.join(parts),
        reader=reader,
    )


def apply_exclusions(blocks: Iterable[RawBlock]) -> list[RawBlock]:
    """Turn paragraphs that are not the author's prose into excluded blocks."""
    result: list[RawBlock] = []
    zone_level: int | None = None  # level of the heading that opened a references zone
    for block in blocks:
        if block.kind is BlockKind.HEADING:
            if zone_level is not None and block.level <= zone_level:
                zone_level = None
            if zone_level is None and bare_title(block.text) in REFERENCE_HEADINGS:
                zone_level = block.level
        elif block.kind is BlockKind.PARAGRAPH:
            reason = _exclusion_reason(block.text, in_references=zone_level is not None)
            if reason:
                block = replace(block, kind=BlockKind.EXCLUDED, reason=reason)
        elif block.reason in SET_APART:
            # Small or large type: the reference list if it is under that
            # heading, a caption if it starts like one.
            if zone_level is not None:
                block = replace(block, reason="references")
            elif _FLOAT_LABEL_RE.match(block.text):
                block = replace(block, reason="caption")
        result.append(block)
    return result


def _exclusion_reason(text: str, *, in_references: bool) -> str:
    if in_references:
        return "references"
    if _CAPTION_RE.match(text):
        return "caption"
    letters = sum(1 for char in text if char.isalpha())
    visible = sum(1 for char in text if not char.isspace())
    if letters * 2 < visible:
        return "non-prose"
    return ""
