"""Document-level measurements (SPEC section 12).

A measure is always computed and reported. Document signals that are backed
by a measure call the same function, so the number in a finding and the number
in the measurements table cannot disagree.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from statistics import fmean, pstdev

from aitells.matching import phrase_regex
from aitells.predict import is_expected, lettered
from aitells.text import Document

MIN_SENTENCES_FOR_VARIATION = 10
MIN_PARAGRAPHS_FOR_VARIATION = 6
MIN_WORDS_FOR_RATES = 200
SHORT_SENTENCE_MAX_WORDS = 7
VARIETY_WINDOW = 100
EM_DASH = "—"

HEDGES: tuple[str, ...] = (
    "appear to",
    "appears to",
    "arguably",
    "could",
    "generally",
    "in many cases",
    "in some cases",
    "largely",
    "likely",
    "may",
    "might",
    "often",
    "perhaps",
    "possibly",
    "potentially",
    "relatively",
    "seem to",
    "seems to",
    "somewhat",
    "tend to",
    "tends to",
    "to some extent",
    "typically",
    "usually",
)
HEDGES_FR: tuple[str, ...] = (
    "a priori",
    "dans certains cas",
    "dans une certaine mesure",
    "éventuellement",
    "généralement",
    "habituellement",
    "il semble",
    "il semblerait",
    "parfois",
    "peut-être",
    "possiblement",
    "potentiellement",
    "pourrait",
    "pourraient",
    "probablement",
    "relativement",
    "semble",
    "semblent",
    "souvent",
    "tend à",
    "tendent à",
    "vraisemblablement",
)
_HEDGES_RE = {"en": phrase_regex(HEDGES), "fr": phrase_regex(HEDGES_FR)}


@dataclass(frozen=True, slots=True)
class Measure:
    id: str
    name: str
    reading: str  # one line on how to read the value
    needs: str  # what the text must have for the value to exist
    unit: str  # shown after the value; may be empty
    digits: int  # decimals in reports
    compute: Callable[[Document], float | None]


def mean_sentence_length(doc: Document) -> float | None:
    counts = doc.sentence_word_counts
    return fmean(counts) if counts else None


def sentence_length_cv(doc: Document) -> float | None:
    counts = doc.sentence_word_counts
    if len(counts) < MIN_SENTENCES_FOR_VARIATION:
        return None
    return pstdev(counts) / fmean(counts)


def short_sentence_share(doc: Document) -> float | None:
    counts = doc.sentence_word_counts
    if len(counts) < MIN_SENTENCES_FOR_VARIATION:
        return None
    return sum(1 for count in counts if count <= SHORT_SENTENCE_MAX_WORDS) / len(counts)


def paragraph_length_cv(doc: Document) -> float | None:
    counts = doc.paragraph_word_counts
    if len(counts) < MIN_PARAGRAPHS_FOR_VARIATION:
        return None
    return pstdev(counts) / fmean(counts)


def lexical_variety(doc: Document) -> float | None:
    """Moving-average type-token ratio over windows of VARIETY_WINDOW words."""
    words = [doc.text[w.start : w.end].lower() for w in doc.words]
    if len(words) < MIN_WORDS_FOR_RATES:
        return None
    window = Counter(words[:VARIETY_WINDOW])
    distinct_total = len(window)
    for leaving, entering in zip(words, words[VARIETY_WINDOW:], strict=False):
        window[leaving] -= 1
        if not window[leaving]:
            del window[leaving]
        window[entering] += 1
        distinct_total += len(window)
    windows = len(words) - VARIETY_WINDOW + 1
    return distinct_total / windows / VARIETY_WINDOW


def count_hedges(doc: Document) -> int:
    count = 0
    for match in _HEDGES_RE[doc.language].finditer(doc.text):
        if doc.language == "en" and match.group() == "May":
            sentence = doc.sentence_at(match.start())
            if sentence is None or sentence.start != match.start():
                continue  # the month, mid-sentence
        count += 1
    return count


def hedges_per_1000_words(doc: Document) -> float | None:
    words = len(doc.words)
    if words < MIN_WORDS_FOR_RATES:
        return None
    return count_hedges(doc) / words * 1000


def expected_word_share(doc: Document) -> float | None:
    """Share of words among the language model's best guesses (SPEC section 13)."""
    scores = lettered(doc)
    if scores is None or len(scores) < MIN_WORDS_FOR_RATES:
        return None
    return sum(1 for item in scores if is_expected(item)) / len(scores)


