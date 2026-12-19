"""Content signals: CNT001 vague-attribution, and the judged CNT003 unsupported-claim,
CNT004 formulaic-statement and CNT005 unnamed-source.
"""

from __future__ import annotations

import re

from aitells.judge import TRIED_WITH, reports
from aitells.matching import drop_overlaps
from aitells.model import Finding, Group, Scope, Signal, Strength
from aitells.registry import register
from aitells.text import Document, Span

# The lists that the forms of CNT001 are built from (SPEC section 5.10).
CNT001_LISTS: dict[str, tuple[str, ...]] = {
    "plural sources": (
        "studies",
        "reports",
        "reviews",
        "trials",
        "estimates",
        "researchers",
        "investigators",
        "scientists",
        "scholars",
        "experts",
        "observers",
        "critics",
    ),
    "singular sources": ("research", "work", "evidence", "literature"),
    "own": (
        "our",
        "my",
        "this",
        "these",
        "those",
        "their",
        "his",
        "her",
        "its",
        "present",
        "current",
    ),
    "after a plural source": (
        "show",
        "showed",
        "suggest",
        "suggested",
        "indicate",
        "indicated",
        "demonstrate",
        "demonstrated",
        "reveal",
        "revealed",
        "confirm",
        "confirmed",
        "find",
        "found",
        "report",
        "reported",
        "argue",
        "argued",
        "conclude",
        "concluded",
        "note",
        "noted",
        "agree",
        "believe",
        "say",
    ),
    "after a singular source": (
        "shows",
        "suggests",
        "indicates",
        "demonstrates",
        "reveals",
        "confirms",
        "finds",
        "argues",
    ),
    "after have": (
        "shown",
        "suggested",
        "indicated",
        "demonstrated",
        "revealed",
        "confirmed",
        "found",
        "reported",
        "argued",
        "concluded",
        "noted",
        "established",
        "documented",
        "linked",
        "proposed",
        "highlighted",
        "questioned",
    ),
    "adverbs": (
        "also",
        "already",
        "broadly",
        "clearly",
        "commonly",
        "consistently",
        "currently",
        "frequently",
        "generally",
        "increasingly",
        "largely",
        "long",
        "now",
        "often",
        "previously",
        "recently",
        "repeatedly",
        "traditionally",
        "typically",
        "universally",
        "usually",
        "well",
        "widely",
    ),
    "after been": (
        "reported",
        "shown",
        "suggested",
        "proposed",
        "demonstrated",
        "documented",
        "described",
        "argued",
        "hypothesized",
        "hypothesised",
        "postulated",
        "questioned",
        "implicated",
        "recognized",
        "recognised",
        "noted",
        "thought",
        "believed",
        "assumed",
        "regarded",
        "viewed",
        "linked to",
        "attributed to",
        "associated with",
    ),
    "before to": (
        "thought",
        "believed",
        "known",
        "reported",
        "said",
        "understood",
        "estimated",
        "considered",
    ),
    "after an adverb": (
        "considered",
        "regarded",
        "viewed",
        "recognized",
        "recognised",
        "accepted",
        "acknowledged",
        "believed",
        "thought",
        "held",
        "understood",
        "interpreted",
        "observed",
        "established",
        "documented",
        "agreed",
        "reported",
        "assumed",
    ),
    "after it is": (
        "estimated",
        "believed",
        "thought",
        "known",
        "accepted",
        "recognized",
        "recognised",
        "established",
        "acknowledged",
        "agreed",
        "reported",
        "said",
        "understood",
        "documented",
    ),
    "grades": (
        "growing",
        "increasing",
        "mounting",
        "considerable",
        "substantial",
        "strong",
        "some",
        "emerging",
        "accumulating",
        "ample",
        "good",
        "clear",
        "broad",
        "general",
        "widespread",
        "little",
        "limited",
        "no",
    ),
    "there is": ("evidence", "recognition", "consensus", "agreement"),
    "body of": ("evidence", "literature", "research"),
    "quantities": ("some", "many", "most", "recent", "several"),
    "according to": (
        "experts",
        "studies",
        "estimates",
        "reports",
        "researchers",
        "critics",
        "observers",
        "scientists",
    ),
    "many": ("many", "some", "most"),
    "people say": ("believe", "argue", "say", "think", "claim"),
}


