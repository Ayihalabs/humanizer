"""Reader for PDF files (SPEC section 9.7).

Text extraction needs the optional dependency pypdf, which reads some
embedded fonts with fonttools when that is installed. Everything after
extraction, :func:`blocks_from_lines`, is pure and has no dependency.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any

from aitells.paper.headings import (
    FLOAT_NUMBER,
    FLOAT_WORDS,
    KNOWN_HEADINGS,
    bare_title,
    heading_level,
)
from aitells.paper.model import BlockKind, PaperError, RawBlock
from aitells.text import WORD_RE

# A word space, in thousandths of the type size, for PDFs that move the next
# word into place instead of writing a space.
SPACE_WIDTH = 250
SHORT_LINE_RATIO = 0.8
MIN_PAGES_FOR_RUNNING_LINES = 3
SAME_HEIGHT = 3.0
MIN_LINES_AT_EDGE = 4
MIN_INDENT, MAX_INDENT = 4.0, 40.0
GAP_RATIO = 1.35
MAX_HEADING_WORDS = 12
MAX_LEVEL = 6

SMALL_PRINT = "small-print"
DISPLAY = "display"
# Stands for a character that is in the PDF and could not be read.
UNREADABLE = "\ufffd"

# Says which character a glyph name stands for, or None; the PDF library's own.
GlyphNamer = Callable[[str], str | None]

# Code points, not literals: the soft hyphen is invisible in an editor.
_LIGATURES: dict[int, str | None] = {
    0x00AD: None,  # soft hyphen
    0xFB00: "ff",
    0xFB01: "fi",
    0xFB02: "fl",
    0xFB03: "ffi",
    0xFB04: "ffl",
}
_PAGE_NUMBER_RE = re.compile(
    r"\d{1,4}|[-–—]\s*\d{1,4}\s*[-–—]|page\s+\d+(?:\s+of\s+\d+)?",
    re.IGNORECASE,
)
_SENTENCE_END_RE = re.compile(r"[.!?][\"'”’)\]]*$")
_HYPHEN_END_RE = re.compile(r"[^\W\d_]-$")
FLOAT_LABEL_RE = re.compile(rf"{FLOAT_WORDS}\s+{FLOAT_NUMBER}", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Line:
    """A line of a page: its text, where it starts, and the type most of it is set in.

    ``x`` and ``y`` are in points from the left and the bottom of the page.
    They are None, and ``size`` is 0, when the PDF library reports none.
    """

    text: str
    x: float | None = None
    y: float | None = None
    font: str = ""
    size: float = 0.0


@dataclass(slots=True)
class _Item:
    line: Line
    page: int
    after_blank: bool
    kind: str = "plain"  # plain, styled, small or large (SPEC 9.7 step 4)
    level: int = 0  # of a heading line; 0 for any other line


def read_pdf(path: Path) -> tuple[list[RawBlock], int]:
    """The blocks of the PDF at ``path`` and its page count."""
    pages = extract_pages(path)
    return blocks_from_lines(pages), len(pages)


def extract_pages(path: Path) -> list[list[Line]]:
    """The lines of each page."""
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise PaperError(
            'PDF input needs the optional package pypdf: pip install "aitells[pdf]"'
        ) from error
    namer = _glyph_namer()
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PaperError(f"{path.name} is password-protected")
        pages = [_page_lines(page, namer) for page in reader.pages]
    except (PaperError, OSError):
        raise
    except Exception as error:  # a third-party parser reading an untrusted file
        raise PaperError(f"cannot read {path.name} as a PDF: {error}") from error
    if not any(line.text.strip() for page in pages for line in page):
        raise PaperError(f"{path.name} has no extractable text; it may be a scan")
    return pages


def _glyph_namer() -> GlyphNamer | None:
    """The PDF library's way of naming a glyph's character; None if it has moved."""
    try:
        from pypdf._cmap import _glyph_name_to_unicode
    except ImportError:
        return None
    return _glyph_name_to_unicode


def _resolved(value: Any) -> Any:
    """The object itself where a PDF holds a reference to it."""
    return value.get_object() if hasattr(value, "get_object") else value


def unnamed_glyphs(font: Any, namer: GlyphNamer) -> list[str]:
    """The glyph names in the font's encoding for which no character is known."""
    encoding = _resolved(font.get("/Encoding")) if isinstance(font, dict) else None
    differences = _resolved(encoding.get("/Differences")) if isinstance(encoding, dict) else None
    if not isinstance(differences, (list, tuple)):
        return []
    names = {str(entry) for entry in map(_resolved, differences) if isinstance(entry, str)}
    return sorted(name for name in names if name.startswith("/") and namer(name) is None)


