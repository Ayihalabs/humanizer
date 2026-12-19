"""Statistical signals: STA001 low-perplexity, STA004 high-lexical-variety,
STA005 predictable-wording.
"""

from __future__ import annotations

from aitells.measures import VARIETY_WINDOW, expected_word_share, lexical_variety
from aitells.model import Finding, Group, Scope, Signal, Strength
from aitells.predict import EXPECTED_RANK, is_expected, lettered
from aitells.registry import register, threshold_of
from aitells.text import Document

MIN_HIGH_VARIETY = 0.78
# French text repeats fewer words in a hundred than English text does, whoever wrote it.
MIN_HIGH_VARIETY_FR = 0.75

# The language models whose word scores the two signals below were set on.
MODELS = ("ollama:gemma4:e4b",)
MIN_EXPECTED_SHARE = 0.67
MIN_SENTENCE_WORDS = 12
MIN_SENTENCE_PERCENT = 85


def _detect_low_perplexity(doc: Document) -> list[Finding]:
    scores = lettered(doc)
    if scores is None:
        return []
    findings = []
    index = 0
    for sentence in doc.sentences:
        expected = words = 0
        while index < len(scores) and scores[index].start < sentence.end:
            if scores[index].start >= sentence.start:
                words += 1
                expected += is_expected(scores[index])
            index += 1
        if words >= MIN_SENTENCE_WORDS and expected * 100 >= MIN_SENTENCE_PERCENT * words:
            findings.append(
                Finding(
                    "STA001",
                    sentence.start,
                    sentence.end,
                    f"{expected} of the {words} words are among the language model's "
                    f"{EXPECTED_RANK} best guesses.",
                )
            )
    return findings


def _detect_predictable_wording(doc: Document) -> list[Finding]:
    share = expected_word_share(doc)
    limit = threshold_of("STA005", doc.language)
    if share is None or share < limit:
        return []
    return [
        Finding(
            "STA005",
            0,
            len(doc.text),
            f"Predictable wording: {share:.2f} of the words are among the language model's "
            f"{EXPECTED_RANK} best guesses (flagged from {limit:.2f}).",
        )
    ]


def _detect_high_lexical_variety(doc: Document) -> list[Finding]:
    variety = lexical_variety(doc)
    limit = threshold_of("STA004", doc.language)
    if variety is None or variety < limit:
        return []
    return [
        Finding(
            "STA004",
            0,
            len(doc.text),
            f"Few words are repeated: lexical variety {variety:.2f} over windows of "
            f"{VARIETY_WINDOW} words (flagged from {limit:.2f}).",
        )
    ]


register(
    Signal(
        id="STA004",
        name="high-lexical-variety",
        group=Group.STATISTICAL,
        scope=Scope.DOCUMENT,
        strength=Strength.WEAK,
        description=(
            "An unusually wide spread of different words: within any 100 words, "
            "few are repeated. A person writing about one subject keeps coming "
            "back to its terms; the AI texts measured vary their wording more."
        ),
        caveat=(
            "News and other writing dense with names and figures scores high, and "
            "so does a writer with a wide vocabulary: of 754 human texts in other "
            "genres, 29 reach the threshold. Measured on AI text of one genre from "
            "one model family."
        ),
        detect=_detect_high_lexical_variety,
        measure_id="lexical_variety",
        threshold=MIN_HIGH_VARIETY,
        flag_when="at_or_above",
        languages=("en", "fr"),
        other_thresholds=(("fr", MIN_HIGH_VARIETY_FR),),
    )
)

register(
    Signal(
        id="STA001",
        name="low-perplexity",
        group=Group.STATISTICAL,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "A sentence a language model could nearly have written itself: almost "
            "every word is one of its five best guesses for what comes next. "
            "Detectors that measure perplexity look for exactly this."
        ),
        caveat=(
            "Set phrases, definitions and plain statements of fact are predictable "
            "whoever writes them. The numbers hold for one model and were set on "
            "research-article Introductions; with another model the signal is not run."
        ),
        detect=_detect_low_perplexity,
        models=MODELS,
    )
)

register(
    Signal(
        id="STA005",
        name="predictable-wording",
        group=Group.STATISTICAL,
        scope=Scope.DOCUMENT,
        strength=Strength.WEAK,
        description=(
            "Across the whole text, an unusually large share of the words are among "
            "a language model's five best guesses for what comes next. Text written "
            "by a language model is more predictable to another one than text "
            "written by a person on the same subject."
        ),
        caveat=(
            "Formulaic and heavily edited writing is predictable too, and so is "
            "writing in a field's standard phrases. The threshold holds for one "
            "model and was set on research-article Introductions; with another "
            "model the signal is not run."
        ),
        detect=_detect_predictable_wording,
        measure_id="expected_word_share",
        threshold=MIN_EXPECTED_SHARE,
        flag_when="at_or_above",
        models=MODELS,
    )
)
