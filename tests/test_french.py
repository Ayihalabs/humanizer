"""French: the rows of the spec's French tables (SPEC sections 2, 5, 9 and 15)."""

from __future__ import annotations

import pytest

from aitells import analyze
from aitells.measures import HEDGES_FR, count_hedges
from aitells.paper.build import apply_exclusions
from aitells.paper.headings import heading_level
from aitells.paper.model import BlockKind, RawBlock
from aitells.text import ABBREVIATIONS_FR, ELIDED_FR, Document


def words(text: str, language: str = "fr") -> list[str]:
    doc = Document(text, language)
    return [text[span.start : span.end] for span in doc.words]


def sentences(text: str, language: str = "fr") -> list[str]:
    doc = Document(text, language)
    return [text[span.start : span.end] for span in doc.sentences]


def found(text: str, signal_id: str) -> list[str]:
    report = analyze(text, only=[signal_id], language="fr")
    return [text[finding.start : finding.end] for finding in report.findings]


# --- section 2.2 -----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("l'étude", ["l", "étude"]),
        ("Qu'il vienne", ["Qu", "il", "vienne"]),
        ("aujourd'hui", ["aujourd'hui"]),
        ("c'est-à-dire", ["c", "est-à-dire"]),
        ("presqu'île", ["presqu'île"]),
        ("a-t-il", ["a-t-il"]),
        ("l’étude", ["l", "étude"]),
        (
            "jusqu'à lorsqu'il puisqu'on quoiqu'il",
            ["jusqu", "à", "lorsqu", "il", "puisqu", "on", "quoiqu", "il"],
        ),
        (
            "d'un s'il n'est j'ai m'a t'a",
            ["d", "un", "s", "il", "n", "est", "j", "ai", "m", "a", "t", "a"],
        ),
    ],
)
def test_french_words(text: str, expected: list[str]) -> None:
    assert words(text) == expected


def test_the_elided_forms_split_only_in_french() -> None:
    assert words("l'étude qu'il", "en") == ["l'étude", "qu'il"]
    assert len(ELIDED_FR) == 13
    assert Document("l'étude de l'effet", "fr").count_words(0, 18) == 5
    assert Document("l'étude de l'effet", "en").count_words(0, 18) == 3


# --- section 2.3 -----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("M. Dupont a mesuré 3,5 mg par jour. Il est parti.", 2),
        ("Est-ce vrai ? Oui ! C'est le cas.", 3),
        ("Il a dit « stop. » Puis il est parti.", 2),
        ("Voir la fig. 2 et le tab. 3, p. 12. La suite est claire.", 2),
        ("Selon Diallo et al. la prévalence est de 12 %. Cf. le tableau.", 2),
    ],
)
def test_french_sentences(text: str, count: int) -> None:
    assert len(sentences(text)) == count


def test_a_closing_guillemet_stays_with_its_sentence() -> None:
    assert sentences("Il a dit « stop. » Puis il est parti.") == [
        "Il a dit « stop. »",
        "Puis il est parti.",
    ]
    assert sentences("Il a dit « stop. » Puis rien.")[0].endswith("»")
    # In English the guillemet is not a closing character.
    assert sentences("Il a dit « stop. » Puis il est parti.", "en")[1].startswith("»")


@pytest.mark.parametrize("token", sorted(ABBREVIATIONS_FR))
def test_french_abbreviations_do_not_end_a_sentence(token: str) -> None:
    assert len(sentences(f"Voir {token}. la suite du texte.")) == 1


def test_the_french_abbreviations_are_the_spec_list() -> None:
    assert len(ABBREVIATIONS_FR) == 24
    assert len(sentences("Voir tab. la suite.", "en")) == 2  # not an English abbreviation


# --- section 5.5: STR001 ---------------------------------------------------


