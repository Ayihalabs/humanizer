"""The languages a text can be read in (SPEC section 15)."""

from __future__ import annotations

import pytest

from aitells import analyze
from aitells.languages import (
    COMMON_WORDS,
    LANGUAGES,
    MIN_COMMON_SHARE,
    MIN_WORDS_TO_CHECK,
    Language,
    LanguageError,
    choose,
    describe,
    detect,
)
from aitells.model import Group, Scope, Signal, Strength
from aitells.registry import all_signals, register, threshold_of
from aitells.report import render_text

ENGLISH = "The cat is on the table and it is black. "
FRENCH = "Le chat est sur la table et il est noir. "
GERMAN = "Der Hund liegt unter dem Tisch und er schläft tief. "


def test_the_common_word_lists_share_no_word() -> None:
    assert set(COMMON_WORDS) == set(LANGUAGES)
    assert not COMMON_WORDS["en"] & COMMON_WORDS["fr"]
    assert all(len(words) == 25 for words in COMMON_WORDS.values())


@pytest.mark.parametrize(
    ("text", "code"),
    [
        (ENGLISH, "en"),
        (FRENCH, "fr"),
        (ENGLISH * 10, "en"),
        (FRENCH * 10, "fr"),
        ("", "en"),
        ("12 34 56", "en"),
        ("Bonjour tout le monde", "fr"),
        ("Hello world", "en"),  # no common word of either language: a tie
        ("le the", "en"),  # one each: a tie
        (GERMAN * 10, "en"),  # neither language: read as English
    ],
)
def test_detection(text: str, code: str) -> None:
    assert detect(text) == code
    assert choose(text).code == code


def test_a_few_lookalikes_do_not_make_a_long_text_french() -> None:
    # 60 words, of which 3 are common French words and none a common English one.
    text = "zzz " * 57 + "les des pas"
    assert detect(text) == "en"
    assert detect("zzz zzz les des pas") == "fr"  # too short to check the share


@pytest.mark.parametrize(
    ("text", "asked", "expected"),
    [
        (FRENCH * 10, None, Language("fr", True, True)),
        (ENGLISH * 10, None, Language("en", True, True)),
        (FRENCH * 10, "fr", Language("fr", False, True)),
        (FRENCH * 10, "en", Language("en", False, False)),
        (GERMAN * 10, None, Language("en", True, False)),
        (FRENCH, None, Language("fr", True, None)),  # under 50 words: not checked
        ("", None, Language("en", True, None)),
    ],
)
def test_choosing(text: str, asked: str | None, expected: Language) -> None:
    assert choose(text, asked) == expected


def test_the_share_is_checked_from_fifty_words_and_at_fifteen_percent() -> None:
    assert (MIN_WORDS_TO_CHECK, MIN_COMMON_SHARE) == (50, 0.15)
    fifteen = "the " * 15 + "zzz " * 85
    assert choose(fifteen).matches is True
    fourteen = "the " * 14 + "zzz " * 86
    assert choose(fourteen).matches is False
    assert choose("the " * 7 + "zzz " * 42).matches is None  # 49 words
    assert choose("the " * 7 + "zzz " * 43).matches is False  # 50 words, 14%


def test_an_unknown_language_is_refused() -> None:
    with pytest.raises(LanguageError, match="unknown language 'de'"):
        choose(ENGLISH, "de")
    with pytest.raises(ValueError, match="unknown language"):
        analyze(ENGLISH, language="xx")


def test_the_report_names_the_language() -> None:
    french = analyze(FRENCH * 10)
    assert french.to_dict()["language"] == {"code": "fr", "detected": True, "matches": True}
    assert french.document.language == "fr"
    assert "\nLanguage: French (detected).\n" in render_text(french, "x")
    asked = analyze(FRENCH * 10, language="en")
    assert asked.to_dict()["language"] == {"code": "en", "detected": False, "matches": False}
    listing = render_text(asked, "x")
    assert "Language: English (as asked). Fewer than 15% of the words are common English" in listing
    assert "findings are missing" in listing


def test_describe() -> None:
    assert describe({"code": "fr", "detected": False, "matches": None}) == (
        "Language: French (as asked)."
    )
    assert describe({"code": "en", "detected": True, "matches": True}) == (
        "Language: English (detected)."
    )


def test_only_the_signals_set_for_the_language_are_run() -> None:
    by_id = {signal.id: signal for signal in all_signals()}
    french = analyze(FRENCH * 10)
    assert french.signals_run
    assert all("fr" in by_id[signal_id].languages for signal_id in french.signals_run)
    english = analyze(ENGLISH * 10)
    assert set(english.signals_run) == {
        signal.id for signal in all_signals() if not signal.models and not signal.judges
    }
    assert all("en" in signal.languages for signal in all_signals())


def test_naming_a_signal_that_is_not_set_for_the_language_is_an_error() -> None:
    english_only = next(
        signal.id
        for signal in all_signals()
        if "fr" not in signal.languages and not signal.models and not signal.judges
    )
    with pytest.raises(ValueError, match=f"{english_only} is not set for French text"):
        analyze(FRENCH * 10, only=[english_only])
    assert analyze(FRENCH * 10, only=[english_only], disable=[english_only]).signals_run == ()


class _Judge:
    name = "claude:claude-opus-5-5"
    identity = "test"

    def ask(self, question: str) -> str:  # pragma: no cover - must never be reached
        raise AssertionError("the judge was asked about a French text")


def test_a_judge_is_not_asked_about_a_french_text() -> None:
    with pytest.raises(ValueError, match="tried on English text only"):
        analyze(FRENCH * 10, judge=_Judge())


def _signal(**changes: object) -> Signal:
    fields: dict[str, object] = {
        "id": "LEX900",
        "name": "test",
        "group": Group.LEXICAL,
        "scope": Scope.DOCUMENT,
        "strength": Strength.WEAK,
        "description": "d",
        "caveat": "c",
        "detect": lambda doc: [],
    }
    fields.update(changes)
    return Signal(**fields)  # type: ignore[arg-type]


def test_a_signal_must_name_known_languages() -> None:
    with pytest.raises(ValueError, match="languages must be among"):
        register(_signal(languages=("en", "de")))
    with pytest.raises(ValueError, match="languages must be among"):
        register(_signal(languages=()))


def test_a_threshold_for_a_language_needs_the_signal_set_for_it() -> None:
    measured = {"measure_id": "lexical_variety", "threshold": 0.5, "flag_when": "below"}
    with pytest.raises(ValueError, match="no threshold for 'fr'"):
        register(_signal(**measured, other_thresholds=(("fr", 0.4),)))
    signal = _signal(**measured, languages=("en", "fr"), other_thresholds=(("fr", 0.4),))
    assert signal.threshold_for("en") == 0.5
    assert signal.threshold_for("fr") == 0.4


def test_thresholds_are_looked_up_by_language() -> None:
    for signal in all_signals():
        if signal.threshold is None:
            continue
        for code in signal.languages:
            assert threshold_of(signal.id, code) == signal.threshold_for(code)
    with pytest.raises(ValueError, match="has no threshold"):
        threshold_of("LEX001", "en")