def mark_unreadable(text: str, names: Iterable[str]) -> str:
    """``text`` with every one of ``names`` replaced by the mark, longer names first."""
    for name in sorted(names, key=len, reverse=True):
        text = text.replace(name, UNREADABLE)
    return text


def _page_lines(page: Any, namer: GlyphNamer | None = None) -> list[Line]:
    """The page's lines in the order the PDF draws them."""
    lines: list[Line] = []
    text: list[str] = []
    types: Counter[tuple[str, float]] = Counter()
    start: list[float] = []
    unnamed: dict[int, list[str]] = {}  # by font, for this page

    def end_line() -> None:
        font, size = types.most_common(1)[0][0] if types else ("", 0.0)
        x = start[0] if start else None
        y = start[1] if start else None
        lines.append(Line("".join(text), x, y, font, size))
        text.clear()
        types.clear()
        start.clear()

    def visit(piece: str, cm: Sequence[float], tm: Sequence[float], font: Any, size: float) -> None:
        if namer is not None and "/" in piece:
            if id(font) not in unnamed:
                unnamed[id(font)] = unnamed_glyphs(font, namer)
            piece = mark_unreadable(piece, unnamed[id(font)])
        for index, part in enumerate(piece.split("\n")):
            if index:
                end_line()
            if part.strip():
                if not start:
                    start.extend(
                        (
                            tm[4] * cm[0] + tm[5] * cm[2] + cm[4],
                            tm[4] * cm[1] + tm[5] * cm[3] + cm[5],
                        )
                    )
                scale = math.hypot(tm[2], tm[3]) * math.hypot(cm[2], cm[3])
                name = str(font.get("/BaseFont", "")) if isinstance(font, dict) else ""
                kind = (name.rsplit("+", 1)[-1].lstrip("/"), round(float(size) * scale * 2) / 2)
                types[kind] += sum(char.isalnum() for char in part)
            text.append(part)

    page.extract_text(visitor_text=visit, space_width=SPACE_WIDTH)
    if text:
        end_line()
    return lines


def blocks_from_pages(pages: Sequence[Sequence[str]]) -> list[RawBlock]:
    """Blocks from lines of which only the text is known."""
    return blocks_from_lines([[Line(text) for text in page] for page in pages])


