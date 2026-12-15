"""SPEC section 9.7: PDF files.

Most tests feed page lines straight to ``blocks_from_pages``, which needs no
PDF library. The last few read real PDF bytes and need pypdf.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from aitells.paper import BlockKind, PaperError, load_paper
from aitells.paper.build import build_paper
from aitells.paper.pdf import (
    UNREADABLE,
    Line,
    blocks_from_lines,
    blocks_from_pages,
    extract_pages,
    mark_unreadable,
    unnamed_glyphs,
)
from builders import make_pdf, make_typeset_pdf

H, P, X = BlockKind.HEADING, BlockKind.PARAGRAPH, BlockKind.EXCLUDED

FULL_A = "This is the first line of a paragraph that runs to the full width"
FULL_B = "of the column and then continues onto a second line of text that"
FULL_C = "A second paragraph starts on this line and also runs to the edge"


def _shape(pages: list[list[str]]) -> list[tuple[BlockKind, str, int | None]]:
    return [(b.kind, b.text, b.page) for b in blocks_from_pages(pages)]


def test_lines_become_paragraphs() -> None:
    page = ["1 Introduction", FULL_A, FULL_B, "ends here.", FULL_C, "before it stops short."]
    assert _shape([page]) == [
        (H, "1 Introduction", 1),
        (P, f"{FULL_A} {FULL_B} ends here.", 1),
        (P, f"{FULL_C} before it stops short.", 1),
    ]


def test_a_full_width_line_does_not_end_a_paragraph() -> None:
    full_sentence = "This line is a complete sentence that happens to fill the column."
    page = [full_sentence, FULL_B, "ends here."]
    assert _shape([page]) == [(P, f"{full_sentence} {FULL_B} ends here.", 1)]


def test_blank_lines_end_paragraphs() -> None:
    assert _shape([["First block without a terminator", "", "  ", "Second block"]]) == [
        (P, "First block without a terminator", 1),
        (P, "Second block", 1),
    ]


def test_heading_levels() -> None:
    blocks = blocks_from_pages([["2 Method", "2.1 Data", "Some text follows the heading"]])
    assert [(b.kind, b.level) for b in blocks] == [(H, 1), (H, 2), (P, 0)]


def test_hyphenated_line_ends_are_joined() -> None:
    page = ["The experi-", "ment used a well-", "known design by Smith-", "Jones and others"]
    assert _shape([page]) == [
        (P, "The experiment used a wellknown design by Smith- Jones and others", 1)
    ]


def test_ligatures_and_soft_hyphens_are_cleaned() -> None:
    page = [f"The {chr(0xFB01)}rst e{chr(0xFB03)}cient work{chr(0xFB02)}ow was di{chr(0x00AD)}cult"]
    assert _shape([page]) == [(P, "The first efficient workflow was dicult", 1)]


@pytest.mark.parametrize("line", ["7", "1234", "- 7 -", "– 12 –", "Page 3", "page 3 of 10"])
def test_page_number_lines_are_dropped(line: str) -> None:
    assert _shape([["Some text on the page", line]]) == [(P, "Some text on the page", 1)]


def test_other_numeric_lines_are_kept() -> None:
    assert [b.text for b in blocks_from_pages([["12345", "Page three"]])] == ["12345 Page three"]


def test_running_headers_and_footers_are_dropped() -> None:
    pages = [
        ["Journal of Example Studies 12", f"Body of page {n} continues", "Draft of 3 May 2024"]
        for n in ("one", "two", "three")
    ]
    pages[1][0] = "Journal of Example Studies 13"
    assert [b.text for b in blocks_from_pages(pages)] == [
        "Body of page one continues Body of page two continues Body of page three continues"
    ]


def test_running_lines_need_three_pages() -> None:
    pages = [["Running title", "Body one"], ["Running title", "Body two"]]
    assert [b.text for b in blocks_from_pages(pages)] == [
        "Running title Body one Running title Body two"
    ]


def test_running_lines_need_more_than_half_the_pages() -> None:
    pages = [
        ["Shared title", "Alpha text"],
        ["Shared title", "Beta text"],
        ["Other one", "Gamma text"],
        ["Other two", "Delta text"],
    ]
    text = blocks_from_pages(pages)[0].text
    assert text.count("Shared title") == 2


def test_a_paragraph_continues_across_a_page_break() -> None:
    pages = [
        [FULL_A, "the sentence runs on without a terminator and"],
        ["finishes on the next page."],
    ]
    assert _shape(pages) == [
        (P, f"{FULL_A} the sentence runs on without a terminator and finishes on the next page.", 1)
    ]


def test_a_finished_sentence_ends_the_paragraph_at_a_page_break() -> None:
    full_sentence = "This line is a complete sentence that happens to fill the column."
    pages = [[FULL_A, full_sentence], [FULL_C, FULL_B]]
    assert _shape(pages) == [
        (P, f"{FULL_A} {full_sentence}", 1),
        (P, f"{FULL_C} {FULL_B}", 2),
    ]


def test_no_lines() -> None:
    assert blocks_from_pages([]) == []
    assert blocks_from_pages([[], [""]]) == []


# --- lines with a position and a type ----------------------------------------
#
# The body type is Regular at 10 points, the line spacing 12 points, and the
# column starts 72 points from the left edge.

LEFT, TOP, STEP = 72.0, 700.0, 12.0


def body(text: str, y: float, x: float = LEFT) -> Line:
    return Line(text, x, y, "Regular", 10.0)


def bold(text: str, y: float, size: float = 10.0) -> Line:
    return Line(text, LEFT, y, "Bold", size)


def small(text: str, y: float, font: str = "Regular") -> Line:
    return Line(text, LEFT, y, font, 8.0)


def column(texts: list[str], top: float = TOP) -> list[Line]:
    """Lines of body text, one below the other."""
    return [body(text, top - STEP * index) for index, text in enumerate(texts)]


def shape(pages: list[list[Line]]) -> list[tuple[BlockKind, str]]:
    return [(b.kind, b.text) for b in blocks_from_lines(pages)]


def reasons(pages: list[list[Line]]) -> list[tuple[str, str]]:
    return [(b.reason or b.kind.value, b.text) for b in blocks_from_lines(pages)]


TEXT = [FULL_A, FULL_B, "ends here."]
PARAGRAPH = f"{FULL_A} {FULL_B} ends here."


def test_a_line_set_apart_before_body_text_is_a_heading() -> None:
    page = [bold("Study population", 724), *column(TEXT)]
    assert shape([page]) == [(H, "Study population"), (P, PARAGRAPH)]


def test_a_line_in_the_body_type_is_not_set_apart() -> None:
    page = [body("Study population", TOP + STEP), *column(TEXT)]
    assert shape([page]) == [(P, f"Study population {PARAGRAPH}")]


def test_wording_makes_no_heading_in_a_typeset_document() -> None:
    page = [bold("Methods", 724), body("2 Department of Physics", TOP + STEP), *column(TEXT)]
    assert shape([page]) == [(H, "Methods"), (P, f"2 Department of Physics {PARAGRAPH}")]


def test_a_known_title_is_a_heading_in_any_type() -> None:
    page = [bold("Methods", 736), *column(TEXT, top=724), body("References", 676)]
    assert shape([page]) == [(H, "Methods"), (P, PARAGRAPH), (H, "References")]


def test_small_lines_among_small_lines_are_not_headings() -> None:
    page = [bold("Methods", 736), *column(TEXT, top=724), small("Age 45 12", 676)]
    page.append(small("Sex 40 17", 666))
    assert reasons([page])[2:] == [("small-print", "Age 45 12 Sex 40 17")]


def test_a_small_line_set_apart_before_body_text_is_a_heading() -> None:
    page = [small("Data sources", 724, font="Bold"), *column(TEXT)]
    assert shape([page]) == [(H, "Data sources"), (P, PARAGRAPH)]


@pytest.mark.parametrize(
    "line",
    [
        "We thank the reviewers.",  # ends with a period
        "Figure 2",  # starts like a float label
        "and so on",  # does not start with an uppercase letter or a digit
        "P 0.05 0.01 0.20 12",  # fewer than half of its characters are letters
        "A B",  # no word of three letters
        "One two three four five six seven eight nine ten eleven twelve thirteen",
    ],
)
def test_lines_that_are_not_set_apart(line: str) -> None:
    page = [bold(line, TOP + STEP), *column(TEXT)]
    assert all(kind is P for kind, _ in shape([page]))


def test_a_large_line_before_small_print_is_display() -> None:
    page = [bold("A Study of Sleep", 760, size=16.0), small("ana.ruiz@example.org.", 740)]
    page += [bold("Methods", 724), *column(TEXT)]
    assert reasons([page])[:2] == [
        ("display", "A Study of Sleep"),
        ("small-print", "ana.ruiz@example.org."),
    ]


def test_a_heading_before_a_heading_is_a_heading() -> None:
    page = [bold("Methods", 740, size=12.0), bold("Study population", 724), *column(TEXT)]
    blocks = blocks_from_lines([page])
    assert [(b.kind, b.text, b.level) for b in blocks[:2]] == [
        (H, "Methods", 1),
        (H, "Study population", 2),
    ]


def test_levels_follow_the_size_of_the_type() -> None:
    page = [bold("Study population", 760), *column(TEXT, top=748)]
    page += [bold("Results", 700, size=12.0), *column(TEXT, top=688)]
    assert [(b.text, b.level) for b in blocks_from_lines([page]) if b.kind is H] == [
        ("Study population", 2),
        ("Results", 1),
    ]


def test_a_title_on_two_lines_is_one_heading() -> None:
    page = [bold("Effects of sleep on recall", 736), bold("In older adults", 724), *column(TEXT)]
    assert shape([page])[0] == (H, "Effects of sleep on recall In older adults")


def test_an_indented_line_starts_a_paragraph() -> None:
    lines = column([FULL_A, FULL_B, FULL_C, FULL_A, FULL_B])
    lines[2] = body(FULL_C, lines[2].y or 0, x=LEFT + 12)
    assert shape([lines]) == [(P, f"{FULL_A} {FULL_B}"), (P, f"{FULL_C} {FULL_A} {FULL_B}")]


def test_a_gap_starts_a_paragraph() -> None:
    upper = column([FULL_A, FULL_B])
    lower = column([FULL_C, FULL_A, FULL_B], top=TOP - STEP - 30)
    assert shape([upper + lower]) == [(P, f"{FULL_A} {FULL_B}"), (P, f"{FULL_C} {FULL_A} {FULL_B}")]


def test_a_paragraph_continues_in_the_next_column() -> None:
    left = column([FULL_A, FULL_B, FULL_C, "found the"])
    right = [body("answer to it there.", TOP, x=320)]
    assert shape([left + right]) == [
        (P, f"{FULL_A} {FULL_B} {FULL_C} found the answer to it there.")
    ]


def test_a_finished_sentence_ends_the_paragraph_at_a_new_column() -> None:
    left = column([FULL_A, FULL_B, FULL_C, FULL_A.replace("width", "found.")])
    right = [body(FULL_C, TOP, x=320), body(FULL_B, TOP - STEP, x=320)]
    assert [kind for kind, _ in shape([left + right])] == [P, P]


NAMES = ["Alpha", "Bravo", "Charlie"]


def page_about(name: str, note: Line) -> list[Line]:
    """A page of its own body text, with a note between two paragraphs."""
    first = f"{name} is what the whole of this page is about, from its first line"
    last = f"to its last line, which says once more that it is about {name}"
    return [body(first, TOP), body(FULL_B, TOP - STEP), note, body(last, 640)]


def test_lines_repeated_at_one_height_are_dropped() -> None:
    pages = [
        page_about(name, small(f"Journal of Sleep 12 ({n})", 660)) for n, name in enumerate(NAMES)
    ]
    assert all("Journal" not in text for _, text in shape(pages))


def test_lines_repeated_on_two_pages_are_kept() -> None:
    pages = [
        page_about(name, small(f"Journal of Sleep 12 ({n})", 660)) for n, name in enumerate(NAMES)
    ]
    pages[2] = page_about("Charlie", small("Another note", 660))
    assert sum("Journal" in text for _, text in shape(pages)) == 2


def test_lines_repeated_at_other_heights_are_kept() -> None:
    pages = [
        page_about(name, small("Journal of Sleep", 670 - 8 * n)) for n, name in enumerate(NAMES)
    ]
    assert sum("Journal" in text for _, text in shape(pages)) == 3


def test_small_print_under_references_and_captions() -> None:
    page = [bold("Methods", 736), *column(TEXT, top=724)]
    page += [small("Table 2 Characteristics of the sample", 670)]
    page += [small("Correspondence: a.ruiz@example.org", 640)]
    page += [bold("References", 600), small("1. Smith J. A paper. 2020.", 588)]
    paper = build_paper("p.pdf", "pdf", 1, blocks_from_lines([page]))
    assert [(b.kind, b.reason) for b in paper.blocks] == [
        (H, ""),
        (P, ""),
        (X, "caption"),
        (X, "small-print"),
        (H, ""),
        (X, "references"),
    ]


def test_display_keeps_its_reason() -> None:
    page = [bold("A Study of Sleep", 760, size=16.0), small("ana.ruiz@example.org.", 740)]
    paper = build_paper("p.pdf", "pdf", 1, blocks_from_lines([page + column(TEXT)]))
    assert [(b.kind, b.reason) for b in paper.blocks[:2]] == [(X, "display"), (X, "small-print")]


def test_a_small_line_before_a_larger_heading_is_not_a_heading() -> None:
    page = [*column(TEXT), small("Correspondence: a.ruiz@example.org", 650)]
    page += [bold("Methods", 630), *column(TEXT, top=618)]
    assert reasons([page])[1:3] == [
        ("small-print", "Correspondence: a.ruiz@example.org"),
        ("heading", "Methods"),
    ]


def test_lines_without_a_type_are_plain() -> None:
    page = [Line("1 Introduction"), Line(FULL_A), Line("ends here.")]
    assert shape([page]) == [(H, "1 Introduction"), (P, f"{FULL_A} ends here.")]


# --- real PDF bytes ---------------------------------------------------------


def test_load_pdf(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    pages = [
        ["1 Introduction", FULL_A, FULL_B, "ends here.", "1"],
        ["2 Method", "We delve into the data (n = 40).", "2"],
        ["References", "[1] Smith, J. (2020). A paper about things.", "3"],
    ]
    path = tmp_path / "paper.pdf"
    path.write_bytes(make_pdf(pages))
    paper = load_paper(path)
    assert (paper.format, paper.pages) == ("pdf", 3)
    assert [(b.kind.value, b.text, b.page) for b in paper.blocks] == [
        ("heading", "1 Introduction", 1),
        ("paragraph", f"{FULL_A} {FULL_B} ends here.", 1),
        ("heading", "2 Method", 2),
        ("paragraph", "We delve into the data (n = 40).", 2),
        ("heading", "References", 3),
        ("excluded", "[1] Smith, J. (2020). A paper about things.", 3),
    ]


def test_pdf_without_text_is_refused(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    path = tmp_path / "scan.pdf"
    path.write_bytes(make_pdf([[], []]))
    with pytest.raises(PaperError, match="no extractable text"):
        load_paper(path)


def test_file_that_is_not_a_pdf_is_refused(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    path = tmp_path / "fake.pdf"
    path.write_text("this is not a PDF", encoding="utf-8")
    with pytest.raises(PaperError, match="cannot read"):
        load_paper(path)


def test_missing_pypdf_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real_import = builtins.__import__

    def fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "pypdf":
            raise ImportError("No module named 'pypdf'")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", fake_import)
    path = tmp_path / "paper.pdf"
    path.write_bytes(make_pdf([["Some text"]]))
    with pytest.raises(PaperError, match="pypdf"):
        load_paper(path)


def test_positions_and_types_are_read_from_a_pdf(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    lines = [
        ("Study population", "bold", 12.0, 72.0, 700.0),
        ("We asked forty people about their sleep and", "regular", 10.0, 72.0, 684.0),
        ("wrote down what they said.", "regular", 10.0, 72.0, 672.0),
        ("Age 45 12", "regular", 8.0, 90.5, 640.0),
    ]
    path = tmp_path / "typeset.pdf"
    path.write_bytes(make_typeset_pdf([lines]))
    assert extract_pages(path) == [
        [
            Line("Study population", 72.0, 700.0, "Helvetica-Bold", 12.0),
            Line("We asked forty people about their sleep and", 72.0, 684.0, "Helvetica", 10.0),
            Line("wrote down what they said.", 72.0, 672.0, "Helvetica", 10.0),
            Line("Age 45 12", 90.5, 640.0, "Helvetica", 8.0),
        ]
    ]
    paper = load_paper(path)
    assert [(b.kind.value, b.reason, b.text) for b in paper.blocks] == [
        ("heading", "", "Study population"),
        ("paragraph", "", "We asked forty people about their sleep and wrote down what they said."),
        ("excluded", "small-print", "Age 45 12"),
    ]


def test_a_pdf_is_read_without_fonttools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("pypdf")
    path = tmp_path / "paper.pdf"
    path.write_bytes(make_pdf([["1 Introduction", FULL_A, "ends here."]]))
    with_it = [(b.kind, b.text) for b in load_paper(path).blocks]
    monkeypatch.setitem(sys.modules, "fontTools", None)  # importing it now fails
    assert [(b.kind, b.text) for b in load_paper(path).blocks] == with_it
    assert with_it == [(H, "1 Introduction"), (P, f"{FULL_A} ends here.")]


# --- letters that could not be read -------------------------------------------


def knows(name: str) -> str | None:
    """Stands in for the PDF library: which character a glyph name is."""
    return {"/a": "a", "/alpha": "α"}.get(name)


@pytest.mark.parametrize(
    ("text", "names", "result"),
    [
        ("G/g302 subunits", ["/g302"], "G� subunits"),
        ("G/g30212 and G/g3", ["/g3", "/g302"], "G�12 and G�"),
        ("/C16/C17", ["/C16", "/C17"], "��"),
        ("see /g302", [], "see /g302"),
    ],
)
def test_names_without_a_character_are_replaced(text: str, names: list[str], result: str) -> None:
    assert UNREADABLE == "�"
    assert mark_unreadable(text, names) == result


def test_which_names_of_a_font_have_no_character() -> None:
    font = {"/Encoding": {"/Differences": [65, "/g302", "/a", 90, "/alpha", "/g3"]}}
    assert unnamed_glyphs(font, knows) == ["/g3", "/g302"]
    assert mark_unreadable("n/a", unnamed_glyphs(font, knows)) == "n/a"
    others: list[object] = [{}, {"/Encoding": "/WinAnsiEncoding"}, {"/Encoding": {}}, None]
    for other in others:
        assert unnamed_glyphs(other, knows) == []


def test_unreadable_letters_are_marked_in_a_pdf(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    lines = [
        ("The GA subunits and GA12, with B.", "odd", 10.0, 72.0, 700.0),
        ("See n/a and /g302 here.", "regular", 10.0, 72.0, 688.0),
    ]
    path = tmp_path / "odd.pdf"
    path.write_bytes(make_typeset_pdf([lines]))
    assert [line.text for line in extract_pages(path)[0]] == [
        "The G� subunits and G�12, with α.",
        "See n/a and /g302 here.",
    ]
    assert "G� subunits" in load_paper(path).text
