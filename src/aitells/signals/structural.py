"""Structural signals: STR001 negative-parallelism, STR002 uniform-sentence-length,
STR005 uniform-paragraph-length, STR006 even-sentence-run, and the judged STR003
rule-of-three and STR007 restating-close.
"""

from __future__ import annotations

import re
from itertools import pairwise

from aitells.judge import TRIED_WITH, Passage, reports
from aitells.matching import drop_overlaps
from aitells.measures import paragraph_length_cv, sentence_length_cv
from aitells.model import Finding, Group, Scope, Signal, Strength
from aitells.registry import register, threshold_of
from aitells.text import Document, Span

_SUBJECT = r"(?:it|this|that)"
_COPULA = r"(?:['’]s|\s+is|\s+was)"
_NEGATED = rf"(?:{_COPULA}\s+not|\s+(?:isn|wasn)['’]t)"

# Form A: "not just X, but (also) Y" inside one sentence.
_NOT_JUST_BUT_RE = re.compile(
    r"\bnot\s+(?:just|only|merely|simply)\b.{1,100}?\bbut\b(?:\s+also\b)?",
    re.IGNORECASE | re.DOTALL,
)
# Form B: "it's not X, it's Y" inside one sentence.
_NOT_X_ITS_Y_RE = re.compile(
    rf"\b{_SUBJECT}{_NEGATED}\b.{{1,80}}?(?:[,;—–]|\s-)\s*{_SUBJECT}{_COPULA}\b",
    re.IGNORECASE | re.DOTALL,
)
# Form C: "It's not X. It's Y." across two sentences.
_OPENS_NEGATED_RE = re.compile(rf"{_SUBJECT}{_NEGATED}\b", re.IGNORECASE)
_OPENS_AFFIRMED_RE = re.compile(rf"{_SUBJECT}{_COPULA}\b(?!\s+not\b)", re.IGNORECASE)
_FORM_C_MAX_WORDS = 15

# French. Form A: "non seulement X, mais (aussi) Y" and "pas seulement X, mais Y".
_NOT_JUST_BUT_RE_FR = re.compile(
    r"\b(?:non\s+seulement|pas\s+(?:seulement|uniquement|simplement|juste))\b"
    r".{1,100}?\bmais\b(?:\s+(?:aussi|également|encore)\b)?",
    re.IGNORECASE | re.DOTALL,
)
_NEGATED_FR = r"(?:ce|cela|ça)\s+n['’](?:est|était)\s+pas"
_AFFIRMED_FR = r"c['’](?:est|était)"
_NOT_ABOUT_FR = r"il\s+ne\s+s['’]agit\s+pas"
_BREAK = r"(?:[,;—–]|\s-)\s*"
# French. Form B: "ce n'est pas X, c'est Y" and "il ne s'agit pas de X, mais de Y".
_NOT_X_ITS_Y_RE_FR = re.compile(
    rf"\b{_NEGATED_FR}\b.{{1,80}}?{_BREAK}{_AFFIRMED_FR}\b"
    rf"|\b{_NOT_ABOUT_FR}\b.{{1,80}}?{_BREAK}(?:mais|il\s+s['’]agit)\b",
    re.IGNORECASE | re.DOTALL,
)
# French. Form C: "Ce n'est pas X. C'est Y." across two sentences.
_OPENS_NEGATED_RE_FR = re.compile(rf"(?:{_NEGATED_FR}|{_NOT_ABOUT_FR})\b", re.IGNORECASE)
_OPENS_AFFIRMED_RE_FR = re.compile(rf"(?:{_AFFIRMED_FR}|il\s+s['’]agit)\b", re.IGNORECASE)

# Per language: the forms inside one sentence, then what opens each sentence of form C.
_PARALLELISM = {
    "en": ((_NOT_JUST_BUT_RE, _NOT_X_ITS_Y_RE), _OPENS_NEGATED_RE, _OPENS_AFFIRMED_RE),
    "fr": (
        (_NOT_JUST_BUT_RE_FR, _NOT_X_ITS_Y_RE_FR),
        _OPENS_NEGATED_RE_FR,
        _OPENS_AFFIRMED_RE_FR,
    ),
}

MAX_UNIFORM_CV = 0.30
MAX_UNIFORM_PARAGRAPH_CV = 0.30

EVEN_RUN_MIN_SENTENCES = 6
EVEN_RUN_MIN_WORDS = 8
EVEN_RUN_MAX_SPREAD = 3
_EVEN_RUN_LENGTHS_SHOWN = 20


