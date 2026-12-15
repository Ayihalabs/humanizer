"""SPEC section 5: every row of the per-signal example tables, plus offsets."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import pytest

from aitells import analyze

EM_DASH = "—"


def _findings(text: str, signal_id: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = analyze(text, only=[signal_id]).to_dict()["findings"]
    return findings


def _excerpts(text: str, signal_id: str) -> list[str]:
    return [f["excerpt"] for f in _findings(text, signal_id)]


def _sentence(words: int) -> str:
    return " ".join(["word"] * words) + "."


def _uniform_text(words: int, dashes: int) -> str:
    return " ".join(["word"] * words) + f" {EM_DASH}" * dashes


# --- LEX001 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("We delve into Delving.", ["delve", "Delving"]),
        ("The realms beyond.", ["realms"]),
        ("An undelved topic.", []),
        ("They foster kittens.", []),
        ("An ever-evolving field.", ["ever-evolving"]),
        ("the realm_of_x variable", []),
    ],
)
def test_lex001(text: str, expected: list[str]) -> None:
    assert _excerpts(text, "LEX001") == expected


def test_lex001_offsets() -> None:
    text = "Line one.\nWe delve here."
    (finding,) = _findings(text, "LEX001")
    assert text[finding["start"] : finding["end"]] == "delve"
    assert (finding["line"], finding["column"]) == (2, 4)


# --- LEX002 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("It’s important to note the date.", ["It’s important to note"]),
        ("It is worth\nnoting.", ["It is worth\nnoting"]),
        ("It serves as a testament to her work.", ["serves as a testament"]),
        ("It is important.", []),
        ("IN TODAY'S FAST-PACED WORLD we rush.", ["IN TODAY'S FAST-PACED WORLD"]),
        ("They shed light online.", []),
    ],
)
def test_lex002(text: str, expected: list[str]) -> None:
    assert _excerpts(text, "LEX002") == expected


# --- STR001 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("It's not just fast, but also reliable.", ["not just fast, but also"]),
        ("It is not only cheap but good.", ["not only cheap but"]),
        (f"This isn't a bug {EM_DASH} it's a feature.", [f"This isn't a bug {EM_DASH} it's"]),
        ("That was not luck, it was skill.", ["That was not luck, it was"]),
        ("It's not a bug. It's a feature.", ["It's not a bug. It's a feature."]),
        ("It’s not a bug. It’s a feature.", ["It’s not a bug. It’s a feature."]),
        ("It is not raining today.", []),
        ("She was not only late.", []),
        ("It's not a bug. It's not a feature either.", []),
        ("Its not here. Its there.", []),
    ],
)
def test_str001(text: str, expected: list[str]) -> None:
    assert _excerpts(text, "STR001") == expected


def test_str001_form_a_stays_inside_one_sentence() -> None:
    assert _excerpts("He was not only late. But she waited.", "STR001") == []


def test_str001_form_c_needs_a_short_first_sentence() -> None:
    long_first = "It is not " + " ".join(["very"] * 14) + " good. It is bad."
    assert _excerpts(long_first, "STR001") == []


def test_str001_findings_do_not_overlap() -> None:
    text = "It's not just fast, but also cheap. It's a bargain."
    spans = [(f["start"], f["end"]) for f in _findings(text, "STR001")]
    assert all(a_end <= b_start for (_, a_end), (b_start, _) in pairwise(spans))


# --- STR002 -----------------------------------------------------------------


def test_str002_flags_uniform_sentences() -> None:
    text = " ".join(_sentence(5) for _ in range(12))
    (finding,) = _findings(text, "STR002")
    assert (finding["start"], finding["end"]) == (0, len(text))
    assert finding["excerpt"] == ""
    assert "0.00" in finding["message"]


def test_str002_needs_ten_sentences() -> None:
    assert _findings(" ".join(_sentence(5) for _ in range(9)), "STR002") == []
    assert len(_findings(" ".join(_sentence(5) for _ in range(10)), "STR002")) == 1


def test_str002_ignores_varied_sentences() -> None:
    lengths = [2, 14, 5, 25, 3, 9, 30, 4, 12, 7, 20, 3]
    assert _findings(" ".join(_sentence(n) for n in lengths), "STR002") == []


def test_str002_threshold_is_exclusive() -> None:
    # Lengths 14 and 26 alternate: mean 20, population sd 6, CV exactly 0.30.
    lengths = [14, 26] * 6
    assert _findings(" ".join(_sentence(n) for n in lengths), "STR002") == []
    # Lengths 15 and 25: CV 0.25, below the threshold.
    lengths = [15, 25] * 6
    assert len(_findings(" ".join(_sentence(n) for n in lengths), "STR002")) == 1
    # Lengths 13 and 27: CV 0.35, which was flagged before the threshold moved.
    lengths = [13, 27] * 6
    assert _findings(" ".join(_sentence(n) for n in lengths), "STR002") == []


# --- FMT001 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Certainly! Here is the essay.", ["Certainly! Here"]),
        ("I hope this helps!", ["I hope this helps"]),
        ("Certainly, here is the essay.", []),
        ("As an AI language model, I cannot say.", ["As an AI language model"]),
        ("Let me know if you’d like more.", ["Let me know if you’d like"]),
    ],
)
def test_fmt001(text: str, expected: list[str]) -> None:
    assert _excerpts(text, "FMT001") == expected


# --- FMT002 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Some **bold** text.", ["**bold**"]),
        ("## Results", ["## Results"]),
        ("# A **b** c", ["# A **b** c"]),
        ("2 ** 3 ** 4", []),
        ("#hashtag", []),
        ("Intro.\n### Third level\nBody.", ["### Third level"]),
        ("####### seven", []),
        ("**a** and **b**", ["**a**", "**b**"]),
        ("** spaced **", []),
        ("**line\nbreak**", []),
        # Emphasis.
        ("The genus *Drosophila* is used.", ["*Drosophila*"]),
        ("Alleles DRB1*15:01 and DRB1*04:01 differ.", []),
        ("Compute 2 * 3 * 4.", []),
        ("Files *.c,*.h are read.", []),
        ("Both *in vivo* and *in vitro*.", ["*in vivo*", "*in vitro*"]),
        ("*Start* and end *here*", ["*Start*", "*here*"]),
        ("Call f(*args, **kwargs) here.", []),
        ("Marked* values and other* values.", []),
        ("A *b*c and a_*d* e.", []),
        ("* spaced *", []),
        ("An *unclosed marker.", []),
        ("An *emphasis over a line\nbreak* is not one.", []),
        (f"*{'a' * 80}*", [f"*{'a' * 80}*"]),
        (f"*{'a' * 81}*", []),
        # Bullet items.
        ("- first\n- second", ["- first", "- second"]),
        ("- first\n\n- second", ["- first", "- second"]),
        ("- first\n \t\n- second", ["- first", "- second"]),
        ("Before.\n- only one\nAfter.", []),
        ("- **Label:** one\n- **Other:** two", ["- **Label:** one", "- **Other:** two"]),
        ("1. First\n2. Second", []),
        ("Intro:\n  * nested\n\t+ mixed\nAfter.", ["* nested", "+ mixed"]),
        ("- one\nprose between\n- two", []),
        ("A - B\nC - D", []),
        ("-no space\n-none here", []),
        ("- \n- ", []),
        ("- a\n- b\n- c\ntext", ["- a", "- b", "- c"]),
        (
            "* item with *emphasis* inside\n* another",
            ["* item with *emphasis* inside", "* another"],
        ),
    ],
)
def test_fmt002(text: str, expected: list[str]) -> None:
    assert _excerpts(text, "FMT002") == expected


# --- FMT003 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "dashes", "flagged"),
    [
        (250, 3, True),
        (250, 2, False),
        (1000, 3, False),
        (150, 5, False),
        (200, 3, True),
        (750, 3, True),  # exactly 4.0 per 1000 words
        (751, 3, False),
    ],
)
def test_fmt003(words: int, dashes: int, flagged: bool) -> None:
    text = _uniform_text(words, dashes)
    findings = _findings(text, "FMT003")
    assert len(findings) == (1 if flagged else 0)
    if flagged:
        assert (findings[0]["start"], findings[0]["end"]) == (0, len(text))


def test_fmt003_message_has_count_and_rate() -> None:
    (finding,) = _findings(_uniform_text(250, 3), "FMT003")
    assert "3 in 250 words" in finding["message"]
    assert "12.0 per 1000 words" in finding["message"]


def test_fmt003_ignores_en_dashes_and_hyphens() -> None:
    text = " ".join(["word"] * 250) + " – - – - –"
    assert _findings(text, "FMT003") == []


# --- CNT001 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Studies show that sleep matters.", ["Studies show"]),
        ("Studies show that sleep matters [2].", []),
        ("Studies show that sleep matters [1, 2].", []),
        ("Studies show that sleep matters [4-6].", []),
        ("Studies show that sleep matters (Walker, 2017).", []),
        ("Studies show that sleep matters (2020a).", []),
        ("Studies show that sleep matters (see doi:10.1000/x).", []),
        ("Experts say so. See https://example.org for more.", ["Experts say"]),
        ("Experts say so (in 12345 cases).", ["Experts say"]),
        ("Experts say so [citation needed].", ["Experts say"]),
        ("Many believe it.", ["Many believe"]),
        ("Many believed it.", []),
        # A source says: a plural source, a singular one, or either with have or has.
        ("Several studies have consistently shown this.", ["studies have consistently shown"]),
        ("Previous work has demonstrated this.", ["work has demonstrated"]),
        ("Research consistently shows this.", ["Research consistently shows"]),
        ("Researchers found that rats swim.", ["Researchers found"]),
        ("STUDIES\n  SHOW that sleep matters.", ["STUDIES\n  SHOW"]),
        ("Our studies show this.", []),  # the writer's own
        ("These studies have shown this.", []),
        ("our\n studies show this.", []),
        ("Detour studies show this.", ["studies show"]),  # `our` only as a whole word
        ("A research report was filed.", []),  # `report` does not follow a singular source
        ("The research questions were set.", []),
        ("Casestudies show this.", []),  # not inside a word
        # Has been.
        ("It has been reported that rats swim.", ["has been reported"]),
        ("This has long been thought rare.", ["has long been thought"]),
        ("They have also been linked to stress.", ["have also been linked to"]),
        ("They have been counted.", []),
        # Is ... to, and is widely.
        ("Sleep is thought to matter.", ["is thought to"]),
        ("Sleep is widely thought to matter.", ["is widely thought to"]),  # the longer form
        ("They are now generally believed to swim.", ["are now generally believed to"]),
        ("It is widely considered safe.", ["is widely considered"]),
        ("It is considered safe.", []),  # no adverb
        ("Rats are commonly observed near water.", ["are commonly observed"]),
        # It is.
        ("It is widely believed that rats swim.", ["It is widely believed"]),  # starts first
        ("It is estimated that half do.", ["It is estimated"]),
        ("It is well known that rats swim.", ["It is well known"]),
        ("It is also known as the brown rat.", []),
        ("It is known as the brown rat.", []),
        ("It is known, as far as we can tell.", ["It is known"]),
        # Set phrases.
        ("There is growing evidence that rats swim.", ["There is growing evidence"]),
        ("There is a broad consensus on this.", ["There is a broad consensus"]),
        ("There is evidence of it.", ["There is evidence"]),
        ("There is a river.", []),
        ("A large body of evidence links the two.", ["body of evidence"]),
        ("Her body of work is large.", []),
        ("According to some estimates, half do.", ["According to some estimates"]),
        ("According to Lee, half do.", []),
        ("Some argue that rats swim.", ["Some argue"]),
        # Two in one sentence, and one suppressed with the other.
        (
            "Studies show it, and it is widely believed.",
            ["Studies show", "it is widely believed"],
        ),
        ("Studies show it, and it is widely believed [3].", []),
        # A superscript citation as it stands in text taken from a PDF.
        ("Studies show that sleep matters.12", []),
        ("Studies show that sleep matters12.", []),
        ("Studies show that sleep matters,3–5 and more.", []),
        ("Studies show that sleep matters.12,13 Rats swim.", []),
        ("Studies show it (Table 1).3", []),
        ("Studies show it in “mice”4.", []),
        ("Studies show that p53 matters.", ["Studies show"]),
        ("Studies show that CO2 matters.", ["Studies show"]),
        ("Studies show that DNA12 matters.", ["Studies show"]),
        ("Studies show a rate of 0.05.", ["Studies show"]),
        ("Studies show it in 12 patients.", ["Studies show"]),
        ("Studies show a gain of 12%.", ["Studies show"]),
        ("Studies show that sleep matters (see DOI:10.1000/x).", []),
    ],
)
def test_cnt001(text: str, expected: list[str]) -> None:
    assert _excerpts(text, "CNT001") == expected


def test_cnt001_findings_do_not_overlap() -> None:
    text = "It is widely believed, and is widely thought to be so, that studies have shown it."
    findings = _findings(text, "CNT001")
    assert [text[f["start"] : f["end"]] for f in findings] == [
        "It is widely believed",
        "is widely thought to",
        "studies have shown",
    ]
    assert all(a["end"] <= b["start"] for a, b in pairwise(findings))


# --- STR005 -----------------------------------------------------------------


def _paragraphs(lengths: list[int]) -> str:
    return "\n\n".join(_sentence(n) for n in lengths)


@pytest.mark.parametrize(
    ("lengths", "flagged"),
    [
        ([50] * 6, True),
        ([50] * 5, False),
        ([20, 80, 45, 120, 30, 65], False),
        ([30, 50] * 3, True),  # coefficient of variation 0.25
        ([35, 65] * 3, False),  # exactly 0.30
        ([36, 65] * 3, True),
    ],
)
def test_str005(lengths: list[int], flagged: bool) -> None:
    text = _paragraphs(lengths)
    findings = _findings(text, "STR005")
    assert len(findings) == (1 if flagged else 0)
    if flagged:
        assert (findings[0]["start"], findings[0]["end"]) == (0, len(text))
        assert findings[0]["excerpt"] == ""


def test_str005_message_has_the_coefficient() -> None:
    (finding,) = _findings(_paragraphs([50] * 6), "STR005")
    assert "0.00 over 6 paragraphs" in finding["message"]


# --- STA004 -----------------------------------------------------------------

_SYLLABLES = ["ba", "de", "fi", "go", "ku", "la", "me", "ni", "po", "ru", "sa", "te", "vi", "zo"]
_DIFFERENT = [a + b for a in _SYLLABLES for b in _SYLLABLES] + [a + "x" for a in _SYLLABLES]


def _cycle(different: int, words: int) -> str:
    """A cycle of 100 words, `different` of them different, repeated to `words` words."""
    cycle = [_DIFFERENT[index % different] for index in range(100)]
    return " ".join(cycle[index % 100] for index in range(words))


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        (" ".join(_DIFFERENT[:200]), True),
        (" ".join(_DIFFERENT[:199]), False),
        (" ".join(["word"] * 200), False),
        (_cycle(78, 300), True),  # lexical variety exactly 0.78
        (_cycle(77, 300), False),
        (_cycle(79, 250), True),
        (_cycle(78, 199), False),  # too short, whatever its variety
        (
            " ".join(
                word.upper() if index % 2 else word for index, word in enumerate(["a", "b"] * 100)
            ),
            False,
        ),
    ],
)
def test_sta004(text: str, flagged: bool) -> None:
    findings = _findings(text, "STA004")
    assert len(findings) == (1 if flagged else 0)
    if flagged:
        assert (findings[0]["start"], findings[0]["end"]) == (0, len(text))
        assert findings[0]["excerpt"] == ""


def test_sta004_message_has_the_value() -> None:
    (finding,) = _findings(_cycle(78, 300), "STA004")
    assert "lexical variety 0.78 over windows of 100 words" in finding["message"]
    (finding,) = _findings(" ".join(_DIFFERENT[:200]), "STA004")
    assert "lexical variety 1.00" in finding["message"]


# --- STR006 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("lengths", "runs"),
    [
        ([17, 18, 16, 19, 17, 18], [(0, 6)]),
        ([17, 18, 16, 19, 17], []),
        ([17, 18, 16, 19, 17, 21], []),
        ([5, 5, 5, 5, 5, 5], []),
        ([30, 17, 18, 16, 19, 17, 18, 40], [(1, 7)]),
        ([12] * 10, [(0, 10)]),
        ([12] * 6 + [30] + [14] * 6, [(0, 6), (7, 13)]),
        ([8, 11, 8, 11, 8, 11], [(0, 6)]),  # longest exactly 3 more than shortest
        ([8, 12, 8, 12, 8, 12], []),
        ([7, 8, 8, 8, 8, 8, 8], [(1, 7)]),  # a 7-word sentence cannot be in a run
        ([19, 16, 17, 18, 19, 16, 20], [(0, 6)]),  # taken from the left, not the best fit
        ([], []),
    ],
)
def test_str006(lengths: list[int], runs: list[tuple[int, int]]) -> None:
    from aitells.text import Document

    text = " ".join(_sentence(n) for n in lengths)
    sentences = Document(text).sentences
    expected = [(sentences[first].start, sentences[last - 1].end) for first, last in runs]
    assert [(f["start"], f["end"]) for f in _findings(text, "STR006")] == expected


def test_str006_message_lists_the_lengths() -> None:
    (finding,) = _findings(" ".join(_sentence(n) for n in [17, 18, 16, 19, 17, 18]), "STR006")
    assert finding["message"].startswith("6 sentences in a row")
    assert "(17, 18, 16, 19, 17, 18 words)" in finding["message"]


def test_str006_message_is_cut_after_twenty_lengths() -> None:
    (finding,) = _findings(" ".join(_sentence(12) for _ in range(25)), "STR006")
    assert finding["message"].count("12") == 20
    assert "and so on for 25 sentences in all" in finding["message"]


def test_str006_runs_cross_paragraph_breaks() -> None:
    text = "\n\n".join(" ".join(_sentence(10) for _ in range(3)) for _ in range(2))
    (finding,) = _findings(text, "STR006")
    assert (finding["start"], finding["end"]) == (0, len(text))