# The lists that the French forms of CNT001 are built from (SPEC section 5.10).
CNT001_LISTS_FR: dict[str, tuple[str, ...]] = {
    "sources": (
        "études",
        "travaux",
        "recherches",
        "séries",
        "auteurs",
        "chercheurs",
        "experts",
        "spécialistes",
        "scientifiques",
        "essais",
        "rapports",
        "enquêtes",
        "publications",
        "cohortes",
        "équipes",
        "observateurs",
    ),
    "source au singulier": ("littérature", "recherche"),
    "propres": (
        "nos",
        "notre",
        "ces",
        "cette",
        "ce",
        "ses",
        "leurs",
        "leur",
        "mes",
        "présente",
        "présent",
    ),
    "après des sources": (
        "montrent",
        "suggèrent",
        "indiquent",
        "rapportent",
        "soulignent",
        "confirment",
        "révèlent",
        "démontrent",
        "concluent",
        "estiment",
        "affirment",
        "pensent",
        "soutiennent",
        "considèrent",
        "décrivent",
        "s'accordent",
    ),
    "après une source": (
        "montre",
        "suggère",
        "indique",
        "rapporte",
        "souligne",
        "confirme",
        "révèle",
        "démontre",
        "décrit",
    ),
    "après ont": (
        "montré",
        "démontré",
        "suggéré",
        "indiqué",
        "rapporté",
        "souligné",
        "confirmé",
        "révélé",
        "conclu",
        "établi",
        "décrit",
        "documenté",
        "noté",
        "proposé",
        "mis en évidence",
    ),
    "adverbes": (
        "actuellement",
        "aujourd'hui",
        "bien",
        "clairement",
        "classiquement",
        "communément",
        "couramment",
        "déjà",
        "désormais",
        "également",
        "fréquemment",
        "généralement",
        "habituellement",
        "largement",
        "récemment",
        "régulièrement",
        "souvent",
        "traditionnellement",
        "unanimement",
        "universellement",
    ),
    "après il a été": (
        "montré",
        "démontré",
        "rapporté",
        "établi",
        "suggéré",
        "décrit",
        "prouvé",
        "avancé",
        "proposé",
        "documenté",
        "souligné",
        "reconnu",
    ),
    "après il est": (
        "établi",
        "admis",
        "reconnu",
        "connu",
        "démontré",
        "rapporté",
        "accepté",
        "estimé",
        "prouvé",
    ),
    "tenu pour": (
        "considéré",
        "reconnu",
        "admis",
        "décrit",
        "rapporté",
        "accepté",
        "perçu",
        "établi",
        "documenté",
        "connu",
    ),
    "rapporté": ("rapporté", "décrit", "documenté", "publié", "retrouvé", "observé"),
    "où": ("dans", "par", "en", "chez"),
    "quantités": (
        "la plupart des",
        "de nombreux",
        "de nombreuses",
        "nombreux",
        "nombreuses",
        "plusieurs",
        "certains",
        "certaines",
        "différents",
        "différentes",
        "diverses",
    ),
    "selon": ("les", "certains", "certaines", "plusieurs", "de nombreux", "de nombreuses"),
    "selon qui": (
        "études",
        "travaux",
        "auteurs",
        "experts",
        "spécialistes",
        "estimations",
        "chercheurs",
        "données de la littérature",
    ),
    "données": ("disponibles", "publiées", "existantes"),
    "de plus en plus": ("d'études", "de travaux", "de preuves", "de données", "d'auteurs"),
    "il existe": ("un consensus", "des preuves", "de plus en plus de preuves"),
    "certains": ("certains", "beaucoup", "d'aucuns"),
    "pensent": ("pensent", "estiment", "affirment", "soutiennent", "considèrent"),
}


def _any(name: str, lists: dict[str, tuple[str, ...]] = CNT001_LISTS) -> str:
    """One entry of a list, the longest first; white space in an entry is any white space."""
    entries = sorted(lists[name], key=lambda entry: (-len(entry), entry))
    return (
        "(?:"
        + "|".join(
            r"\s+".join(re.escape(part).replace("'", "['’]") for part in e.split()) for e in entries
        )
        + ")"
    )


def _fr(name: str) -> str:
    return _any(name, CNT001_LISTS_FR)


def _form(pattern: str) -> re.Pattern[str]:
    """A form under the matching rule of SPEC section 5.2."""
    return re.compile(rf"(?<!\w)(?:{pattern})(?!\w)", re.IGNORECASE)


_S = r"\s+"
_ADV = rf"(?:{_any('adverbs')}{_S}){{1,2}}"
_MAYBE_ADV = rf"(?:{_any('adverbs')}{_S}){{0,2}}"
_SOURCE = rf"(?:{_any('plural sources')}|{_any('singular sources')})"
# `it is also known as` names a thing; it credits nobody.
_AFTER_IT_IS = _any("after it is").replace("known", rf"known(?!{_S}as(?!\w))")

