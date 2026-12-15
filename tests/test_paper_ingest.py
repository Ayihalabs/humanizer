"""SPEC section 9: heading lines, text and Markdown readers, exclusions, sections."""

from __future__ import annotations

from pathlib import Path

import pytest

from aitells.paper import BlockKind, Paper, PaperError, load_paper, paper_from_text
from aitells.paper.build import build_paper
from aitells.paper.headings import heading_level
from aitells.paper.plain import read_markdown

H, P, X = BlockKind.HEADING, BlockKind.PARAGRAPH, BlockKind.EXCLUDED


def _shape(paper: Paper) -> list[tuple[str, str]]:
    return [(block.kind.value, block.text) for block in paper.blocks]


def _markdown(content: str) -> Paper:
    return build_paper("x.md", "markdown", None, read_markdown(content))


# --- 9.3 heading lines ------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "level"),
    [
        ("Introduction", 1),
        ("2 Related Work", 1),
        ("3.1 Data collection", 2),
        ("3.1.2. Annotation", 3),
        ("IV. EXPERIMENTS", 1),
        ("Conclusion:", 1),
        ("RELATED WORK", 1),
        ("  Methods  ", 1),
        ("Results were strong.", 0),
        ("2019 was a good year", 0),
        ("Our Approach", 0),
        ("V. Kumar and I. Chen", 0),
        ("3 experiments were run", 0),
        ("Introduction,", 0),
        ("", 0),
        ("Results\nDiscussion", 0),
        ("1 One two three four five six seven eight nine ten eleven", 1),
        ("1 One two three four five six seven eight nine ten eleven twelve", 0),
    ],
)
def test_heading_level(line: str, level: int) -> None:
    assert heading_level(line) == level


# --- 9.4 text ---------------------------------------------------------------


def test_text_blocks() -> None:
    paper = paper_from_text("Abstract\n\nFirst line\nsecond line.\n\n\n2 Method\n\nWe did it.")
    assert _shape(paper) == [
        ("heading", "Abstract"),
        ("paragraph", "First line\nsecond line."),
        ("heading", "2 Method"),
        ("paragraph", "We did it."),
    ]


def test_text_heading_must_be_a_single_line() -> None:
    paper = paper_from_text("Results\nwere mixed")
    assert _shape(paper) == [("paragraph", "Results\nwere mixed")]


def test_text_line_endings_are_normalised() -> None:
    paper = paper_from_text("One.\r\n\r\nTwo\rthree.")
    assert _shape(paper) == [("paragraph", "One."), ("paragraph", "Two\nthree.")]


def test_text_keeps_markdown_syntax_for_the_signals() -> None:
    paper = paper_from_text("## Results\n\nBody text here.")
    assert _shape(paper)[0] == ("paragraph", "## Results")


# --- 9.5 Markdown -----------------------------------------------------------


def test_markdown_headings_and_paragraphs() -> None:
    paper = _markdown("# Title\n\nFirst\nsecond.\n## Sub ##\nBody.\n\n###### Deep\n")
    assert _shape(paper) == [
        ("heading", "Title"),
        ("paragraph", "First\nsecond."),
        ("heading", "Sub"),
        ("paragraph", "Body."),
        ("heading", "Deep"),
    ]
    assert [b.level for b in paper.blocks if b.kind is H] == [1, 2, 6]


@pytest.mark.parametrize("line", ["#hashtag", "####### seven", "    # indented four"])
def test_markdown_lines_that_are_not_headings(line: str) -> None:
    assert [b.kind for b in read_markdown(line)] == [P]


def test_markdown_fenced_code_is_excluded() -> None:
    paper = _markdown("Before.\n\n```python\nx = 1\n\ny = 2\n```\nAfter.")
    assert [(b.kind, b.reason) for b in paper.blocks] == [(P, ""), (X, "code"), (P, "")]
    assert paper.blocks[1].text == "```python\nx = 1\n\ny = 2\n```"


def test_markdown_fence_needs_the_same_character_to_close() -> None:
    blocks = read_markdown("~~~\ncode\n```\nstill code\n~~~\nprose")
    assert [(b.kind, b.reason) for b in blocks] == [(X, "code"), (P, "")]


def test_markdown_unclosed_fence_runs_to_the_end() -> None:
    blocks = read_markdown("Intro.\n```\nnever closed")
    assert [(b.kind, b.reason) for b in blocks] == [(P, ""), (X, "code")]


def test_markdown_table_is_excluded() -> None:
    paper = _markdown("Text.\n\n| A | B |\n|---|---|\n| one | two |\n\nMore | text.")
    assert [(b.kind, b.reason) for b in paper.blocks] == [(P, ""), (X, "table"), (P, "")]


