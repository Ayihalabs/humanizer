"""Lexical signals: LEX001 stock-vocabulary, LEX002 stock-phrases."""

from __future__ import annotations

from aitells.matching import phrase_regex
from aitells.model import Finding, Group, Scope, Signal, Strength
from aitells.registry import register
from aitells.text import Document

STOCK_VOCABULARY: tuple[str, ...] = (
    "bolster",
    "bolstered",
    "bolstering",
    "bolsters",
    "commendable",
    "delve",
    "delved",
    "delves",
    "delving",
    "embark",
    "embarked",
    "embarking",
    "embarks",
    "ever-evolving",
    "fostered",
    "fostering",
    "fosters",
    "garner",
    "garnered",
    "garnering",
    "garners",
    "groundbreaking",
    "holistic",
    "interplay",
    "intricacies",
    "intricate",
    "meticulous",
    "meticulously",
    "multifaceted",
    "nuanced",
    "paramount",
    "pivotal",
    "realm",
    "realms",
    "seamless",
    "seamlessly",
    "showcase",
    "showcased",
    "showcases",
    "showcasing",
    "tapestries",
    "tapestry",
    "testament",
    "transformative",
    "underscore",
    "underscored",
    "underscores",
    "underscoring",
    "unwavering",
    "vibrant",
)

STOCK_PHRASES: tuple[str, ...] = (
    "a testament to",
    "at its core",
    "ever-changing landscape",
    "ever-evolving landscape",
    "harness the power",
    "harnessing the power",
    "in the realm of",
    "in today's digital age",
    "in today's fast-paced world",
    "it is important to note",
    "it is worth noting",
    "it's important to note",
    "it's important to remember",
    "it's worth noting",
    "let's dive in",
    "navigate the complexities",
    "navigating the complexities",
    "play a crucial role",
    "play a pivotal role",
    "play a vital role",
    "plays a crucial role",
    "plays a pivotal role",
    "plays a vital role",
    "rich tapestry",
    "serves as a testament",
    "shed light on",
    "sheds light on",
    "stands as a testament",
    "unlock the full potential",
    "unlock the potential",
)

_VOCABULARY_RE = phrase_regex(STOCK_VOCABULARY)
_PHRASES_RE = phrase_regex(STOCK_PHRASES)


def _detect_vocabulary(doc: Document) -> list[Finding]:
    return [
        Finding(
            "LEX001",
            m.start(),
            m.end(),
            f"The word '{m.group().lower()}' is over-represented in AI-generated text.",
        )
        for m in _VOCABULARY_RE.finditer(doc.text)
    ]


def _detect_phrases(doc: Document) -> list[Finding]:
    return [
        Finding(
            "LEX002",
            m.start(),
            m.end(),
            "This stock phrase is over-represented in AI-generated text.",
        )
        for m in _PHRASES_RE.finditer(doc.text)
    ]


register(
    Signal(
        id="LEX001",
        name="stock-vocabulary",
        group=Group.LEXICAL,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "Single words that appear far more often in AI-generated text than in "
            "human writing of the same kind."
        ),
        caveat=(
            "Every word on the list is ordinary English and some fields use them "
            "routinely. One occurrence means little; a cluster means more."
        ),
        detect=_detect_vocabulary,
        flagged_examples=("We delve into the intricate details.", "The realms beyond."),
        clean_examples=("An undelved topic.", "They foster kittens."),
    )
)

register(
    Signal(
        id="LEX002",
        name="stock-phrases",
        group=Group.LEXICAL,
        scope=Scope.SPAN,
        strength=Strength.MODERATE,
        description=(
            "Multi-word formulas that AI systems reach for by default: filler "
            "openers, inflated significance, generic framing."
        ),
        caveat=(
            "These are cliches, and people write cliches too, especially in "
            "marketing copy and student essays."
        ),
        detect=_detect_phrases,
        flagged_examples=(
            "It is important to note the date.",
            "It serves as a testament to her work.",
        ),
        clean_examples=("It is important.", "The landscape was flat."),
    )
)