_SOURCE_SAYS = _form(
    rf"{_any('plural sources')}{_S}{_MAYBE_ADV}{_any('after a plural source')}"
    rf"|{_any('singular sources')}{_S}{_MAYBE_ADV}{_any('after a singular source')}"
    rf"|{_SOURCE}{_S}(?:have|has){_S}{_MAYBE_ADV}{_any('after have')}"
)
_OTHER_FORMS = (
    _form(rf"(?:has|have){_S}{_MAYBE_ADV}been{_S}{_any('after been')}"),
    _form(rf"(?:is|are){_S}{_MAYBE_ADV}{_any('before to')}{_S}to"),
    _form(rf"(?:is|are){_S}{_ADV}{_any('after an adverb')}"),
    _form(rf"it{_S}is{_S}{_MAYBE_ADV}{_AFTER_IT_IS}"),
    _form(
        rf"there{_S}is{_S}(?:a{_S})?(?:{_any('grades')}{_S})?{_any('there is')}"
        rf"|body{_S}of{_S}{_any('body of')}"
        rf"|according{_S}to{_S}(?:{_any('quantities')}{_S})?{_any('according to')}"
        rf"|{_any('many')}{_S}{_any('people say')}"
    ),
)
_OWN_RE = re.compile(rf"(?<!\w){_any('own')}{_S}$", re.IGNORECASE)

# French. A past participle may carry the endings of gender and number.
_ES = r"(?:e|s|es)?"
_ADV_FR = rf"(?:{_fr('adverbes')}{_S}){{1,2}}"
_MAYBE_ADV_FR = rf"(?:{_fr('adverbes')}{_S}){{0,2}}"
# Up to two words may stand between a source and what it says: `études récentes`.
_QUALIFIED = r"(?:\s+[^\W\d_]+){0,2}?"
_SOURCE_SAYS_FR = _form(
    rf"{_fr('sources')}{_QUALIFIED}{_S}{_MAYBE_ADV_FR}{_fr('après des sources')}"
    rf"|{_fr('source au singulier')}{_QUALIFIED}{_S}{_MAYBE_ADV_FR}{_fr('après une source')}"
    rf"|(?:{_fr('sources')}|{_fr('source au singulier')}){_QUALIFIED}{_S}(?:ont|a){_S}"
    rf"{_MAYBE_ADV_FR}{_fr('après ont')}"
)
# The other French forms, by the letter SPEC section 5.10 gives each.
FORMS_FR: dict[str, re.Pattern[str]] = {
    "b": _form(rf"il{_S}a{_S}{_MAYBE_ADV_FR}été{_S}{_MAYBE_ADV_FR}{_fr('après il a été')}"),
    "c": _form(rf"il{_S}est{_S}{_MAYBE_ADV_FR}{_fr('après il est')}(?={_S}qu(?:e(?!\w)|['’]))"),
    "d": _form(
        rf"{_ADV_FR}{_fr('tenu pour')}{_ES}"
        rf"|(?:est|sont){_S}{_fr('tenu pour')}{_ES}{_S}comme"
    ),
    "e": _form(rf"la{_S}littérature"),
    "f": _form(rf"{_fr('quantités')}{_S}{_fr('sources')}"),
    "g": _form(rf"{_fr('rapporté')}{_ES}{_S}{_fr('où')}{_S}(?:{_fr('quantités')}|d['’]autres)"),
    "h": _form(
        rf"selon{_S}{_fr('selon')}{_S}{_fr('selon qui')}"
        rf"|données{_S}{_fr('données')}"
        rf"|de{_S}plus{_S}en{_S}plus{_S}{_fr('de plus en plus')}"
        rf"|nombre{_S}croissant{_S}{_fr('de plus en plus')}"
        rf"|il{_S}existe{_S}{_fr('il existe')}"
        rf"|{_fr('certains')}{_S}{_fr('pensent')}"
    ),
}
_OTHER_FORMS_FR = tuple(FORMS_FR.values())
_OWN_RE_FR = re.compile(rf"(?<!\w){_fr('propres')}{_S}$", re.IGNORECASE)

# Per language: the form that names a kind of source, the other forms, and what
# marks the writer's own work just before a source.
_FORMS = {
    "en": (_SOURCE_SAYS, _OTHER_FORMS, _OWN_RE),
    "fr": (_SOURCE_SAYS_FR, _OTHER_FORMS_FR, _OWN_RE_FR),
}

_CITATION_RE = re.compile(
    r"\[\d+(?:\s*[,–-]\s*\d+)*\]"  # [3], [1, 2], [4-6]
    r"|\([^()]*\b(?:1[5-9]|20)\d{2}[a-z]?\b[^()]*\)"  # (Walker, 2017), (2020a)
    r"|https?://"
    r"|\bdoi:"
    # A superscript citation as it stands in text taken from a PDF: formation12. or formation.12,13
    r"|(?:(?<=[a-zà-öø-ÿœ]{3})|(?<=[a-zà-öø-ÿœ)\]”’»\"'][.,;:])|(?<=[)\]”’»\"']))"
    r"\d{1,3}(?:[,–-]\d{1,3})*(?![\w%]|[.,]\d)",
)
_DOI_RE = re.compile(r"\bdoi:", re.IGNORECASE)


