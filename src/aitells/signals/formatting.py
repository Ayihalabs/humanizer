"""Formatting signals: FMT001 chatbot-boilerplate, FMT002 markdown-residue,
FMT003 em-dash-density.
"""

from __future__ import annotations

import re

from aitells.matching import drop_overlaps, phrase_regex
from aitells.measures import EM_DASH, em_dashes_per_1000_words
from aitells.model import Finding, Group, Scope, Signal, Strength
from aitells.registry import register, threshold_of
from aitells.text import Document, Span

CHATBOT_BOILERPLATE: tuple[str, ...] = (
    "as a large language model",
    "as an ai language model",
    "as of my knowledge cutoff",
    "as of my last knowledge update",
    "certainly! here",
    "here is a revised version",
    "here's a revised version",
    "i can't assist with",
    "i cannot assist with",
    "i cannot fulfill",
    "i hope this helps",
    "let me know if you have any",
    "let me know if you'd like",
    "regenerate response",
    "sure! here",
)

CHATBOT_BOILERPLATE_FR: tuple[str, ...] = (
    "bien sûr ! voici",
    "bien sûr! voici",
    "certainement ! voici",
    "certainement! voici",
    "en tant qu'assistant",
    "en tant qu'ia",
    "en tant qu'intelligence artificielle",
    "en tant que modèle de langage",
    "j'espère que cela répond",
    "j'espère que cela vous aide",
    "j'espère que cela vous aidera",
    "je ne peux pas répondre à cette demande",
    "je ne peux pas vous aider",
    "n'hésitez pas à me",
    "n'hésitez pas si vous",
    "régénérer la réponse",
    "voici une version améliorée",
    "voici une version révisée",
)

_BOILERPLATE_RE = {
    "en": phrase_regex(CHATBOT_BOILERPLATE),
    "fr": phrase_regex(CHATBOT_BOILERPLATE_FR),
}
_BOLD_RE = re.compile(r"\*\*(?=\S)[^*\n]{1,80}?(?<=\S)\*\*")
# A single asterisk on each side; `[^\W_]` is a letter or digit.
_EMPHASIS_RE = re.compile(r"(?<![\w*])\*(?=[^\W_])[^*\n]{1,80}?(?<=\S)\*(?![\w*])")
_HEADING_RE = re.compile(r"^#{1,6}[ \t]+\S.*$", re.MULTILINE)
# Matched against one line; group 1 is the item from its bullet on.
_BULLET_RE = re.compile(r"[ \t]*([-*+][ \t]+\S.*)")

MIN_EM_DASHES = 3
MIN_EM_DASHES_PER_1000_WORDS = 4.0


def _detect_boilerplate(doc: Document) -> list[Finding]:
    return [
        Finding(
            "FMT001",
            m.start(),
            m.end(),
            "Chatbot reply text left in the document.",
        )
        for m in _BOILERPLATE_RE[doc.language].finditer(doc.text)
    ]


def _bullet_items(text: str) -> list[Span]:
    """Bullet lines whose nearest non-blank neighbour is a bullet line too."""
    lines: list[Span | None] = []  # one entry per non-blank line; None if not an item
    offset = 0
    for line in text.split("\n"):
        if line.strip():
            match = _BULLET_RE.fullmatch(line)
            lines.append(Span(offset + match.start(1), offset + len(line)) if match else None)
        offset += len(line) + 1
    return [
        span
        for index, span in enumerate(lines)
        if span is not None
        and (
            (index > 0 and lines[index - 1] is not None)
            or (index + 1 < len(lines) and lines[index + 1] is not None)
        )
    ]


def _detect_markdown(doc: Document) -> list[Finding]:
    candidates = [
        Span(m.start(), m.end())
        for pattern in (_BOLD_RE, _EMPHASIS_RE, _HEADING_RE)
        for m in pattern.finditer(doc.text)
    ]
    candidates += _bullet_items(doc.text)
    return [
        Finding("FMT002", span.start, span.end, "Markdown syntax left in prose.")
        for span in drop_overlaps(candidates)
    ]


def _detect_em_dash_density(doc: Document) -> list[Finding]:
    rate = em_dashes_per_1000_words(doc)
    dashes = doc.text.count(EM_DASH)
    limit = threshold_of("FMT003", doc.language)
    if rate is None or dashes < MIN_EM_DASHES or rate < limit:
        return []
    return [
        Finding(
            "FMT003",
            0,
            len(doc.text),
            f"Heavy em dash use: {dashes} in {len(doc.words)} words, {rate:.1f} per 1000 words "
            f"(flagged from {limit:.1f}).",
        )
    ]


register(
    Signal(
        id="FMT001",
        name="chatbot-boilerplate",
        group=Group.FORMATTING,
        scope=Scope.SPAN,
        strength=Strength.STRONG,
        description=(
            "Text that only makes sense as a chatbot addressing its user, left in "
            "by copy-paste: offers to revise, self-descriptions, knowledge-cutoff "
            "disclaimers."
        ),
        caveat=(
            "Fires on documents that quote or discuss chatbot output, such as a "
            "paper about language models."
        ),
        detect=_detect_boilerplate,
        flagged_examples=("Certainly! Here is the essay.", "I hope this helps!"),
        clean_examples=("Certainly, here is the essay.", "I hope this finds you well."),
        languages=("en", "fr"),
    )
)

register(
    Signal(
        id="FMT002",
        name="markdown-residue",
        group=Group.FORMATTING,
        scope=Scope.SPAN,
        strength=Strength.MODERATE,
        description=(
            "Markdown bold or emphasis markers, heading lines or bullet lines in "
            "text that is meant to be plain prose. Chatbots emit Markdown by default "
            "and it survives pasting."
        ),
        caveat=(
            "Meaningless for documents that are written in Markdown on purpose; "
            "disable the signal for those. Asterisks for emphasis and hyphens for "
            "list items are also old habits of plain-text email, and a list typed "
            "with hyphens in a word processor looks the same once it is a PDF."
        ),
        detect=_detect_markdown,
        flagged_examples=(
            "Some **bold** text.",
            "## Results",
            "# A **b** c",
            "The genus *Drosophila* is used.",
        ),
        clean_examples=(
            "2 ** 3 ** 4",
            "#hashtag",
            "Alleles DRB1*15:01 and DRB1*04:01 differ.",
            "Compute 2 * 3 * 4.",
        ),
        languages=("en", "fr"),
    )
)

register(
    Signal(
        id="FMT003",
        name="em-dash-density",
        group=Group.FORMATTING,
        scope=Scope.DOCUMENT,
        strength=Strength.WEAK,
        description=(
            "Em dashes used much more often than is typical. Current AI systems "
            "favour the em dash for asides and emphasis."
        ),
        caveat=(
            "Many skilled human writers and some house styles use em dashes "
            "heavily. The thresholds are provisional."
        ),
        detect=_detect_em_dash_density,
        measure_id="em_dashes_per_1000_words",
        threshold=MIN_EM_DASHES_PER_1000_WORDS,
        flag_when="at_or_above",
    )
)
