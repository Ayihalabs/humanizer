"""Load a paper from a file, choosing the reader by extension (SPEC section 9.1)."""

from __future__ import annotations

from pathlib import Path

from aitells.paper.build import build_paper
from aitells.paper.docx import read_docx
from aitells.paper.labels import Labeller, relabel
from aitells.paper.model import Paper, PaperError
from aitells.paper.pdf import read_pdf
from aitells.paper.plain import read_markdown, read_text

FORMATS = {
    ".txt": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".docx": "docx",
    ".pdf": "pdf",
}


def load_paper(
    path: Path | str, *, reader: Labeller | None = None, reader_cache: Path | None = None
) -> Paper:
    """Read the paper at ``path``.

    With a ``reader``, that model is asked what each block of a PDF is (SPEC
    section 9.11); ``reader_cache`` is a folder that keeps its answers. A
    reader is not asked about a file of another format.

    Raises ``PaperError`` if the file type is unsupported or the file is not
    valid for its type, ``OSError`` if it cannot be opened, and ``ValueError``
    if the reader cannot be asked.
    """
    path = Path(path)
    fmt = FORMATS.get(path.suffix.lower())
    if fmt is None:
        supported = ", ".join(sorted(FORMATS))
        raise PaperError(f"unsupported file type {path.suffix!r}; expected one of {supported}")
    pages: int | None = None
    helped = None
    if fmt == "docx":
        raw = read_docx(path)
    elif fmt == "pdf":
        raw, pages = read_pdf(path)
        if reader is not None:
            raw, helped = relabel(raw, reader, reader_cache)
    else:
        try:
            content = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as error:
            raise PaperError(f"{path.name} is not UTF-8 text") from error
        raw = read_markdown(content) if fmt == "markdown" else read_text(content)
    return build_paper(path.name, fmt, pages, raw, helped)


def paper_from_text(text: str, name: str = "<text>") -> Paper:
    """Treat a string as a plain-text paper."""
    return build_paper(name, "text", None, read_text(text))
