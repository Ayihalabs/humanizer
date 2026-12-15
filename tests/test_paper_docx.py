"""SPEC section 9.6: Word files."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from aitells.paper import BlockKind, PaperError, load_paper
from builders import (
    docx_document,
    docx_paragraph,
    docx_run,
    docx_table,
    write_docx,
    write_docx_raw,
)

H, P, X = BlockKind.HEADING, BlockKind.PARAGRAPH, BlockKind.EXCLUDED


def test_headings_paragraphs_and_tables(tmp_path: Path) -> None:
    body = (
        docx_paragraph("A Study of Things", "Title")
        + docx_paragraph("Introduction", "Heading1")
        + docx_paragraph("We studied things carefully.")
        + docx_paragraph("Data", "heading 2")
        + docx_table([["Group", "Count"], ["A", "12"]])
        + docx_paragraph("3 Results")
        + docx_paragraph("Things were found.")
        + docx_paragraph("")
    )
    paper = load_paper(write_docx(tmp_path / "paper.docx", body))
    assert (paper.format, paper.pages) == ("docx", None)
    assert [(b.kind, b.level, b.text) for b in paper.blocks] == [
        (H, 1, "A Study of Things"),
        (H, 1, "Introduction"),
        (P, 0, "We studied things carefully."),
        (H, 2, "Data"),
        (X, 0, "Group\nCount\nA\n12"),
        (H, 1, "3 Results"),
        (P, 0, "Things were found."),
    ]
    assert paper.blocks[4].reason == "table"
    assert paper.text == "We studied things carefully.\n\nThings were found."


def test_runs_tabs_and_breaks(tmp_path: Path) -> None:
    body = (
        "<w:p>"
        + docx_run("One")
        + "<w:r><w:tab/></w:r>"
        + docx_run("two")
        + "<w:r><w:br/></w:r>"
        + docx_run("three.")
        + "</w:p>"
    )
    paper = load_paper(write_docx(tmp_path / "p.docx", body))
    assert [b.text for b in paper.blocks] == ["One two three."]


def test_tracked_changes(tmp_path: Path) -> None:
    body = (
        "<w:p>"
        + docx_run("Kept ")
        + "<w:del><w:r><w:delText>deleted </w:delText></w:r></w:del>"
        + f"<w:ins>{docx_run('inserted ')}</w:ins>"
        + f"<w:moveFrom>{docx_run('moved away ')}</w:moveFrom>"
        + docx_run("text.")
        + "</w:p>"
    )
    paper = load_paper(write_docx(tmp_path / "p.docx", body))
    assert [b.text for b in paper.blocks] == ["Kept inserted text."]


def test_text_boxes_are_not_read(tmp_path: Path) -> None:
    box = docx_paragraph("Text inside a box.")
    body = (
        "<w:p>"
        + docx_run("Body text.")
        + f"<w:r><mc:AlternateContent><mc:Choice>{box}</mc:Choice>"
        + f"<mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r>"
        + f"<w:r><w:drawing>{box}</w:drawing></w:r>"
        + "</w:p>"
    )
    paper = load_paper(write_docx(tmp_path / "p.docx", body))
    assert [b.text for b in paper.blocks] == ["Body text."]


def test_structured_document_tags_are_transparent(tmp_path: Path) -> None:
    body = (
        f"<w:sdt><w:sdtContent>{docx_paragraph('Inside a content control.')}</w:sdtContent></w:sdt>"
        + docx_paragraph("Outside.")
    )
    paper = load_paper(write_docx(tmp_path / "p.docx", body))
    assert [b.text for b in paper.blocks] == ["Inside a content control.", "Outside."]


def test_markup_in_text_is_text(tmp_path: Path) -> None:
    paper = load_paper(write_docx(tmp_path / "p.docx", docx_paragraph("a < b & c > d holds.")))
    assert [b.text for b in paper.blocks] == ["a < b & c > d holds."]


def test_not_a_zip(tmp_path: Path) -> None:
    path = tmp_path / "fake.docx"
    path.write_text("plain text", encoding="utf-8")
    with pytest.raises(PaperError, match="not a Word"):
        load_paper(path)


def test_zip_without_a_document(tmp_path: Path) -> None:
    path = tmp_path / "empty.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("other.xml", "<x/>")
    with pytest.raises(PaperError, match="not a Word"):
        load_paper(path)


def test_document_type_declarations_are_refused(tmp_path: Path) -> None:
    xml = docx_document(docx_paragraph("Text &e;")).replace(
        "<w:document", '<!DOCTYPE d [<!ENTITY e "boom">]><w:document', 1
    )
    path = write_docx_raw(tmp_path / "dtd.docx", xml.encode("utf-8"))
    with pytest.raises(PaperError, match="document type"):
        load_paper(path)


def test_invalid_xml(tmp_path: Path) -> None:
    path = write_docx_raw(tmp_path / "bad.docx", b"<w:document><unclosed>")
    with pytest.raises(PaperError, match="invalid document XML"):
        load_paper(path)


def test_document_without_a_body(tmp_path: Path) -> None:
    xml = docx_document("").replace("w:body", "w:other")
    path = write_docx_raw(tmp_path / "nobody.docx", xml.encode("utf-8"))
    with pytest.raises(PaperError, match="no document body"):
        load_paper(path)
