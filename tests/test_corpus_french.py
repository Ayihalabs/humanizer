"""eval/tools/build_corpus.py: the French recipe. The rules are in eval/README.md."""

from __future__ import annotations

import importlib.util
import json
import sys
import urllib.parse
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from aitells.evaluate import load_manifest

SCRIPT = Path(__file__).resolve().parents[1] / "eval" / "tools" / "build_corpus.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_corpus_fr", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_corpus_fr"] = module
    spec.loader.exec_module(module)
    return module


build = _load()
FRENCH = build.FRENCH

CC_BY = '<license xlink:href="https://creativecommons.org/licenses/by/4.0/"/>'
PHRASE = "La prévalence de la maladie dans la population est élevée et les patients sont jeunes. "
PARAGRAPH = PHRASE * 8  # 120 words
ENGLISH_PARAGRAPH = "The measured response of the sample changed with every step we took. " * 10
ABSTRACT = (
    "<abstract><sec><title>Introduction</title><p>" + PHRASE * 4 + "</p></sec>"
    "<sec><title>Résultats :</title><p>" + PHRASE * 4 + "</p></sec></abstract>"
)


def article(*discussion: str, abstract: str = ABSTRACT, title: str = "Discussion") -> bytes:
    body = "".join(f"<p>{paragraph}</p>" for paragraph in discussion)
    return (
        '<article xmlns:xlink="http://www.w3.org/1999/xlink" xml:lang="fr">'
        f"<front><article-meta>{abstract}<permissions>{CC_BY}</permissions></article-meta></front>"
        "<body><sec><title>Introduction</title><p>Un seul paragraphe.</p></sec>"
        "<sec><title>Méthodes</title><p>Non utilisé.</p></sec>"
        f"<sec><title>{title}</title>{body}</sec>"
        "<sec><title>Conclusion</title><p>Non utilisé.</p></sec></body></article>"
    ).encode()


def plain() -> bytes:
    return article(PARAGRAPH, PARAGRAPH, PARAGRAPH)


def result(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "pmcid": "PMC3000001",
        "title": "Profil des patients suivis à l'hôpital.",
        "abstractText": "",
        "authorString": "Diallo A, Sow B, Traoré C, Benali D.",
        "journalInfo": {"journal": {"title": "Journal des Exemples"}},
        "firstPublicationDate": "2020-03-02",
        "language": "fre",
        "doi": "10.1000/exemple.1",
        "pubTypeList": {"pubType": ["research-article", "Journal Article"]},
    }
    base.update(changes)
    return base


def test_the_two_recipes() -> None:
    assert set(build.RECIPES) == {"en", "fr"}
    assert build.RECIPES["en"] is build.ENGLISH and build.RECIPES["fr"] is FRENCH
    assert (FRENCH.section, FRENCH.min_words, FRENCH.max_words) == ("Discussion", 300, 1500)
    assert FRENCH.years == tuple(str(year) for year in range(2012, 2022))
    assert FRENCH.max_per_journal is None and build.ENGLISH.max_per_journal == 3
    assert (build.ENGLISH.folder, FRENCH.folder) == ("", "fr")


def test_a_french_search_result_needs_no_abstract() -> None:
    candidate = build.candidate_from(result(), FRENCH)
    assert candidate is not None and candidate.abstract == ""
    assert candidate.title == "Profil des patients suivis à l'hôpital"
    assert build.candidate_from(result(), build.ENGLISH) is None  # not English
    assert build.candidate_from(result(language="eng"), FRENCH) is None
    assert build.candidate_from(result(firstPublicationDate="2022-01-01"), FRENCH) is None
    assert build.candidate_from(result(firstPublicationDate="2011-12-31"), FRENCH) is None


def test_the_discussion_is_kept_wherever_it_stands() -> None:
    licence, paragraphs = build.read_article(plain(), FRENCH)
    assert licence == "CC BY 4.0"
    assert paragraphs == [PARAGRAPH.strip()] * 3
    with pytest.raises(build.Rejected, match="Introduction has fewer than 3 paragraphs"):
        build.read_article(plain(), build.ENGLISH)