@pytest.mark.parametrize(
    ("text", "excerpt"),
    [
        (
            "Cette approche est non seulement rapide, mais aussi fiable.",
            "non seulement rapide, mais aussi",
        ),
        (
            "Ce n'est pas seulement une question de coût, mais de qualité.",
            "pas seulement une question de coût, mais",
        ),
        ("Ce n'est pas un bug, c'est une fonctionnalité.", "Ce n'est pas un bug, c'est"),
        (
            "Il ne s'agit pas d'un simple outil, mais d'un partenaire.",
            "Il ne s'agit pas d'un simple outil, mais",
        ),
        (
            "Ce n'est pas un bug. C'est une fonctionnalité.",
            "Ce n'est pas un bug. C'est une fonctionnalité.",
        ),
        (
            "Il ne s'agit pas d'un outil. Il s'agit d'un partenaire.",
            "Il ne s'agit pas d'un outil. Il s'agit d'un partenaire.",
        ),
    ],
)
def test_french_negative_parallelism_is_flagged(text: str, excerpt: str) -> None:
    assert found(text, "STR001") == [excerpt]


@pytest.mark.parametrize(
    "text",
    [
        "Il ne pleut pas aujourd'hui.",
        "Elle n'était pas seulement en retard.",
        "Ce n'est pas un bug. Ce n'est pas non plus une fonctionnalité.",
        "Il n'est pas malade, il est fatigué.",
        "Le traitement n'est pas efficace, mais il est bien toléré.",
    ],
)
def test_french_text_that_is_not_negative_parallelism(text: str) -> None:
    assert found(text, "STR001") == []


# --- section 5.7: FMT001 ---------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Bien sûr ! Voici le texte demandé.",
        "Bien sûr! Voici le texte demandé.",
        "En tant que modèle de langage, je ne peux pas le savoir.",
        "En tant qu’IA, je reste prudent.",
        "J'espère que cela vous aide !",
        "N'hésitez pas à me demander des précisions.",
    ],
)
def test_french_chatbot_text_is_flagged(text: str) -> None:
    assert len(found(text, "FMT001")) == 1


@pytest.mark.parametrize(
    "text",
    [
        "Bien sûr, voici le texte demandé.",
        "J'espère que vous allez bien.",
        "N'hésitez pas à consulter un médecin.",
        "En tant que médecin, il reste prudent.",
    ],
)
def test_french_text_that_is_not_chatbot_text(text: str) -> None:
    assert found(text, "FMT001") == []


# --- section 12: hedging words ---------------------------------------------


def test_french_hedging_words_are_counted() -> None:
    text = "Cela pourrait être vrai. Il semble que oui, et c'est probablement souvent le cas."
    assert count_hedges(Document(text, "fr")) == 4
    assert count_hedges(Document("Le mois de mai est doux. May it be so.", "fr")) == 0
    assert len(HEDGES_FR) == len(set(HEDGES_FR)) == 22
    for hedge in HEDGES_FR:
        assert count_hedges(Document(f"Ici, {hedge} là.", "fr")) >= 1


# --- section 9.3 -----------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "level"),
    [
        ("Matériel et méthodes", 1),
        ("2. Étude de cas", 1),
        ("II. MÉTHODES", 1),
        ("Conflits d’intérêts", 1),
        ("Résumé", 1),
        ("Références :", 1),
        ("3.1 Évaluation clinique", 2),
        ("Les résultats sont bons.", 0),
        ("Notre approche", 0),
    ],
)
def test_french_heading_lines(line: str, level: int) -> None:
    assert heading_level(line) == level


# --- section 9.8 -----------------------------------------------------------


def _reasons(*blocks: RawBlock) -> list[str]:
    return [
        block.reason if block.kind is BlockKind.EXCLUDED else ""
        for block in apply_exclusions(list(blocks))
    ]


def _paragraph(text: str) -> RawBlock:
    return RawBlock(BlockKind.PARAGRAPH, text)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Tableau 1 : répartition des patients.", "caption"),
        ("Tableau II: caractéristiques.", "caption"),
        ("Tableau I montre les résultats.", ""),
        ("Fig 2: scores", ""),
        ("Table in the kitchen.", ""),
        ("Figure 3. Courbe de survie.", "caption"),
        ("Schéma 1 : protocole de l'étude.", "caption"),
        ("Graphique 2 : évolution des cas.", "caption"),
        ("Table IV. Values by group.", "caption"),
    ],
)
def test_captions_with_french_labels_and_roman_numbers(text: str, reason: str) -> None:
    assert _reasons(_paragraph(text)) == [reason]


