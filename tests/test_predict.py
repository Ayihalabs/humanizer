"""Word-by-word model guesses (SPEC section 13), with a stand-in for the model."""

from __future__ import annotations

from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from aitells.paper import analyze_paper, paper_from_text, render_html
from aitells.paper.report import render_text as render_paper_text
from aitells.predict import BLOCK_WORDS, Guess, blocks, cut_before, score
from aitells.report import analyze, render_text
from aitells.text import Document


class Scripted:
    """A predictor that answers from a function of the context, and counts its calls."""

    def __init__(
        self,
        answer: Callable[[str], list[Guess]],
        identity: str = "scripted@1",
        name: str = "scripted:model",
    ) -> None:
        self._answer = answer
        self.identity = identity
        self.name = name
        self.contexts: list[str] = []

    def guesses(self, context: str) -> list[Guess]:
        self.contexts.append(context)
        return self._answer(context)


def knows(text: str, place: int = 1) -> Scripted:
    """Guesses every next word of ``text`` rightly, as its ``place``-th guess."""

    def answer(context: str) -> list[Guess]:
        rest = text[len(context) :]
        end = len(rest) - len(rest.lstrip())
        while end < len(rest) and (rest[end].isalnum() or rest[end] in "'-"):
            end += 1
        wrong = [Guess(f" wrong{n}", -1.0 * n) for n in range(1, place)]
        return [*wrong, Guess(rest[:end], -0.5 * place)]

    return Scripted(answer)


def _paragraph(words: int) -> str:
    return " ".join(["word"] * words) + "."


# --- blocks ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("paragraphs", "expected"),
    [
        ([300, 300, 300], [[300, 300], [300]]),
        ([400, 400], [[400, 400]]),  # exactly the limit
        ([400, 401], [[400], [401]]),
        ([900, 100], [[900], [100]]),  # a paragraph over the limit stands alone
        ([100] * 9, [[100] * 8, [100]]),
        ([5], [[5]]),
    ],
)
def test_blocks_are_runs_of_whole_paragraphs(
    paragraphs: list[int], expected: list[list[int]]
) -> None:
    assert BLOCK_WORDS == 800
    doc = Document("\n\n".join(_paragraph(n) for n in paragraphs))
    found = [
        [doc.count_words(p.start, p.end) for p in doc.paragraphs if b.start <= p.start < b.end]
        for b in blocks(doc)
    ]
    assert found == expected
    # Blocks start and end where paragraphs do, in order, without overlap.
    spans = blocks(doc)
    assert spans[0].start == doc.paragraphs[0].start and spans[-1].end == doc.paragraphs[-1].end
    assert all(a.end < b.start for a, b in pairwise(spans))


def test_a_text_without_words_has_no_blocks() -> None:
    assert blocks(Document("")) == []
    assert blocks(Document(" \n\n ... \n")) == []
    assert score(Document(" \n\n ... \n"), knows("")) == ()


# --- where a word's context ends ---------------------------------------------------


@pytest.mark.parametrize(
    ("text", "word", "context"),
    [
        ("One two", "two", "One"),  # the one space goes with the word
        ("One  two", "two", "One  "),  # two spaces do not
        ("One\ntwo", "two", "One\n"),
        ("One (two)", "two", "One ("),
        ("One two", "One", ""),
        ("A- b", "b", "A-"),
    ],
)
def test_the_context_ends_before_the_single_space(text: str, word: str, context: str) -> None:
    start = text.index(word)
    assert text[: cut_before(text, 0, start)] == context


def test_a_blocks_first_word_gets_an_empty_context() -> None:
    text = "  lead"
    assert cut_before(text, 2, 2) == 2
    # A space just before the block's start is outside it and stays out.
    assert cut_before(" lead", 1, 1) == 1


# --- scores -----------------------------------------------------------------------


def test_every_word_gets_its_place_among_the_guesses() -> None:
    text = "The cat sat on the mat. It purred (loudly) there."
    doc = Document(text)
    scores = score(doc, knows(text, place=3))
    assert [text[s.start : s.end] for s in scores] == [text[w.start : w.end] for w in doc.words]
    assert {s.rank for s in scores} == {3}
    assert {s.logprob for s in scores} == {-1.5}