def _cited(text: str, start: int, end: int) -> bool:
    """Whether ``text[start:end]`` has a citation marker (SPEC section 5.10)."""
    return bool(_CITATION_RE.search(text, start, end) or _DOI_RE.search(text, start, end))


def _detect_vague_attribution(doc: Document) -> list[Finding]:
    source_says, other_forms, own = _FORMS[doc.language]
    spans = [
        Span(m.start(), m.end())
        for m in source_says.finditer(doc.text)
        # `our studies show` is the writer's own work, not an unnamed source.
        if not own.search(doc.text, max(0, m.start() - 40), m.start())
    ]
    for form in other_forms:
        spans.extend(Span(m.start(), m.end()) for m in form.finditer(doc.text))
    findings = []
    for span in drop_overlaps(spans):
        sentence = doc.sentence_at(span.start)
        if sentence is not None and _cited(doc.text, sentence.start, sentence.end):
            continue
        findings.append(
            Finding(
                "CNT001",
                span.start,
                span.end,
                "A claim is attributed to unnamed sources, with no citation in the sentence.",
            )
        )
    return findings


register(
    Signal(
        id="CNT001",
        name="vague-attribution",
        group=Group.CONTENT,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "A statement credited to studies, experts or common opinion that it does "
            "not name: 'studies have shown', 'it has been reported', 'is widely "
            "considered'. AI systems produce the shape of a sourced claim without a "
            "source."
        ),
        caveat=(
            "People write these too, usually with a citation in the sentence, which "
            "suppresses the finding. A citation in the next sentence is not seen, and "
            "an abstract or a news report carries none. In research-article "
            "Introductions this was found in 27 of 34 AI-written texts and 7 of 34 "
            "human-written ones, and in French research-article Discussions in 29 of "
            "30 and 12 of 30; the AI texts were written with no sources at hand."
        ),
        detect=_detect_vague_attribution,
        flagged_examples=(
            "Studies show that sleep matters.",
            "Experts say so. See https://example.org for more.",
            "It has been reported that rats swim.",
            "Sleep is widely thought to matter.",
            "There is growing evidence that rats swim.",
        ),
        clean_examples=(
            "Studies show that sleep matters [2].",
            "Studies show that sleep matters (Walker, 2017).",
            "Studies show that sleep matters.12",
            "Our studies show this.",
            "It is also known as the brown rat.",
        ),
        languages=("en", "fr"),
    )
)


register(
    Signal(
        id="CNT003",
        name="unsupported-claim",
        group=Group.CONTENT,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "A claim about the world that a careful reader would want evidence for, "
            "made with no figure, example, method or source beside it. A language "
            "model, acting as judge, points these out."
        ),
        caveat=(
            "People write such claims too: in the texts this was tried on, the "
            "judge found them in most human-written ones, about half as often. "
            "The judge is a model and can be wrong; its reason is shown so that "
            "it can be checked."
        ),
        detect=reports("CNT003", "unsupported", "A claim with no evidence beside it."),
        judges=TRIED_WITH,
    )
)

register(
    Signal(
        id="CNT004",
        name="formulaic-statement",
        group=Group.CONTENT,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "A sentence whose only job is to announce or sum up what the text does, "
            "in stock terms. A language model, acting as judge, points these out."
        ),
        caveat=(
            "Academic writing has many of these whoever writes it: in the texts "
            "this was tried on, the judge found one in a third of the human-written "
            "ones. The judge is a model and can be wrong; its reason is shown so "
            "that it can be checked."
        ),
        detect=reports("CNT004", "formulaic", "A stock sentence about the text itself."),
        judges=TRIED_WITH,
    )
)

register(
    Signal(
        id="CNT005",
        name="unnamed-source",
        group=Group.CONTENT,
        scope=Scope.SPAN,
        strength=Strength.WEAK,
        description=(
            "A statement credited to people or work that the sentence does not name "
            "or cite: 'studies have shown', 'it has been reported'. A language model, "
            "acting as judge, points these out in whatever words they come; CNT001 "
            "finds the common forms of them without a judge."
        ),
        caveat=(
            "In the texts this was tried on, the judge found one in 23 of 30 "
            "AI-written texts and in 5 of 32 human-written ones. The AI texts were "
            "written with no sources at hand, so they had nothing to cite; a text "
            "written with its sources can have fewer. A source named in the next "
            "sentence can be missed. The judge is a model and can be wrong; its "
            "reason is shown so that it can be checked."
        ),
        detect=reports(
            "CNT005", "unnamed_source", "A statement credited to a source that is not named."
        ),
        judges=TRIED_WITH,
    )
)
