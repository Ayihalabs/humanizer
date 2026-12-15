"""Reader for Word .docx files, standard library only (SPEC section 9.6)."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from aitells.paper.headings import heading_level
from aitells.paper.model import BlockKind, PaperError, RawBlock

MAX_DOCUMENT_XML_BYTES = 50 * 1024 * 1024
_DOCUMENT_PART = "word/document.xml"

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_SPACE_TAGS = {f"{_W}tab", f"{_W}br", f"{_W}cr"}
# Subtrees whose text is not current body prose: drawings, text boxes, embedded
# objects, and text that change tracking has deleted or moved away.
_SKIPPED_TAGS = {
    f"{_W}drawing",
    f"{_W}pict",
    f"{_W}object",
    f"{_MC}AlternateContent",
    f"{_W}del",
    f"{_W}moveFrom",
}
_HEADING_STYLE_RE = re.compile(r"heading ?([1-6])", re.IGNORECASE)


def read_docx(path: Path) -> list[RawBlock]:
    root = _parse(_read_document_xml(path), path)
    body = root.find(f"{_W}body")
    if body is None:
        raise PaperError(f"{path.name}: no document body")
    blocks: list[RawBlock] = []
    _read_container(body, blocks)
    return blocks


def _read_document_xml(path: Path) -> bytes:
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo(_DOCUMENT_PART)
            if info.file_size > MAX_DOCUMENT_XML_BYTES:
                raise PaperError(f"{path.name}: document is too large to read")
            return archive.read(info)
    except (zipfile.BadZipFile, KeyError) as error:
        raise PaperError(f"{path.name} is not a Word .docx file") from error


def _parse(data: bytes, path: Path) -> ElementTree.Element:
    # Word never writes a DTD. Refusing one rules out entity-expansion attacks.
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise PaperError(f"{path.name}: document type declarations are not allowed")
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise PaperError(f"{path.name}: invalid document XML") from error


def _read_container(container: ElementTree.Element, blocks: list[RawBlock]) -> None:
    for child in container:
        if child.tag == f"{_W}p":
            blocks.append(_paragraph_block(child))
        elif child.tag == f"{_W}tbl":
            cells = [_text(p).strip() for p in child.iter(f"{_W}p")]
            text = "\n".join(cell for cell in cells if cell)
            blocks.append(RawBlock(BlockKind.EXCLUDED, text, reason="table"))
        elif child.tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                _read_container(content, blocks)


def _paragraph_block(paragraph: ElementTree.Element) -> RawBlock:
    text = _text(paragraph)
    level = _style_level(paragraph) or heading_level(text)
    if level:
        return RawBlock(BlockKind.HEADING, text, level)
    return RawBlock(BlockKind.PARAGRAPH, text)


def _style_level(paragraph: ElementTree.Element) -> int:
    style = paragraph.find(f"{_W}pPr/{_W}pStyle")
    if style is None:
        return 0
    name = style.get(f"{_W}val", "")
    if name.lower() == "title":
        return 1
    match = _HEADING_STYLE_RE.fullmatch(name)
    return int(match.group(1)) if match else 0


def _text(element: ElementTree.Element) -> str:
    parts: list[str] = []
    _collect_text(element, parts)
    return "".join(parts)


def _collect_text(element: ElementTree.Element, parts: list[str]) -> None:
    for child in element:
        if child.tag in _SKIPPED_TAGS:
            continue
        if child.tag == f"{_W}t":
            parts.append(child.text or "")
        elif child.tag in _SPACE_TAGS:
            parts.append(" ")
        else:
            _collect_text(child, parts)