def test_the_guess_must_be_the_whole_word_spelt_and_spaced_as_in_the_text() -> None:
    text = "See the theory now"
    answers = {
        "": [Guess("see", -1.0), Guess("See", -2.0)],  # wrong case, then right
        "See": [Guess("the", -1.0), Guess(" the", -2.0)],  # the space is part of it
        "See the": [Guess(" the", -1.0), Guess(" theo", -2.0)],  # a start of the word is not it
        "See the theory": [],
    }
    scores = score(Document(text), Scripted(lambda context: answers[context]))
    assert [(s.rank, s.logprob) for s in scores] == [(2, -2.0), (2, -2.0), (0, None), (0, None)]


def test_only_the_first_twenty_guesses_count() -> None:
    text = "One two"
    late = [*(Guess(f" x{n}", -float(n)) for n in range(20)), Guess(" two", -30.0)]
    scores = score(Document(text), Scripted(lambda context: late if context else []))
    assert scores[1].rank == 0
    twentieth = [*late[:19], Guess(" two", -30.0)]
    scores = score(Document(text), Scripted(lambda context: twentieth if context else []))
    assert (scores[1].rank, scores[1].logprob) == (20, -30.0)


def test_each_block_is_scored_with_nothing_before_it() -> None:
    first, second = _paragraph(500), _paragraph(400)
    text = f"{first}\n\n{second}"
    predictor = knows("")
    scores = score(Document(text), predictor)
    assert len(scores) == 900
    assert predictor.contexts[0] == ""
    assert predictor.contexts[500] == ""  # the second block starts over
    assert predictor.contexts[501] == "word"
    assert max(len(context) for context in predictor.contexts) < len(first)


# --- the cache --------------------------------------------------------------------


def test_cached_guesses_are_not_asked_for_again(tmp_path: Path) -> None:
    text = "The cat sat on the mat.\n\nIt purred there."
    cache = tmp_path / "cache"
    first = knows(text)
    scores = score(Document(text), first, cache)
    assert len(first.contexts) == 9
    again = knows(text)
    assert score(Document(text), again, cache) == scores
    assert again.contexts == []
    # The text itself is not what is stored: only the guesses are.
    stored = "".join(path.read_text("utf-8") for path in cache.iterdir())
    assert "purred there" not in stored and " purred" in stored


def test_the_cache_is_per_model_and_per_text(tmp_path: Path) -> None:
    text = "The cat sat on the mat."
    score(Document(text), knows(text), tmp_path)
    other_model = Scripted(lambda context: [], identity="scripted@2")
    assert {s.rank for s in score(Document(text), other_model, tmp_path)} == {0}
    assert len(other_model.contexts) == 6
    other_text = knows(text + " Twice.")
    score(Document(text + " Twice."), other_text, tmp_path)
    assert len(other_text.contexts) == 7
    assert len(list(tmp_path.iterdir())) == 3


def test_an_unreadable_cache_file_is_replaced(tmp_path: Path) -> None:
    text = "The cat sat."
    score(Document(text), knows(text), tmp_path)
    (stored,) = tmp_path.iterdir()
    stored.write_text("not json", encoding="utf-8")
    predictor = knows(text)
    assert {s.rank for s in score(Document(text), predictor, tmp_path)} == {1}
    assert len(predictor.contexts) == 3
    stored.write_text("[[]]", encoding="utf-8")  # readable, but for another number of words
    assert {s.rank for s in score(Document(text), knows(text), tmp_path)} == {1}


# --- through the analysis ---------------------------------------------------------


def _long_text(words: int = 240) -> str:
    return " ".join(f"{'Aa' if n % 12 == 0 else 'bb'}{n % 7}" for n in range(words)) + "."


def _measure(report: Any, measure_id: str) -> dict[str, Any]:
    (row,) = [row for row in report.to_dict()["measurements"] if row["id"] == measure_id]
    return dict(row)


def test_without_a_model_nothing_is_scored() -> None:
    report = analyze(_long_text())
    assert report.model is None and report.to_dict()["model"] is None
    assert report.document.word_scores is None
    assert _measure(report, "expected_word_share")["value"] is None
    rendered = render_text(report, "x.txt")
    assert "Expected words: not measured (needs at least 200 words and a language model)" in (
        rendered
    )
    assert "Language model" not in rendered