@pytest.mark.parametrize(
    ("xml", "reason"),
    [
        (article(PARAGRAPH, PARAGRAPH, PARAGRAPH, title="Commentaires"), "no Discussion section"),
        (article(PARAGRAPH * 2, PARAGRAPH * 2), "Discussion has fewer than 3 paragraphs"),
        (article(PHRASE, PHRASE, PHRASE), "Discussion is outside 300 to 1500 words"),
        (article(*[PARAGRAPH * 2] * 7), "Discussion is outside 300 to 1500 words"),
        (
            article(ENGLISH_PARAGRAPH, ENGLISH_PARAGRAPH, ENGLISH_PARAGRAPH),
            "Discussion is not in the language searched for",
        ),
        (
            article(
                PARAGRAPH, PARAGRAPH, PARAGRAPH + "<list><list-item><p>x</p></list-item></list>"
            ),
            "Discussion holds more than plain paragraphs",
        ),
    ],
)
def test_unusable_french_articles_are_rejected(xml: bytes, reason: str) -> None:
    with pytest.raises(build.Rejected, match=reason):
        build.read_article(xml, FRENCH)


def test_the_abstract_is_read_from_the_article_with_its_headings() -> None:
    abstract = build.abstract_of(build.parse_article(plain()), FRENCH)
    assert abstract.startswith("Introduction: La prévalence de la maladie")
    assert " Résultats: La prévalence" in abstract
    assert len(abstract.split()) == 122


@pytest.mark.parametrize(
    ("abstract", "reason"),
    [
        ("", "no abstract in the article"),
        ("<abstract><p>Trop court.</p></abstract>", "abstract is outside 80 to 400 words"),
        (f"<abstract><p>{PHRASE * 30}</p></abstract>", "abstract is outside 80 to 400 words"),
        (
            f"<abstract><p>{ENGLISH_PARAGRAPH}</p></abstract>",
            "abstract is not in the language searched for",
        ),
    ],
)
def test_unusable_abstracts_are_rejected(abstract: str, reason: str) -> None:
    root = build.parse_article(article(PARAGRAPH, PARAGRAPH, PARAGRAPH, abstract=abstract))
    with pytest.raises(build.Rejected, match=reason):
        build.abstract_of(root, FRENCH)


def test_looking_like_french() -> None:
    assert build.looks_like(PHRASE, FRENCH)
    assert not build.looks_like(ENGLISH_PARAGRAPH, FRENCH)
    assert not build.looks_like("", FRENCH)
    assert build.looks_like(ENGLISH_PARAGRAPH, build.ENGLISH)  # English is not checked


def test_the_french_prompt_and_attribution() -> None:
    candidate = build.candidate_from(result(), FRENCH)
    prompt = build.build_prompt(candidate, 612, FRENCH)
    assert prompt.startswith("Rédigez la section Discussion d'un article de recherche")
    assert "environ 600 mots" in prompt
    assert "\n\nTitre : Profil des patients suivis à l'hôpital\n\nRésumé : " in prompt
    source = build.human_source(candidate, "CC BY 4.0", FRENCH)
    assert "Excerpt: the Discussion section, without its headings and figures" in source
    assert "Excerpt: the Introduction section" in build.human_source(candidate, "CC BY 4.0")


