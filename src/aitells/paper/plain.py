"""Readers for text and Markdown content (SPEC sections 9.4 and 9.5)."""

from __future__ import annotations

import re

from aitells.paper.headings import heading_level
from aitells.paper.model import BlockKind, RawBlock

_PARAGRAPH_BREAK_RE = re.compile(r"\n\s*\n")
_FENCE_OPEN_RE = re.compile(r" {0,3}(`{3,}|~{3,})")
_ATX_HEADING_RE = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*")


def normalise_newlines(content: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n")


def read_text(content: str) -> list[RawBlock]:
    blocks = []
    for piece in _PARAGRAPH_BREAK_RE.split(normalise_newlines(content)):
        piece = piece.strip()
        if not piece:
            continue
        level = heading_level(piece) if "\n" not in piece else 0
        if level:
            blocks.append(RawBlock(BlockKind.HEADING, piece, level))
        else:
            blocks.append(RawBlock(BlockKind.PARAGRAPH, piece))
    return blocks


def read_markdown(content: str) -> list[RawBlock]:
    blocks: list[RawBlock] = []
    paragraph: list[str] = []
    code: list[str] = []
    fence = ""  # the fence character while inside a fenced block

    def end_paragraph() -> None:
        if not paragraph:
            return
        text = "\n".join(paragraph)
        if all(line.lstrip().startswith("|") for line in paragraph):
            blocks.append(RawBlock(BlockKind.EXCLUDED, text, reason="table"))
        else:
            blocks.append(RawBlock(BlockKind.PARAGRAPH, text))
        paragraph.clear()

    def end_code() -> None:
        blocks.append(RawBlock(BlockKind.EXCLUDED, "\n".join(code), reason="code"))
        code.clear()

    for line in normalise_newlines(content).split("\n"):
        if fence:
            code.append(line)
            stripped = line.strip()
            if len(stripped) >= 3 and set(stripped) == {fence}:
                end_code()
                fence = ""
            continue
        opening = _FENCE_OPEN_RE.match(line)
        if opening:
            end_paragraph()
            fence = opening.group(1)[0]
            code.append(line)
            continue
        heading = _ATX_HEADING_RE.fullmatch(line)
        if heading:
            end_paragraph()
            blocks.append(RawBlock(BlockKind.HEADING, heading.group(2), len(heading.group(1))))
        elif not line.strip():
            end_paragraph()
        else:
            paragraph.append(line)
    end_paragraph()
    if fence:
        end_code()
    return blocks