def test_a_model_scores_every_word_of_the_text(tmp_path: Path) -> None:
    text = _long_text()
    predictor = knows(text)
    report = analyze(text, predictor=predictor, cache=tmp_path)
    assert report.model == "scripted:model" and report.to_dict()["model"] == "scripted:model"
    assert report.document.word_scores is not None
    assert len(report.document.word_scores) == len(report.document.words) == 240
    assert _measure(report, "expected_word_share")["value"] == 1.0
    assert len(list(tmp_path.iterdir())) == 1  # the cache folder was used
    assert "  Language model: scripted:model" in render_text(report, "x.txt")


def test_expected_words_is_the_share_within_the_five_best_guesses() -> None:
    text = _long_text()

    def answer(context: str) -> list[Guess]:
        rest = text[len(context) :]
        word = rest[: len(rest) - len(rest.lstrip()) + len(rest.split()[0].rstrip("."))]
        # A word that ends in the digit d is the model's guess number d + 1.
        wrong = [Guess(f" other{n}", -0.1 * n) for n in range(int(word[-1]))]
        return [*wrong, Guess(word, -1.0)]

    report = analyze(text, predictor=Scripted(answer))
    expected = sum(1 for n in range(240) if n % 7 <= 4)  # guesses 1 to 5
    assert _measure(report, "expected_word_share")["value"] == round(expected / 240, 2)


def test_a_short_text_is_scored_but_not_measured() -> None:
    text = _long_text(199)
    report = analyze(text, predictor=knows(text))
    assert report.document.word_scores is not None and len(report.document.word_scores) == 199
    assert _measure(report, "expected_word_share")["value"] is None


# --- the signals that read the scores (SPEC sections 5.14 and 5.15) ----------------

GEMMA = "ollama:gemma4:e4b"
Sentence = list[tuple[str, int]]  # words with the rank each is to get; 0: not a guess


def ranked(sentences: list[Sentence], model: str = GEMMA) -> tuple[str, Scripted]:
    """A text of these sentences, and a model that gives every word its rank."""
    text = " ".join(" ".join(word for word, _ in sentence) + "." for sentence in sentences)
    ranks = [rank for sentence in sentences for _, rank in sentence]
    spans = Document(text).words
    assert len(spans) == len(ranks)
    targets = {}
    for span, rank in zip(spans, ranks, strict=True):
        cut = cut_before(text, 0, span.start)
        targets[cut] = (text[cut : span.end], rank)

    def answer(context: str) -> list[Guess]:
        target, rank = targets[len(context)]
        wrong = [Guess(f" no{n}", -1.0 * n) for n in range(1, rank or 3)]
        return [*wrong, Guess(target, -9.0)] if rank else wrong

    return text, Scripted(answer, name=model)


def words(count: int, rank: int, word: str = "word") -> Sentence:
    return [(word, rank)] * count


def found(sentences: list[Sentence], signal_id: str) -> list[dict[str, Any]]:
    text, model = ranked(sentences)
    findings: list[dict[str, Any]] = analyze(text, only=[signal_id], predictor=model).to_dict()[
        "findings"
    ]
    return findings


@pytest.mark.parametrize(
    ("sentence", "flagged"),
    [
        (words(12, 1), True),
        ([*words(11, 5), *words(1, 0)], True),
        ([*words(10, 1), *words(2, 6)], False),
        (words(11, 1), False),
        ([*words(17, 3), *words(3, 0)], True),  # exactly 85 in 100
        ([*words(16, 3), *words(4, 0)], False),
        ([*words(11, 1), *words(5, 0, "42")], False),  # numbers are not counted
        ([*words(12, 1), *words(5, 0, "42")], True),
        ([*words(12, 1), *words(2, 0)], True),  # 12 of 14
        ([*words(12, 1), *words(3, 0)], False),  # 12 of 15 is 80 in 100
    ],
)
def test_sta001(sentence: Sentence, flagged: bool) -> None:
    findings = found([sentence], "STA001")
    assert len(findings) == (1 if flagged else 0)


