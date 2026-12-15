"""SPEC section 9.11: a model's labels for the blocks of a PDF, with a scripted model."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from aitells.paper import BlockKind, analyze_paper, load_paper, render_html
from aitells.paper.build import build_paper
from aitells.paper.labels import (
    BATCH,
    LABELS,
    REASONS,
    LabellerDeclined,
    LabellerError,
    apply,
    excerpt,
    parse,
    question,
    relabel,
)
from aitells.paper.model import Help, RawBlock
from aitells.paper.report import reader_line, render_text
from builders import make_typeset_pdf

H, P, X = BlockKind.HEADING, BlockKind.PARAGRAPH, BlockKind.EXCLUDED
SPEC = Path(__file__).parent.parent / "docs" / "SPEC.md"
NOT_PROSE = ["caption", "table", "formula", "reference", "front", "other"]
LONG = "We asked forty people about their sleep and wrote down what each of them said."


def head(text: str) -> RawBlock:
    return RawBlock(H, text, 1, page=1)


def para(text: str = LONG) -> RawBlock:
    return RawBlock(P, text, page=1)


def small(text: str = LONG) -> RawBlock:
    return RawBlock(X, text, page=1, reason="small-print")


def display(text: str = LONG) -> RawBlock:
    return RawBlock(X, text, page=1, reason="display")


def says(labels: dict[int, str]) -> str:
    return json.dumps({"labels": {str(number): label for number, label in labels.items()}})


class Scripted:
    """A labeller that answers from a list and keeps what it was asked."""

    def __init__(self, answers: Sequence[str | Exception] = (), name: str = "scripted:one") -> None:
        self.answers = list(answers)
        self.name = name
        self.identity = f"{name}#1"
        self.remote = False
        self.asked: list[tuple[str, list[int]]] = []

    def label(self, asked: str, numbers: Sequence[int]) -> str:
        self.asked.append((asked, list(numbers)))
        answer = self.answers.pop(0) if self.answers else says(dict.fromkeys(numbers, "prose"))
        if isinstance(answer, Exception):
            raise answer
        return answer


# --- the question -------------------------------------------------------------


def test_the_question_names_every_block() -> None:
    asked = question(
        [head("Methods"), para("We asked forty people."), small("Age 45"), display("A")], 7
    )
    assert asked.splitlines()[-4:] == [
        "7 [set apart, short, 1 words] Methods",
        "8 [body type, 4 words] We asked forty people.",
        "9 [small type, 2 words] Age 45",
        "10 [large type, 1 words] A",
    ]
    for name, meaning in LABELS.items():
        assert f"{name}: {meaning}" in asked.splitlines()


def test_the_wording_of_the_question_is_pinned() -> None:
    asked = question([head("Methods"), para("We asked forty people.")], 1)
    assert hashlib.sha256(asked.encode("utf-8")).hexdigest()[:16] == "642474cb46ee5b52"


def test_a_long_block_is_shown_by_its_start_and_its_end() -> None:
    words = [f"w{n}" for n in range(1, 40)]
    assert excerpt(" ".join(words[:38])) == " ".join(words[:38])
    assert excerpt(" ".join(words)) == " ".join(words[:30]) + " … " + " ".join(words[-8:])


def test_the_labels_of_the_spec_are_those_of_the_code() -> None:
    text = SPEC.read_text(encoding="utf-8")
    section = text[text.index("### 9.11 Help from a model") : text.index("## 10. Paper report")]
    table = section[section.index("| Label | Meaning given to the model |") :]
    rows = re.findall(r"^\| `(\w+)` \| (.+?) \|$", table.split("\n\n")[0], re.MULTILINE)
    assert dict(rows) == LABELS
    assert list(REASONS) == NOT_PROSE


# --- the answer ---------------------------------------------------------------


def test_a_well_formed_answer() -> None:
    assert parse(says({3: "prose", 4: "table"}), 3, 2) == ["prose", "table"]
    assert parse('Here you are:\n{"labels": {"1": "heading"}}\nDone.', 1, 1) == ["heading"]


@pytest.mark.parametrize(
    "answer",
    [
        "I cannot say.",
        '{"labels": ["prose", "table"]}',
        '{"labels": {"3": "prose"}}',  # a number is missing
        '{"labels": {"3": "prose", "4": "table", "5": "prose"}}',  # a number too many
        '{"labels": {"3": "prose", "4": "methods"}}',  # not a label
        '{"labels": {"3": "prose", "4": 2}}',
        '{"3": "prose", "4": "table"}',
    ],
)
def test_an_unusable_answer(answer: str) -> None:
    assert parse(answer, 3, 2) is None


# --- what a label changes -----------------------------------------------------


@pytest.mark.parametrize("label", NOT_PROSE)
def test_a_paragraph_that_is_not_prose_is_excluded(label: str) -> None:
    changed = apply(para(), label)
    assert (changed.kind, changed.reason, changed.text) == (X, REASONS[label], LONG)


@pytest.mark.parametrize("label", ["prose", "heading"])
def test_a_paragraph_stays_a_paragraph(label: str) -> None:
    block = para()
    assert apply(block, label) is block


def test_a_heading_that_is_prose_becomes_a_paragraph() -> None:
    changed = apply(head("We thank them"), "prose")
    assert (changed.kind, changed.level, changed.reason) == (P, 0, "")


@pytest.mark.parametrize("label", NOT_PROSE)
def test_a_heading_that_is_not_one_is_excluded(label: str) -> None:
    changed = apply(head("Age 45 12"), label)
    assert (changed.kind, changed.level, changed.reason) == (X, 0, REASONS[label])


def test_a_heading_stays_a_heading() -> None:
    block = head("Methods")
    assert apply(block, "heading") is block


@pytest.mark.parametrize("block", [small(), display()])
def test_prose_set_apart_becomes_a_paragraph(block: RawBlock) -> None:
    changed = apply(block, "prose")
    assert (changed.kind, changed.reason, changed.text) == (P, "", LONG)


def test_short_prose_set_apart_stays_excluded() -> None:
    fourteen = " ".join(["word"] * 14)
    assert apply(small(fourteen), "prose").kind is X
    assert apply(small(fourteen + " more"), "prose").kind is P


@pytest.mark.parametrize("label", ["heading", *NOT_PROSE])
def test_other_labels_leave_set_apart_blocks_alone(label: str) -> None:
    for block in (small(), display()):
        assert apply(block, label) is block


def test_reasons_given_by_other_rules_are_left_alone() -> None:
    block = RawBlock(X, LONG, page=1, reason="table")
    assert apply(block, "prose") is block


# --- asking -------------------------------------------------------------------


def test_labels_change_kinds_and_are_counted() -> None:
    blocks = [head("Methods"), para(), para("Age 45 12"), small()]
    model = Scripted([says({1: "heading", 2: "prose", 3: "table", 4: "prose"})])
    changed, helped = relabel(blocks, model)
    assert [(b.kind, b.reason) for b in changed] == [(H, ""), (P, ""), (X, "table"), (P, "")]
    assert [b.text for b in changed] == [b.text for b in blocks]
    assert helped == Help("scripted:one", False, blocks=4, changed=2, batches=1, unanswered=0)
    assert model.asked == [(question(blocks, 1), [1, 2, 3, 4])]


def test_blocks_are_asked_about_in_batches() -> None:
    blocks = [para(f"Paragraph number {n} of the paper.") for n in range(BATCH + 1)]
    model = Scripted()
    _, helped = relabel(blocks, model)
    assert [numbers for _, numbers in model.asked] == [list(range(1, 61)), [61]]
    assert (
        model.asked[1][0].splitlines()[-1].startswith("61 [body type, 6 words] Paragraph number 60")
    )
    assert (helped.batches, helped.unanswered, helped.changed) == (2, 0, 0)


def test_an_unusable_answer_changes_nothing() -> None:
    blocks = [para("Age 45 12") for _ in range(BATCH + 1)]
    model = Scripted(["I cannot say.", says({61: "table"})])
    changed, helped = relabel(blocks, model)
    assert [b.kind for b in changed] == [P] * BATCH + [X]
    assert (helped.batches, helped.unanswered, helped.changed) == (2, 1, 1)


def test_a_model_that_declines_leaves_the_batch_alone(tmp_path: Path) -> None:
    blocks = [para("Age 45 12")]
    changed, helped = relabel(blocks, Scripted([LabellerDeclined("no")]), tmp_path)
    assert (changed, helped.unanswered) == (blocks, 1)
    again = Scripted([LabellerError("must not be asked again")])
    assert relabel(blocks, again, tmp_path)[1].unanswered == 1
    assert again.asked == []


def test_answers_are_kept(tmp_path: Path) -> None:
    blocks = [para("Age 45 12")]
    first, _ = relabel(blocks, Scripted([says({1: "table"})]), tmp_path / "kept")
    again = Scripted([LabellerError("must not be asked again")])
    assert relabel(blocks, again, tmp_path / "kept")[0] == first
    assert again.asked == []
    other = Scripted([says({1: "prose"})], name="scripted:two")
    assert relabel(blocks, other, tmp_path / "kept")[0] == blocks
    assert len(other.asked) == 1


def test_a_model_that_cannot_be_asked_is_an_error() -> None:
    with pytest.raises(ValueError, match="no server"):
        relabel([para()], Scripted([LabellerError("no server")]))


def test_no_blocks_no_questions() -> None:
    model = Scripted()
    assert relabel([], model) == ([], Help("scripted:one", False, 0, 0, 0, 0))
    assert model.asked == []


# --- in a paper ---------------------------------------------------------------

PAGE = [
    ("Study population", "bold", 12.0, 72.0, 700.0),
    ("We asked forty people about their sleep and", "regular", 10.0, 72.0, 684.0),
    ("wrote down what they said.", "regular", 10.0, 72.0, 672.0),
    ("Age 45 12 Sex 40 17", "regular", 10.0, 72.0, 640.0),
    ("References", "bold", 12.0, 72.0, 600.0),
    (LONG, "regular", 8.0, 72.0, 584.0),
]


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    pytest.importorskip("pypdf")
    path = tmp_path / "typeset.pdf"
    path.write_bytes(make_typeset_pdf([PAGE]))
    return path


def test_a_reader_helps_to_load_a_pdf(pdf: Path) -> None:
    answer = says({1: "heading", 2: "prose", 3: "table", 4: "heading", 5: "prose"})
    paper = load_paper(pdf, reader=Scripted([answer]))
    assert [(b.kind.value, b.reason) for b in paper.blocks] == [
        ("heading", ""),
        ("paragraph", ""),
        ("excluded", "table"),
        ("heading", ""),
        # Prose by its label, and then the reference list by section 9.8.
        ("excluded", "references"),
    ]
    assert paper.reader == Help("scripted:one", False, blocks=5, changed=2, batches=1, unanswered=0)
    assert load_paper(pdf).reader is None


def test_a_reader_is_not_asked_about_other_formats(tmp_path: Path) -> None:
    path = tmp_path / "paper.txt"
    path.write_text("Introduction\n\nWe asked forty people.\n", encoding="utf-8")
    model = Scripted()
    assert load_paper(path, reader=model).reader is None
    assert model.asked == []


def test_the_report_names_the_reader() -> None:
    here = Help("ollama:gemma4:e4b", False, blocks=105, changed=12, batches=2, unanswered=0)
    paper = build_paper("p.pdf", "pdf", 1, [head("Methods"), para()], here)
    report = analyze_paper(paper)
    assert report.to_dict()["reader"] == {
        "name": "ollama:gemma4:e4b",
        "sent": False,
        "blocks": 105,
        "changed": 12,
        "batches": 2,
        "unanswered": 0,
    }
    line = (
        "Reader: ollama:gemma4:e4b, on this computer, said what each block of the PDF is. "
        "Its labels changed 12 of 105 blocks."
    )
    assert reader_line(report.to_dict()["reader"]) == line
    assert line in render_text(report).splitlines()
    assert line in render_html(report)
    assert analyze_paper(build_paper("p.pdf", "pdf", 1, [para()])).to_dict()["reader"] is None


def test_the_report_says_when_words_were_sent() -> None:
    away = Help("claude:claude-opus-5-5", True, blocks=105, changed=9, batches=2, unanswered=1)
    assert reader_line(away.to_dict()) == (
        "Reader: claude:claude-opus-5-5. The first and last words of every block of the PDF "
        "were sent to this model, which said what each block is. Its labels changed 9 of 105 "
        "blocks. It gave no usable answer for 1 of 2 batches of blocks; there the rules "
        "decided alone."
    )


def test_the_readers_name_is_escaped_in_the_view() -> None:
    odd = Help("ollama:<b>x</b>", False, blocks=1, changed=0, batches=1, unanswered=0)
    html = render_html(analyze_paper(build_paper("p.pdf", "pdf", 1, [para()], odd)))
    assert "ollama:&lt;b&gt;x&lt;/b&gt;" in html
    assert "<b>x</b>" not in html