def blocks_from_lines(pages: Sequence[Sequence[Line]]) -> list[RawBlock]:
    cleaned = [
        [replace(line, text=line.text.translate(_LIGATURES).strip()) for line in page]
        for page in pages
    ]
    cleaned = [
        [line for line in page if not _PAGE_NUMBER_RE.fullmatch(line.text)] for page in cleaned
    ]
    cleaned = _drop_repeated_lines(cleaned)
    cleaned = _drop_running_lines(cleaned)

    items: list[_Item] = []
    for number, page in enumerate(cleaned, start=1):
        blank = False
        for line in page:
            if line.text:
                items.append(_Item(line, number, after_blank=blank))
                blank = False
            else:
                blank = True

    body = _body_type(items)
    for item in items:
        item.kind = _kind(item.line, body)
    typeset = any(item.kind != "plain" for item in items)
    _find_headings(items, typeset)

    plain = [item for item in items if item.kind == "plain"]
    lengths = [len(item.line.text) for item in plain if not item.level]
    typical = median(lengths) if lengths else 0
    spacing = _line_spacing(plain, body)
    edges = _column_edges(items)

    blocks: list[RawBlock] = []
    current: list[_Item] = []

    def end_block() -> None:
        if not current:
            return
        first = current[0]
        text = _join_lines([item.line.text for item in current])
        role = _role(first)
        if role == "heading":
            blocks.append(RawBlock(BlockKind.HEADING, text, first.level, page=first.page))
        elif role == "body":
            blocks.append(RawBlock(BlockKind.PARAGRAPH, text, page=first.page))
        else:
            reason = SMALL_PRINT if role == "small" else DISPLAY
            blocks.append(RawBlock(BlockKind.EXCLUDED, text, page=first.page, reason=reason))
        current.clear()

    for item in items:
        if current:
            previous = current[-1]
            moved = _moved(previous, item, spacing)
            gap = not moved and _gap(previous, item, spacing)
            ended = bool(_SENTENCE_END_RE.search(previous.line.text))
            role = _role(item)
            if item.after_blank or role != _role(previous):
                new = True
            elif role == "heading":
                new = not typeset or moved or gap or _type(item) != _type(previous)
                new = new or item.line.y is None
            elif role == "body":
                short = len(previous.line.text) < SHORT_LINE_RATIO * typical
                indent = not moved and _indented(item, edges.get(item.page, ()))
                new = (ended and (short or moved)) or indent or gap
            else:
                new = (
                    gap
                    or (moved and ended)
                    or item.line.size != previous.line.size
                    or bool(FLOAT_LABEL_RE.match(item.line.text))
                )
            if new:
                end_block()
        current.append(item)
    end_block()
    return blocks


def _type(item: _Item) -> tuple[str, float]:
    return (item.line.font, item.line.size)


def _role(item: _Item) -> str:
    if item.level:
        return "heading"
    return "body" if item.kind in ("plain", "styled") else item.kind


def _body_type(items: Sequence[_Item]) -> tuple[str, float] | None:
    """The type that most of the document's letters and digits are set in."""
    counts: Counter[tuple[str, float]] = Counter()
    for item in items:
        if item.line.size:
            counts[_type(item)] += sum(char.isalnum() for char in item.line.text)
    return counts.most_common(1)[0][0] if counts else None


def _kind(line: Line, body: tuple[str, float] | None) -> str:
    if body is None or not line.size:
        return "plain"
    if line.size < body[1]:
        return "small"
    if line.size > body[1]:
        return "large"
    return "plain" if line.font == body[0] else "styled"


def _find_headings(items: list[_Item], typeset: bool) -> None:
    if not typeset:
        for item in items:
            item.level = heading_level(item.line.text)
        return
    for index in range(len(items) - 1, -1, -1):
        item = items[index]
        after = items[index + 1] if index + 1 < len(items) else None
        if bare_title(item.line.text) in KNOWN_HEADINGS or (
            _set_apart(item) and after is not None and _may_follow_a_heading(after, item)
        ):
            item.level = 1
    # Levels follow the size of the type: the largest is level 1.
    types = list(dict.fromkeys(_type(item) for item in items if item.level))
    types.sort(key=lambda kind: -kind[1])
    for item in items:
        if item.level:
            item.level = min(types.index(_type(item)) + 1, MAX_LEVEL)


def _may_follow_a_heading(after: _Item, item: _Item) -> bool:
    """Body text, or a heading that is not in larger type."""
    if after.level:
        return after.line.size <= item.line.size
    return after.kind == "plain"


def _set_apart(item: _Item) -> bool:
    """A short line in another type than the body's that reads like a title."""
    text = item.line.text
    if item.kind == "plain" or text[-1] in ".,;" or not (text[0].isupper() or text[0].isdigit()):
        return False
    words = WORD_RE.findall(text)
    if not 1 <= len(words) <= MAX_HEADING_WORDS or FLOAT_LABEL_RE.match(text):
        return False
    letters = sum(char.isalpha() for char in text)
    visible = sum(not char.isspace() for char in text)
    return letters * 2 >= visible and any(
        sum(char.isalpha() for char in word) >= 3 for word in words
    )