def test_sta001_marks_the_sentence_and_counts_its_words() -> None:
    plain: Sentence = [*words(6, 1), *words(6, 0)]
    text, model = ranked(
        [plain, [*words(11, 2, "Clear"), *words(1, 0, "odd")], plain, words(12, 1)]
    )
    report = analyze(text, only=["STA001"], predictor=model).to_dict()
    first, second = report["findings"]
    assert first["excerpt"] == " ".join(["Clear"] * 11) + " odd."
    assert first["message"] == "11 of the 12 words are among the language model's 5 best guesses."
    assert second["excerpt"] == " ".join(["word"] * 12) + "."
    assert first["end"] < second["start"]
    assert (first["scope"], first["strength"], first["group"]) == ("span", "weak", "statistical")


@pytest.mark.parametrize(
    ("text_words", "flagged"),
    [
        (words(200, 1), True),
        (words(199, 1), False),
        ([*words(134, 5), *words(66, 0)], True),  # share exactly 0.67
        ([*words(133, 5), *words(67, 0)], False),
        ([*words(134, 6), *words(66, 1)], False),
        ([*words(200, 1), *words(300, 0, "42")], True),  # numbers are not counted
        ([*words(199, 1), *words(300, 0, "42")], False),
    ],
)
def test_sta005(text_words: Sentence, flagged: bool) -> None:
    findings = found([text_words], "STA005")
    assert len(findings) == (1 if flagged else 0)
    if flagged:
        assert (findings[0]["start"], findings[0]["excerpt"]) == (0, "")


def test_sta005_message_and_measurement() -> None:
    text, model = ranked([[*words(134, 5), *words(66, 0)]])
    report = analyze(text, predictor=model)
    (finding,) = [f for f in report.to_dict()["findings"] if f["signal_id"] == "STA005"]
    assert "Predictable wording: 0.67 of the words" in finding["message"]
    assert "(flagged from 0.67)" in finding["message"]
    row = _measure(report, "expected_word_share")
    assert (row["value"], row["signal_id"], row["threshold"], row["flag_when"], row["flagged"]) == (
        0.67,
        "STA005",
        0.67,
        "at_or_above",
        True,
    )
    assert "  Expected words: 0.67 (STA005 flags at or above 0.67) FLAGGED" in render_text(
        report, "x.txt"
    )


def test_the_model_signals_are_not_run_without_their_model() -> None:
    text, gemma = ranked([words(200, 1)])
    for predictor in (None, ranked([words(200, 1)], model="ollama:other")[1]):
        report = analyze(text, predictor=predictor)
        assert not {"STA001", "STA005"} & set(report.signals_run)
        assert not {"STA001", "STA005"} & {f.signal_id for f in report.findings}
        row = _measure(report, "expected_word_share")
        # The measurement is still made with another model, but nothing is flagged.
        assert row["value"] == (None if predictor is None else 1.0)
        assert (row["signal_id"], row["threshold"], row["flagged"]) == (None, None, False)
        for signal_id in ("STA001", "STA005"):
            with pytest.raises(ValueError, match=f"{signal_id} needs the language model {GEMMA}"):
                analyze(text, only=[signal_id], predictor=predictor)
            # Disabled, it is not asked for, so nothing is wrong.
            analyze(text, only=[signal_id], disable=[signal_id], predictor=predictor)
    assert {"STA001", "STA005"} <= set(analyze(text, predictor=gemma).signals_run)


def test_a_paper_report_says_which_signals_need_a_model() -> None:
    text, model = ranked([words(12, 1), [*words(6, 1), *words(6, 0)]])
    without = analyze_paper(paper_from_text(text))
    not_run = ("CNT003", "CNT004", "CNT005", "STA001", "STA005", "STR003", "STR007")
    assert without.signals_not_run == not_run
    assert f"Signals not run: {', '.join(not_run)}" in render_paper_text(without)
    page = render_html(without)
    assert f"STA001 low-perplexity (needs the language model {GEMMA})" in page
    assert "Language model:" not in page

    scored = analyze_paper(paper_from_text(text), predictor=model)
    # What is left needs a judge.
    assert scored.signals_not_run == ("CNT003", "CNT004", "CNT005", "STR003", "STR007")
    assert scored.to_dict()["model"] == GEMMA
    assert [f["signal_id"] for f in scored.to_dict()["findings"]] == ["STA001"]
    assert f"  Language model: {GEMMA}" in render_paper_text(scored)
    page = render_html(scored)
    assert f"Language model: {GEMMA}" in page and "(needs the language model" not in page
