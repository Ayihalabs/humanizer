"""The heading-line test for formats without heading markup (SPEC section 9.3)."""

from __future__ import annotations

import re

from aitells.text import WORD_RE

MAX_HEADING_WORDS = 12

KNOWN_HEADINGS_FR = frozenset(
    {
        "résumé",
        "contexte",
        "état de l'art",
        "travaux connexes",
        "revue de la littérature",
        "méthode",
        "méthodes",
        "méthodologie",
        "matériel et méthodes",
        "matériels et méthodes",
        "patients et méthodes",
        "résultats",
        "résultats et discussion",
        "limites",
        "conclusion et perspectives",
        "perspectives",
        "remerciements",
        "conflits d'intérêts",
        "contributions des auteurs",
        "références",
        "références bibliographiques",
        "bibliographie",
        "annexe",
        "annexes",
    }
)

# A paper's language is not known while its headings are being found, so the
# titles of every language count in every paper.
KNOWN_HEADINGS = KNOWN_HEADINGS_FR | frozenset(
    {
        "abstract",
        "introduction",
        "background",
        "related work",
        "literature review",
        "method",
        "methods",
        "methodology",
        "materials and methods",
        "experiments",
        "experimental setup",
        "evaluation",
        "results",
        "results and discussion",
        "discussion",
        "limitations",
        "conclusion",
        "conclusions",
        "conclusion and future work",
        "future work",
        "acknowledgements",
        "acknowledgments",
        "references",
        "bibliography",
        "works cited",
        "reference list",
        "literature cited",
        "appendix",
    }
)

REFERENCE_HEADINGS = frozenset(
    {
        "references",
        "bibliography",
        "works cited",
        "reference list",
        "literature cited",
        "références",
        "références bibliographiques",
        "bibliographie",
    }
)

# What a float's label begins with, in a regular expression that ignores case.
FLOAT_WORDS = (
    r"(?:figure|fig\.?|table|tableau|scheme|schéma|listing|algorithm|algorithme|graphique)"
)
# A float's number: digits, or a Roman numeral in capitals.
FLOAT_NUMBER = r"(?:\d+|(?-i:[IVXL]+)(?![^\W_]))"

_UPPER = "A-ZÀ-ÖØ-Þ"
_NUMBER = r"\d{1,2}(?:\.\d{1,2}){0,3}"
_NUMBERED_RE = re.compile(rf"({_NUMBER})\.?\s+[{_UPPER}]")
_ROMAN_RE = re.compile(rf"[IVX]{{1,5}}\.\s+[{_UPPER} \-&'’]+")
_NUMBER_PREFIX_RE = re.compile(rf"(?:{_NUMBER}\.?|[IVX]{{1,5}}\.)\s+")


def heading_level(line: str) -> int:
    """The level of ``line`` if it is a heading line, else 0."""
    text = line.strip()
    if not text or "\n" in text or text[-1] in ".,;":
        return 0
    if len(WORD_RE.findall(text)) > MAX_HEADING_WORDS:
        return 0
    numbered = _NUMBERED_RE.match(text)
    if numbered:
        return numbered.group(1).count(".") + 1
    if _ROMAN_RE.fullmatch(text):
        return 1
    if _plain(_strip_colon(text)) in KNOWN_HEADINGS:
        return 1
    return 0


def bare_title(text: str) -> str:
    """A heading's text in lower case, without section number or trailing colon."""
    text = text.strip()
    prefix = _NUMBER_PREFIX_RE.match(text)
    if prefix:
        text = text[prefix.end() :]
    return _plain(_strip_colon(text))


def _plain(title: str) -> str:
    """Lower case, with the typographic apostrophe as the plain one."""
    return title.lower().replace("’", "'")


def _strip_colon(text: str) -> str:
    return text[:-1].rstrip() if text.endswith(":") else text