def _detect_negative_parallelism(doc: Document) -> list[Finding]:
    text = doc.text
    inside, opens_negated, opens_affirmed = _PARALLELISM[doc.language]
    candidates: list[Span] = []
    for sentence in doc.sentences:
        for pattern in inside:
            candidates.extend(
                Span(m.start(), m.end())
                for m in pattern.finditer(text, sentence.start, sentence.end)
            )
    for (first, first_words), (second, _) in pairwise(
        zip(doc.sentences, doc.sentence_word_counts, strict=True)
    ):
        if (
            first_words <= _FORM_C_MAX_WORDS
            and opens_negated.match(text, first.start, first.end)
            and opens_affirmed.match(text, second.start, second.end)
        ):
            candidates.append(Span(first.start, second.end))
    return [
        Finding(
            "STR001",
            span.start,
            span.end,
            "Negative parallelism: the point is made by first denying something else.",
        )
        for span in drop_overlaps(candidates)
    ]


def _detect_uniform_sentence_length(doc: Document) -> list[Finding]:
    cv = sentence_length_cv(doc)
    limit = threshold_of("STR002", doc.language)
    if cv is None or cv >= limit:
        return []
    return [
        Finding(
            "STR002",
            0,
            len(doc.text),
            f"Sentence lengths vary little: coefficient of variation {cv:.2f} over "
            f"{len(doc.sentences)} sentences (flagged below {limit:.2f}).",
        )
    ]


def _detect_uniform_paragraph_length(doc: Document) -> list[Finding]:
    cv = paragraph_length_cv(doc)
    limit = threshold_of("STR005", doc.language)
    if cv is None or cv >= limit:
        return []
    return [
        Finding(
            "STR005",
            0,
            len(doc.text),
            f"Paragraph lengths vary little: coefficient of variation {cv:.2f} over "
            f"{len(doc.paragraphs)} paragraphs (flagged below {limit:.2f}).",
        )
    ]


def _detect_even_sentence_runs(doc: Document) -> list[Finding]:
    counts = doc.sentence_word_counts
    findings = []
    start = 0
    while start < len(counts):
        end = _even_stretch_end(counts, start)
        if end - start < EVEN_RUN_MIN_SENTENCES:
            start += 1
            continue
        run = counts[start:end]
        shown = ", ".join(str(count) for count in run[:_EVEN_RUN_LENGTHS_SHOWN])
        if len(run) > _EVEN_RUN_LENGTHS_SHOWN:
            shown += f", and so on for {len(run)} sentences in all"
        findings.append(
            Finding(
                "STR006",
                doc.sentences[start].start,
                doc.sentences[end - 1].end,
                f"{len(run)} sentences in a row of nearly the same length ({shown} words).",
            )
        )
        start = end
    return findings


def _even_stretch_end(counts: tuple[int, ...], start: int) -> int:
    """End (exclusive) of the longest even stretch of sentences beginning at ``start``."""
    low = high = counts[start]
    end = start
    while end < len(counts):
        low, high = min(low, counts[end]), max(high, counts[end])
        if low < EVEN_RUN_MIN_WORDS or high - low > EVEN_RUN_MAX_SPREAD:
            break
        end += 1
    return end


register(
    Signal(
        id="STR001",
        name="negative-parallelism",
        group=Group.STRUCTURAL,
        scope=Scope.SPAN,
        strength=Strength.MODERATE,
        description=(
            "A claim framed by first denying something nobody asserted: 'not just "
            "X, but Y', 'it's not X, it's Y', 'It's not X. It's Y.'"
        ),
        caveat=(
            "A legitimate construction when the denied reading is one the reader "
            "really holds. It is the frequency that is telling."
        ),
        detect=_detect_negative_parallelism,
        flagged_examples=(
            "It's not just fast, but also reliable.",
            "This isn't a bug — it's a feature.",
            "It's not a bug. It's a feature.",
        ),
        clean_examples=(
            "It is not raining today.",
            "She was not only late.",
            "It's not a bug. It's not a feature either.",
        ),
        languages=("en", "fr"),
    )
)