class _Recorder:
    """Stands in for the fetcher: keeps the address asked for and answers nothing."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, key: str, url: str) -> bytes | None:
        self.urls.append(url)
        return None


def test_only_the_french_search_names_a_language() -> None:
    recorder = _Recorder()
    build.search_page(recorder, "2020", 0, "*", FRENCH)
    build.search_page(recorder, "2015", 0, "*")
    french, english = (
        urllib.parse.parse_qs(url.split("?", 1)[1])["query"][0] for url in recorder.urls
    )
    assert french.endswith(" AND LANG:fre") and "2020-01-01" in french
    assert "LANG" not in english and english == build.QUERY.format(year="2015")


def fill_cache(cache: Path, count: int) -> None:
    cache.mkdir(parents=True)
    numbers = iter(range(3000000, 3000000 + count))
    for year in FRENCH.years:
        results = []
        for _ in range(count // len(FRENCH.years)):
            number = next(numbers)
            results.append(result(pmcid=f"PMC{number}", firstPublicationDate=f"{year}-05-01"))
            usable = (
                plain() if number % 3 else article(PARAGRAPH, PARAGRAPH, PARAGRAPH, abstract="")
            )
            (cache / f"PMC{number}.xml").write_bytes(usable)
        page = {"resultList": {"result": results}, "nextCursorMark": "x"}
        (cache / f"search-{year}-0.json").write_text(json.dumps(page), encoding="utf-8")


def test_a_french_corpus_is_built_beside_the_english_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, staging = tmp_path / "repo", tmp_path / "staging"
    english = root / "eval" / "dev" / "texts" / "pmc1-human.txt"
    english.parent.mkdir(parents=True)
    english.write_text("An English text.\n", encoding="utf-8")
    english_manifest = root / "eval" / "dev" / "manifest.jsonl"
    english_manifest.write_text('{"path": "texts/pmc1-human.txt", "label": "human"}\n', "utf-8")

    fill_cache(staging / "cache", 40)
    common = ["--root", str(root), "--language", "fr"]
    select = [*common, "select", "--staging", str(staging), "--offline", "--pairs", "8"]
    assert build.main([*select, "--models", "m1,m2"]) == 0
    assert "rejected" in capsys.readouterr().out  # the articles with no abstract

    for half in ("dev", "heldout"):
        assert len(list((root / "eval" / half / "fr" / "texts").glob("*-human.txt"))) == 4
    jobs = [
        json.loads(line)
        for path in (staging / "jobs").iterdir()
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(jobs) == 8
    assert all(job["prompt"].startswith("Rédigez la section Discussion") for job in jobs)
    assert all("Résumé : Introduction: La prévalence" in job["prompt"] for job in jobs)
    for job in jobs:
        Path(job["output"]).write_text("Une réponse de plusieurs mots. " * 30, "utf-8")

    finish = [*common, "finish", "--staging", str(staging), "--date", "2026-12-15"]
    assert build.main([*finish, "--generator", "m1=model-one", "--generator", "m2=model-two"]) == 0
    for half in ("dev", "heldout"):
        manifest = root / "eval" / half / "fr" / "manifest.jsonl"
        rows = [json.loads(line) for line in manifest.read_text("utf-8").splitlines()]
        assert [row["label"] for row in rows] == ["human", "ai"] * 4
        assert all(row["language"] == "fr" for row in rows)
        assert "Excerpt: the Discussion section" in rows[0]["source"]
        entries = load_manifest(manifest)
        assert all(entry.language == "fr" and entry.path.exists() for entry in entries)

    # The English corpus is left alone, also when the French one is built again.
    assert build.main([*select, "--models", "m1,m2", "--replace"]) == 0
    assert english.read_text("utf-8") == "An English text.\n"
    assert english_manifest.read_text("utf-8").count("\n") == 1
    assert not (root / "eval" / "heldout" / "texts").exists()


def test_the_download_stops_at_the_size_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Counting(build.Fetcher):  # type: ignore[name-defined,misc]
        """Reads the cache, and counts every article as if it had been downloaded."""

        def get(self, key: str, url: str) -> bytes | None:
            data: bytes | None = super().get(key, url)
            if not key.startswith("search-"):
                self.downloaded += len(data or b"")
            return data

    monkeypatch.setattr(build, "Fetcher", Counting)
    root, staging = tmp_path / "repo", tmp_path / "staging"
    fill_cache(staging / "cache", 40)
    args = ["--root", str(root), "--language", "fr", "select", "--staging", str(staging)]
    args += ["--offline", "--pairs", "8", "--workers", "2"]
    # One batch of two articles is past a thousand bytes, so no second batch is fetched.
    assert build.main([*args, "--max-megabytes", "0.001"]) == 1
    assert "Full texts examined:    2\n" in capsys.readouterr().out
    assert build.main([*args, "--replace"]) == 0  # with no limit, all eight are found