# --- 9.8 exclusions ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind", "reason"),
    [
        ("Figure 2: Accuracy by model.", X, "caption"),
        ("Fig. 3. The pipeline.", X, "caption"),
        ("TABLE 4: Hyperparameters.", X, "caption"),
        ("Table 1 shows the results.", P, ""),
        ("Figures 1 and 2 agree.", P, ""),
        ("x = (a + b) / 2 * 3.5", X, "non-prose"),
        ("12.5 13.1 9.8 (n = 40)", X, "non-prose"),
        ("I hope this helps!", P, ""),
        ("Costs fell by 12% in 2023.", P, ""),
    ],
)
def test_paragraph_exclusions(text: str, kind: BlockKind, reason: str) -> None:
    (block,) = paper_from_text(text).blocks
    assert (block.kind, block.reason) == (kind, reason)


def test_references_zone() -> None:
    paper = _markdown(
        "## Discussion\n\nProse here.\n\n"
        "## References\n\n[1] Smith, J. (2020). A paper.\n\n"
        "### Further reading\n\nJones, K. Another paper.\n\n"
        "## Appendix\n\nProse again."
    )
    assert [(b.kind, b.reason) for b in paper.blocks] == [
        (H, ""),
        (P, ""),
        (H, ""),
        (X, "references"),
        (H, ""),
        (X, "references"),
        (H, ""),
        (P, ""),
    ]


@pytest.mark.parametrize(
    "title", ["7. References", "Bibliography:", "VII. REFERENCES", "works cited"]
)
def test_references_heading_variants(title: str) -> None:
    paper = paper_from_text(f"{title}\n\nSmith, J. A paper about things.")
    assert paper.blocks[0].kind is H
    assert paper.blocks[1].reason == "references"


def test_references_wins_over_caption() -> None:
    paper = paper_from_text("References\n\nTable 1: is not a caption here.")
    assert paper.blocks[1].reason == "references"


# --- 9.2, 9.9, 9.10 ---------------------------------------------------------


def test_blocks_without_words_are_dropped() -> None:
    paper = paper_from_text("Real text.\n\n* * *\n\n---\n\nMore text.")
    assert _shape(paper) == [("paragraph", "Real text."), ("paragraph", "More text.")]
    assert [b.index for b in paper.blocks] == [0, 1]


def test_analysed_text_and_spans() -> None:
    paper = _markdown(
        "Front matter.\n\n# One\n\nAlpha beta.\n\nFigure 1: A caption.\n\nGamma.\n\n# Two\n\nDelta."
    )
    paragraphs = [b for b in paper.blocks if b.kind is P]
    assert paper.text == "Front matter.\n\nAlpha beta.\n\nGamma.\n\nDelta."
    for block in paragraphs:
        assert block.start is not None and block.end is not None
        assert paper.text[block.start : block.end] == block.text
    for block in paper.blocks:
        if block.kind is not P:
            assert block.start is None and block.end is None


def test_sections() -> None:
    paper = _markdown("Front.\n\n# One\n\nA.\n\n## One point one\n\nB.\n\n# Two")
    assert [(s.title, s.level, s.first_block, s.end_block) for s in paper.sections] == [
        ("", 0, 0, 1),
        ("One", 1, 1, 3),
        ("One point one", 2, 3, 5),
        ("Two", 1, 5, 6),
    ]
    assert [b.section for b in paper.blocks] == [0, 1, 1, 2, 2, 3]


def test_empty_paper() -> None:
    paper = paper_from_text("  \n\n ")
    assert paper.blocks == () and paper.sections == () and paper.text == ""


# --- 9.1 loading ------------------------------------------------------------


def test_load_by_extension(tmp_path: Path) -> None:
    for name, fmt in [("a.txt", "text"), ("b.MD", "markdown"), ("c.markdown", "markdown")]:
        path = tmp_path / name
        path.write_text("# Title\n\nBody text.", encoding="utf-8")
        paper = load_paper(path)
        assert (paper.name, paper.format, paper.pages) == (name, fmt, None)


def test_load_ignores_a_byte_order_mark(tmp_path: Path) -> None:
    path = tmp_path / "bom.txt"
    path.write_bytes(b"\xef\xbb\xbfIntroduction\n\nBody.")
    assert load_paper(path).blocks[0].text == "Introduction"


def test_load_rejects_unknown_extensions(tmp_path: Path) -> None:
    path = tmp_path / "paper.rtf"
    path.write_text("text", encoding="utf-8")
    with pytest.raises(PaperError, match="unsupported file type"):
        load_paper(path)


def test_load_rejects_text_that_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "latin1.txt"
    path.write_bytes(b"caf\xe9")
    with pytest.raises(PaperError, match="not UTF-8"):
        load_paper(path)


def test_load_missing_file_is_an_os_error(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        load_paper(tmp_path / "missing.txt")