@pytest.mark.parametrize(
    "title", ["Références", "Références bibliographiques", "Bibliographie", "5. Références :"]
)
def test_a_french_reference_list_is_excluded(title: str) -> None:
    blocks = [
        RawBlock(BlockKind.HEADING, title, level=1),
        _paragraph("1. Diallo A. Un article. 2015."),
        RawBlock(BlockKind.HEADING, "Annexe", level=1),
        _paragraph("Ce texte suit la liste."),
    ]
    assert _reasons(*blocks) == ["", "references", "", ""]


# --- sections 5.3 and 5.4: the French lists ---------------------------------


@pytest.mark.parametrize(
    ("text", "signal_id", "count"),
    [
        ("Une approche holistique et novatrice.", "LEX001", 2),
        ("Ce point est primordial.", "LEX001", 1),
        ("Une approche globale et nouvelle.", "LEX001", 0),
        ("Les innovateurs sont rares.", "LEX001", 0),
        ("Il est important de noter la date.", "LEX002", 1),
        ("Il convient\nde souligner ce point.", "LEX002", 1),
        ("Ce travail ouvre la voie à d’autres études.", "LEX002", 1),
        ("Un secteur en constante évolution joue un rôle clé.", "LEX002", 2),
        ("Il est important.", "LEX002", 0),
        ("La voie est ouverte.", "LEX002", 0),
    ],
)
def test_french_stock_words_and_phrases(text: str, signal_id: str, count: int) -> None:
    assert len(found(text, signal_id)) == count


def test_french_lists_are_not_used_on_english_text() -> None:
    text = "Une approche holistique. Il est important de noter la date."
    assert analyze(text, only=["LEX001", "LEX002"], language="en").findings == ()
    english = "We delve into it. It is important to note the date."
    assert analyze(english, only=["LEX001", "LEX002"], language="fr").findings == ()
    assert found("Ce travail ouvre la voie.", "LEX002") == ["ouvre la voie"]


# --- section 5.10: CNT001 --------------------------------------------------


@pytest.mark.parametrize(
    ("text", "excerpts"),
    [
        ("Plusieurs études ont montré que le sommeil compte.", ["Plusieurs études"]),
        ("Les études montrent que le sommeil compte.", ["études montrent"]),
        (
            "Des études récentes ont clairement montré cet effet.",
            ["études récentes ont clairement montré"],
        ),
        ("Les études montrent que le sommeil compte [2].", []),
        ("Les études montrent que le sommeil compte (Diallo, 2015).", []),
        ("Nos études montrent ce résultat.", []),
        ("Ces travaux ont montré ce résultat.", []),
        ("La littérature rapporte des taux variables.", ["La littérature"]),
        ("Il a été démontré que les rats nagent.", ["Il a été démontré"]),
        (
            "Il a déjà été clairement établi que les rats nagent.",
            ["Il a déjà été clairement établi"],
        ),
        ("Il est bien établi que les rats nagent.", ["Il est bien établi"]),
        ("Il est connu pour sa rigueur.", []),
        ("Ce risque est bien documenté.", ["bien documenté"]),
        ("Ce risque est documenté.", []),
        ("Elle est reconnue comme une cause majeure.", ["est reconnue comme"]),
        ("Les valeurs classiquement admises sont plus basses.", ["classiquement admises"]),
        ("Ce taux est conforme aux données de la littérature.", ["la littérature"]),
        ("Ce constat rejoint de nombreux travaux.", ["de nombreux travaux"]),
        ("Ce résultat concorde avec la plupart des études publiées.", ["la plupart des études"]),
        ("Ce taux est proche de celui rapporté dans d'autres pays.", ["rapporté dans d'autres"]),
        ("Cette fréquence a été observée dans plusieurs séries.", ["observée dans plusieurs"]),
        ("Une anémie a été observée dans notre série.", []),
        ("Selon les experts, le risque augmente.", ["Selon les experts"]),
        ("Selon Diallo, le risque augmente.", []),
        ("Les données disponibles suggèrent une hausse.", ["données disponibles"]),
        ("De plus en plus d'études le confirment.", ["De plus en plus d'études"]),
        ("Il existe un consensus sur ce point.", ["Il existe un consensus"]),
        ("Certains pensent le contraire.", ["Certains pensent"]),
        ("D'autres auteurs ont exploré cette piste.", []),
        ("Plusieurs patients ont été perdus de vue.", []),
        ("Aucun décès n'a été rapporté dans notre série.", []),
        ("Les études montrent que le sommeil compte.12", []),
        ("Les données publiées le confirment12.", []),
    ],
)
def test_french_unnamed_sources(text: str, excerpts: list[str]) -> None:
    assert found(text, "CNT001") == excerpts