def _line_spacing(plain: Sequence[_Item], body: tuple[str, float] | None) -> float:
    """The usual distance from one line of body text down to the next."""
    size = body[1] if body else 0.0
    steps = []
    for upper, lower in pairwise(plain):
        a, b = upper.line, lower.line
        if upper.page != lower.page or a.x is None or a.y is None or b.x is None or b.y is None:
            continue
        if abs(a.x - b.x) < 1 and 0 < a.y - b.y < 3 * size:
            steps.append(a.y - b.y)
    return median(steps) if steps else 1.2 * size


def _column_edges(items: Sequence[_Item]) -> dict[int, list[int]]:
    """For each page, the places where lines of body size start."""
    counts: dict[int, Counter[int]] = {}
    for item in items:
        if item.kind in ("plain", "styled") and item.line.x is not None:
            counts.setdefault(item.page, Counter())[round(item.line.x)] += 1
    return {
        page: sorted(x for x, count in starts.items() if count >= MIN_LINES_AT_EDGE)
        for page, starts in counts.items()
    }


def _moved(previous: _Item, item: _Item, spacing: float) -> bool:
    """Whether the line starts a new page or column."""
    if item.page != previous.page:
        return True
    a, b = previous.line.y, item.line.y
    return a is not None and b is not None and b > a + 0.5 * spacing


def _gap(previous: _Item, item: _Item, spacing: float) -> bool:
    a, b = previous.line.y, item.line.y
    return a is not None and b is not None and spacing > 0 and a - b > GAP_RATIO * spacing


def _indented(item: _Item, edges: Sequence[int]) -> bool:
    x = item.line.x
    if x is None:
        return False
    edge = max((edge for edge in edges if edge <= x + 1), default=None)
    return edge is not None and MIN_INDENT <= x - edge <= MAX_INDENT


def _drop_repeated_lines(pages: list[list[Line]]) -> list[list[Line]]:
    """Drop lines that say the same thing at the same height on three pages or more."""
    if len(pages) < MIN_PAGES_FOR_RUNNING_LINES:
        return pages
    seen: dict[str, list[tuple[int, float]]] = {}
    for number, page in enumerate(pages):
        for line in page:
            if line.text and line.y is not None:
                seen.setdefault(_normalise(line.text), []).append((number, line.y))
    heights: dict[str, float] = {}
    for text, places in seen.items():
        middle = median(y for _, y in places)
        on = {number for number, y in places if abs(y - middle) <= SAME_HEIGHT}
        if len(on) >= MIN_PAGES_FOR_RUNNING_LINES:
            heights[text] = middle
    if not heights:
        return pages

    def repeated(line: Line) -> bool:
        middle = heights.get(_normalise(line.text)) if line.text else None
        return middle is not None and line.y is not None and abs(line.y - middle) <= SAME_HEIGHT

    return [[line for line in page if not repeated(line)] for page in pages]


def _drop_running_lines(pages: list[list[Line]]) -> list[list[Line]]:
    if len(pages) < MIN_PAGES_FOR_RUNNING_LINES:
        return pages
    edges = [_edge_indices(page) for page in pages]
    counts: Counter[str] = Counter()
    for page, indices in zip(pages, edges, strict=True):
        counts.update({_normalise(page[i].text) for i in indices})
    running = {line for line, count in counts.items() if count * 2 > len(pages)}
    return [
        [
            line
            for i, line in enumerate(page)
            if not (i in indices and _normalise(line.text) in running)
        ]
        for page, indices in zip(pages, edges, strict=True)
    ]


def _edge_indices(page: list[Line]) -> set[int]:
    """Indices of the first and last non-empty line of a page."""
    filled = [i for i, line in enumerate(page) if line.text]
    return {filled[0], filled[-1]} if filled else set()


def _normalise(line: str) -> str:
    return " ".join(re.sub(r"\d+", "0", line.lower()).split())


def _join_lines(lines: list[str]) -> str:
    text = lines[0]
    for line in lines[1:]:
        if _HYPHEN_END_RE.search(text) and line[:1].islower():
            text = text[:-1] + line
        else:
            text = f"{text} {line}"
    return text