def unsupported_per_1000_words(doc: Document) -> float | None:
    """Claims a judge found stated without evidence, per 1000 words (SPEC section 14)."""
    reading = doc.reading
    words = len(doc.words)
    if reading is None or "claims" in reading.unanswered or words < MIN_WORDS_FOR_RATES:
        return None  # with a part unanswered the rate would be too low
    found = sum(1 for passage in reading.passages if passage.category == "unsupported")
    return found / words * 1000


def em_dashes_per_1000_words(doc: Document) -> float | None:
    words = len(doc.words)
    if words < MIN_WORDS_FOR_RATES:
        return None
    return doc.text.count(EM_DASH) / words * 1000


MEASURES: tuple[Measure, ...] = (
    Measure(
        id="mean_sentence_length",
        name="Mean sentence length",
        reading="Average number of words per sentence. Context for the rhythm measures below.",
        needs="at least 1 sentence",
        unit="words",
        digits=1,
        compute=mean_sentence_length,
    ),
    Measure(
        id="sentence_length_cv",
        name="Sentence length variation",
        reading="How much sentence lengths differ from one another. Lower means more uniform.",
        needs="at least 10 sentences",
        unit="",
        digits=2,
        compute=sentence_length_cv,
    ),
    Measure(
        id="short_sentence_share",
        name="Short sentences",
        reading="Share of sentences with 7 words or fewer. Lower means fewer short sentences.",
        needs="at least 10 sentences",
        unit="",
        digits=2,
        compute=short_sentence_share,
    ),
    Measure(
        id="paragraph_length_cv",
        name="Paragraph length variation",
        reading="How much paragraph lengths differ from one another. Lower means more uniform.",
        needs="at least 6 paragraphs",
        unit="",
        digits=2,
        compute=paragraph_length_cv,
    ),
    Measure(
        id="lexical_variety",
        name="Lexical variety",
        reading="Share of distinct words in a moving 100-word window. Lower means more repetition.",
        needs="at least 200 words",
        unit="",
        digits=2,
        compute=lexical_variety,
    ),
    Measure(
        id="hedges_per_1000_words",
        name="Hedging words",
        reading="Softening words such as may, might, often, typically. Higher means more hedging.",
        needs="at least 200 words",
        unit="per 1000 words",
        digits=1,
        compute=hedges_per_1000_words,
    ),
    Measure(
        id="em_dashes_per_1000_words",
        name="Em dashes",
        reading="Higher means heavier use. Flagged only when there are at least 3.",
        needs="at least 200 words",
        unit="per 1000 words",
        digits=1,
        compute=em_dashes_per_1000_words,
    ),
    Measure(
        id="expected_word_share",
        name="Expected words",
        reading="Share of words among a language model's five best guesses. Higher means "
        "more predictable wording.",
        needs="at least 200 words and a language model",
        unit="",
        digits=2,
        compute=expected_word_share,
    ),
    Measure(
        id="unsupported_per_1000_words",
        name="Unsupported claims",
        reading="Claims a judge found stated with no evidence beside them. Higher means more.",
        needs=(
            "at least 200 words and a judge that answered the question about claims "
            "for all of the text"
        ),
        unit="per 1000 words",
        digits=1,
        compute=unsupported_per_1000_words,
    ),
)

_BY_ID = {measure.id: measure for measure in MEASURES}

FLAG_WHEN = ("below", "at_or_above")


def get_measure(measure_id: str) -> Measure:
    try:
        return _BY_ID[measure_id]
    except KeyError:
        raise ValueError(f"unknown measurement: {measure_id!r}") from None


def crosses(value: float, threshold: float, flag_when: str) -> bool:
    """Whether ``value`` is on the flagged side of ``threshold``."""
    return value < threshold if flag_when == "below" else value >= threshold