register(
    Signal(
        id="STR002",
        name="uniform-sentence-length",
        group=Group.STRUCTURAL,
        scope=Scope.DOCUMENT,
        strength=Strength.WEAK,
        description=(
            "Sentences of nearly the same length throughout. Human prose tends to "
            "mix short and long sentences; detectors call the lack of that mix low "
            "burstiness."
        ),
        caveat=(
            "Abstracts, legal text and writing by careful non-native speakers are "
            "often uniform too. On a corpus of research-article Introductions this "
            "was about as common in human texts as in AI ones."
        ),
        detect=_detect_uniform_sentence_length,
        measure_id="sentence_length_cv",
        threshold=MAX_UNIFORM_CV,
        flag_when="below",
    )
)

register(
    Signal(
        id="STR005",
        name="uniform-paragraph-length",
        group=Group.STRUCTURAL,
        scope=Scope.DOCUMENT,
        strength=Strength.WEAK,
        description=(
            "Paragraphs of nearly the same length throughout. Chatbots tend to "
            "answer in blocks of similar size; people let paragraphs follow the "
            "content."
        ),
        caveat=(
            "Templated genres such as structured abstracts, product descriptions "
            "and exam answers are uniform by design. Checked on one corpus of "
            "research-article Introductions, where few human texts were long "
            "enough to test."
        ),
        detect=_detect_uniform_paragraph_length,
        measure_id="paragraph_length_cv",
        threshold=MAX_UNIFORM_PARAGRAPH_CV,
        flag_when="below",
        languages=("en", "fr"),
    )
)

register(
    Signal(
        id="STR006",
        name="even-sentence-run",
        group=Group.STRUCTURAL,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "Six or more sentences in a row of nearly the same length. This is "
            "where the low variation that detectors call low burstiness shows up "
            "in the text itself."
        ),
        caveat=(
            "Enumerations, procedures and parallel descriptions produce even runs "
            "in human writing too. On a corpus of research-article Introductions "
            "such runs were as rare in AI texts as in human ones."
        ),
        detect=_detect_even_sentence_runs,
        flagged_examples=(
            "The first sentence here has exactly eight words. "
            "The second sentence here has exactly eight words. "
            "The third sentence here has exactly eight words. "
            "The fourth sentence here has exactly eight words. "
            "The fifth sentence here has exactly eight words. "
            "The sixth sentence here has exactly eight words.",
        ),
        clean_examples=(
            "The first sentence here has exactly eight words. "
            "The second sentence here has exactly eight words. "
            "The third sentence here has exactly eight words. "
            "Short one. "
            "The fifth sentence here has exactly eight words. "
            "The sixth sentence here has exactly eight words. "
            "The last sentence here has exactly eight words.",
        ),
    )
)


register(
    Signal(
        id="STR003",
        name="rule-of-three",
        group=Group.STRUCTURAL,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "A list of exactly three parallel abstract words or phrases, such as "
            "qualities, aims or effects. A language model, acting as judge, points "
            "these out and leaves lists of three named things aside."
        ),
        caveat=(
            "People write these too. In the texts this was tried on, the judge "
            "found one in 13 of 30 AI-written texts and in 4 of 32 human-written "
            "ones, and most of the 13 came from two of the four models that wrote "
            "them. The judge is a model and can be wrong; its reason is shown so "
            "that it can be checked."
        ),
        detect=reports("STR003", "triplet", "A list of three abstract items."),
        judges=TRIED_WITH,
    )
)


def _closes_a_paragraph(doc: Document, passage: Passage) -> bool:
    """Whether the passage begins in the last sentence of a paragraph of two or more."""
    for paragraph in doc.paragraphs:
        if paragraph.start <= passage.start < paragraph.end:
            inside = [s for s in doc.sentences if paragraph.start <= s.start < paragraph.end]
            return len(inside) >= 2 and passage.start >= inside[-1].start
    return False


register(
    Signal(
        id="STR007",
        name="restating-close",
        group=Group.STRUCTURAL,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "The last sentence of a paragraph, when it only repeats what the "
            "paragraph has already said or turns it into a general lesson. A "
            "language model, acting as judge, points these out; that the sentence "
            "is the last of its paragraph is checked."
        ),
        caveat=(
            "Common in human writing: in the texts this was tried on, the judge "
            "found one in 7 of 32 human-written texts and in 13 of 30 AI-written "
            "ones. The judge is a model and can be wrong; its reason is shown so "
            "that it can be checked."
        ),
        detect=reports(
            "STR007",
            "closing",
            "A last sentence that restates its paragraph.",
            where=_closes_a_paragraph,
        ),
        judges=TRIED_WITH,
    )
)