def test_an_attached_number_after_an_accented_letter_is_a_citation() -> None:
    assert found("Les études montrent que ces données12 comptent.", "CNT001") == []
    assert found("Les études montrent, « dit-il ».3 Fin.", "CNT001") == []
    # The same holds in English text.
    report = analyze("Studies show it in the café12.", only=["CNT001"], language="en")
    assert report.findings == ()


def test_the_english_forms_are_not_used_on_french_text() -> None:
    assert found("Studies show that sleep matters.", "CNT001") == []
    report = analyze("Les études montrent cela.", only=["CNT001"], language="en")
    assert report.findings == ()


# --- sections 5.11 and 5.13: thresholds ------------------------------------

_DIFFERENT = [a + b + c for a in "bdfghjklmnprstv" for b in "aeiou" for c in "nst"]


def _cycle(different: int, words: int) -> str:
    """A cycle of 100 words, `different` of them different, repeated to `words` words."""
    cycle = [_DIFFERENT[index % different] for index in range(100)]
    return " ".join(cycle[index % 100] for index in range(words))


@pytest.mark.parametrize(
    ("different", "language", "flagged"),
    [
        (77, "fr", True),
        (75, "fr", True),  # lexical variety exactly 0.75
        (74, "fr", False),
        (75, "en", False),
        (77, "en", False),
        (78, "en", True),
    ],
)
def test_lexical_variety_has_a_french_threshold(
    different: int, language: str, flagged: bool
) -> None:
    report = analyze(_cycle(different, 300), only=["STA004"], language=language)
    assert bool(report.findings) is flagged
    row = next(m for m in report.to_dict()["measurements"] if m["id"] == "lexical_variety")
    assert row["threshold"] == (0.75 if language == "fr" else 0.78)
    assert row["flagged"] is flagged
    if flagged:
        limit = "0.75" if language == "fr" else "0.78"
        assert f"(flagged from {limit})" in report.findings[0].message


def test_uniform_paragraphs_are_flagged_in_french_at_the_same_threshold() -> None:
    def paragraphs(lengths: list[int]) -> str:
        return "\n\n".join(" ".join(["mot"] * length) for length in lengths)

    assert found(paragraphs([50] * 6), "STR005") != []
    assert found(paragraphs([35, 65] * 3), "STR005") == []  # coefficient exactly 0.30
    assert found(paragraphs([36, 65] * 3), "STR005") != []
    assert found(paragraphs([50] * 5), "STR005") == []


@pytest.mark.parametrize("signal_id", ["STR002", "STR006", "FMT003", "STA001", "STA005"])
def test_signals_that_are_not_set_for_french(signal_id: str) -> None:
    with pytest.raises(ValueError, match=f"{signal_id} "):
        analyze("Le chat est sur la table. " * 30, only=[signal_id], language="fr")


def test_the_eight_signals_run_on_french_text() -> None:
    report = analyze("Le chat est sur la table et il dort. " * 30)
    assert report.signals_run == (
        "CNT001",
        "FMT001",
        "FMT002",
        "LEX001",
        "LEX002",
        "STA004",
        "STR001",
        "STR005",
    )
