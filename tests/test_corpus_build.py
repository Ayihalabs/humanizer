"""The corpus build script, without the network (eval/README.md)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from aitells.evaluate import load_manifest

SCRIPT = Path(__file__).parent.parent / "eval" / "tools" / "build_corpus.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_corpus", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_corpus"] = module
    spec.loader.exec_module(module)
    return module


build = _load()

CC_BY = '<license xlink:href="https://creativecommons.org/licenses/by/4.0/"/>'
SENTENCE = "The measured response of the sample changed with every step of the treatment. "
PARAGRAPH = SENTENCE * 12  # 156 words
LIST = "<list><list-item><p>An item.</p></list-item></list>"


def article(
    *paragraphs: str,
    licence: str = CC_BY,
    title: str = "Introduction",
    extra: str = "",
) -> bytes:
    body = "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)
    return (
        '<article xmlns:xlink="http://www.w3.org/1999/xlink" '
        'xmlns:mml="http://www.w3.org/1998/Math/MathML">'
        f"<front><permissions>{licence}</permissions></front>"
        f"<body><sec><title>{title}</title>{body}{extra}</sec>"
        "<sec><title>Methods</title><p>Not used.</p></sec></body></article>"
    ).encode()


def plain() -> bytes:
    return article(PARAGRAPH, PARAGRAPH, PARAGRAPH)


# --- full text -------------------------------------------------------------


def test_reads_the_introduction_and_the_licence() -> None:
    licence, paragraphs = build.read_article(plain())
    assert licence == "CC BY 4.0"
    assert paragraphs == [PARAGRAPH.strip()] * 3


@pytest.mark.parametrize(
    "title", ["1. Introduction", "I. INTRODUCTION", "Background", "1 Introduction:"]
)
def test_section_titles_that_count_as_an_introduction(title: str) -> None:
    _, paragraphs = build.read_article(article(PARAGRAPH, PARAGRAPH, PARAGRAPH, title=title))
    assert len(paragraphs) == 3


def test_licence_text_with_a_link_is_accepted() -> None:
    licence = (
        "<license><license-p>Distributed under the terms of "
        "http://creativecommons.org/licenses/by/3.0/ which permits reuse.</license-p></license>"
    )
    assert build.read_article(article(PARAGRAPH, PARAGRAPH, PARAGRAPH, licence=licence))[0] == (
        "CC BY 3.0"
    )


def test_a_licence_named_without_a_link_is_accepted() -> None:
    licence = (
        "<license><license-p>This is an open-access article distributed under the terms of "
        "the Creative Commons Attribution License, which permits unrestricted use."
        "</license-p></license>"
    )
    assert build.read_article(article(PARAGRAPH, PARAGRAPH, PARAGRAPH, licence=licence))[0] == (
        "CC BY (version not stated)"
    )


def test_subsections_are_read_through_and_figures_passed_over() -> None:
    figure = "<fig><label>Figure 1</label><caption><p>A caption.</p></caption><graphic/></fig>"
    table = "<table-wrap><label>Table 1</label><table><tr><td>1</td></tr></table></table-wrap>"
    xml = article(
        f"First point.{figure} Then more. " + PARAGRAPH,
        PARAGRAPH,
        extra=f"{figure}<sec><title>Aims</title><p>The aim. {PARAGRAPH}</p>{table}</sec>",
    )
    _, paragraphs = build.read_article(xml)
    assert len(paragraphs) == 3
    assert paragraphs[0].startswith("First point. Then more. The measured")
    assert paragraphs[2].startswith("The aim. The measured")
    assert not any("caption" in paragraph or "Aims" in paragraph for paragraph in paragraphs)


def test_superscript_citations_are_removed_and_others_kept() -> None:
    cited = (
        'A common disease<sup><xref ref-type="bibr" rid="b1">1</xref>,'
        '<xref ref-type="bibr" rid="b2">2</xref></sup>. '
        'It spreads<xref ref-type="bibr" rid="b3"><sup>3</sup></xref><sup>,</sup>'
        '<xref ref-type="bibr" rid="b4"><sup>4</sup></xref> quickly '
        '[<xref ref-type="bibr" rid="b5">5</xref>] over 3 m<sup>2</sup> '
        '(<xref ref-type="bibr" rid="b6">Smith et al., 2015</xref>) in <italic>vivo</italic>. '
    )
    _, paragraphs = build.read_article(article(cited + PARAGRAPH, PARAGRAPH, PARAGRAPH))
    assert paragraphs[0].startswith(
        "A common disease. It spreads quickly [5] over 3 m2 (Smith et al., 2015) in vivo. The"
    )


@pytest.mark.parametrize(
    ("xml", "reason"),
    [
        (
            article(
                PARAGRAPH,
                PARAGRAPH,
                PARAGRAPH,
                licence='<license xlink:href="https://creativecommons.org/licenses/by-nc/4.0/"/>',
            ),
            "not CC BY",
        ),
        (
            article(PARAGRAPH, PARAGRAPH, PARAGRAPH, licence="<license>Open access.</license>"),
            "licence",
        ),
        (article(PARAGRAPH, PARAGRAPH, PARAGRAPH, licence=""), "licence"),
        (article(PARAGRAPH, PARAGRAPH, PARAGRAPH, title="Results"), "no Introduction"),
        (article(PARAGRAPH * 2, PARAGRAPH), "fewer than 3 paragraphs"),
        (article(SENTENCE, SENTENCE, SENTENCE), "outside 400 to 1100 words"),
        (article(*[PARAGRAPH] * 8), "outside 400 to 1100 words"),
        (
            article(PARAGRAPH, PARAGRAPH, PARAGRAPH, extra=LIST),
            "more than plain paragraphs",
        ),
        (
            article(PARAGRAPH + LIST, PARAGRAPH, PARAGRAPH),
            "more than plain paragraphs",
        ),
        (
            article(
                PARAGRAPH,
                PARAGRAPH,
                PARAGRAPH,
                licence="<license>Creative Commons Attribution License; non-commercial.</license>",
            ),
            "licence",
        ),
        (
            article(
                PARAGRAPH,
                PARAGRAPH,
                PARAGRAPH,
                licence=(
                    "<license>See https://creativecommons.org/licenses/by/4.0/ and "
                    "https://creativecommons.org/licenses/by-nc/4.0/</license>"
                ),
            ),
            "licence",
        ),
        (
            article(
                PARAGRAPH + "<inline-formula><mml:math/></inline-formula>", PARAGRAPH, PARAGRAPH
            ),
            "more than plain paragraphs",
        ),
        (article(PARAGRAPH + "<mml:math/>", PARAGRAPH, PARAGRAPH), "more than plain paragraphs"),
        (b"<!DOCTYPE a [<!ENTITY x 'y'>]><article/>", "unsafe"),
        (b"<article><body>", "unparseable"),
        (b"<article/>", "licence"),
    ],
)
def test_unusable_articles_are_rejected(xml: bytes, reason: str) -> None:
    with pytest.raises(build.Rejected, match=reason):
        build.read_article(xml)


# --- metadata --------------------------------------------------------------


def result(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "pmcid": "PMC1000001",
        "title": "Growth of <i>E. coli</i> under stress.",
        "abstractText": "<h4>Background</h4>" + "Cells respond to heat. " * 30,
        "authorString": "Okafor A, Lindqvist B, Tanaka C, Moreau D.",
        "journalInfo": {"journal": {"title": "Journal of Examples"}},
        "firstPublicationDate": "2015-03-02",
        "language": "eng",
        "doi": "10.1000/example.1",
        "pubTypeList": {"pubType": ["research-article", "Journal Article"]},
    }
    base.update(changes)
    return base


def test_a_search_result_becomes_a_candidate() -> None:
    candidate = build.candidate_from(result())
    assert candidate is not None
    assert candidate.title == "Growth of E. coli under stress"
    assert candidate.abstract.startswith("Background: Cells respond to heat.")
    assert candidate.authors == "Okafor A, Lindqvist B, Tanaka C et al."
    assert candidate.year == "2015"
    source = build.human_source(candidate, "CC BY 4.0")
    assert source == (
        "Okafor A, Lindqvist B, Tanaka C et al. Growth of E. coli under stress. "
        "Journal of Examples. 2015. PMC1000001. doi:10.1000/example.1. Licence: CC BY 4.0. "
        "Excerpt: the Introduction section, without its headings and figures; "
        "superscript citation numbers removed."
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"pmcid": "../PMC1"},
        {"pmcid": None},
        {"language": "fre"},
        {"pubTypeList": {"pubType": ["review-article"]}},
        {"pubTypeList": {"pubType": ["research-article", "Retracted Publication"]}},
        {"firstPublicationDate": "2023-01-01"},
        {"abstractText": "Too short."},
        {"abstractText": "word " * 500},
        {"title": ""},
        {"journalInfo": {}},
    ],
)
def test_unusable_search_results(changes: dict[str, Any]) -> None:
    assert build.candidate_from(result(**changes)) is None


# --- split and prompt ------------------------------------------------------


def test_the_split_is_balanced_and_does_not_depend_on_input_order() -> None:
    pmcids = [f"PMC{number}" for number in range(100, 180)]
    models = ["a", "b", "c", "d"]
    assignment = build.assign(pmcids, models)
    assert assignment == build.assign(reversed(pmcids), models)
    for half in ("dev", "heldout"):
        in_half = [model for where, model in assignment.values() if where == half]
        assert len(in_half) == 40
        assert {model: in_half.count(model) for model in models} == dict.fromkeys(models, 10)


@pytest.mark.parametrize(
    ("words", "asked"), [(424, 400), (425, 450), (437, 450), (1100, 1100), (3, 50)]
)
def test_the_length_asked_for_is_rounded_to_fifty(words: int, asked: int) -> None:
    assert build.target_words(words) == asked


def test_the_prompt_names_title_abstract_and_length() -> None:
    candidate = build.candidate_from(result())
    prompt = build.build_prompt(candidate, 612)
    assert "about 600 words" in prompt
    assert "Title: Growth of E. coli under stress\n\nAbstract: Background: Cells" in prompt


# --- the two commands, from a filled cache ----------------------------------


def fill_cache(cache: Path, count: int) -> None:
    cache.mkdir(parents=True)
    numbers = iter(range(2000000, 2000000 + count))
    for year in build.YEARS:
        results = []
        for _ in range(count // len(build.YEARS)):
            number = next(numbers)
            results.append(
                result(
                    pmcid=f"PMC{number}",
                    firstPublicationDate=f"{year}-05-01",
                    journalInfo={"journal": {"title": f"Journal {number % 9}"}},
                )
            )
            usable = plain() if number % 3 else article(PARAGRAPH, PARAGRAPH, PARAGRAPH, licence="")
            (cache / f"PMC{number}.xml").write_bytes(usable)
        page = {"resultList": {"result": results}, "nextCursorMark": "x"}
        (cache / f"search-{year}-0.json").write_text(json.dumps(page), encoding="utf-8")


def held_out_ids(staging: Path) -> list[str]:
    lines = (staging / "pairs.jsonl").read_text(encoding="utf-8").splitlines()
    return [pair["pmcid"] for pair in map(json.loads, lines) if pair["half"] == "heldout"]


def test_select_then_finish(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root, staging = tmp_path / "repo", tmp_path / "staging"
    fill_cache(staging / "cache", 42)
    common = ["--root", str(root)]
    select = [*common, "select", "--staging", str(staging), "--offline", "--pairs", "8"]
    assert build.main([*select, "--models", "m1,m2"]) == 0

    hidden = held_out_ids(staging)
    assert len(hidden) == 4
    assert len(list((root / "eval" / "dev" / "texts").glob("*-human.txt"))) == 4
    assert len(list((root / "eval" / "heldout" / "texts").glob("*-human.txt"))) == 4
    job_files = sorted(path.name for path in (staging / "jobs").iterdir())
    assert job_files == ["dev-m1.jsonl", "dev-m2.jsonl", "heldout-m1.jsonl", "heldout-m2.jsonl"]

    # Answer every job but one held-out job.
    jobs = [
        json.loads(line)
        for path in (staging / "jobs").iterdir()
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert all("about 450 words" in job["prompt"] for job in jobs)
    skipped = hidden[0]
    for job in jobs:
        if job["id"] != skipped:
            Path(job["output"]).write_text("\n" + "An answer of several words. " * 30, "utf-8")

    finish = [*common, "finish", "--staging", str(staging), "--date", "2026-12-12"]
    assert build.main(finish) == 2  # no generator named
    assert build.main([*finish, "--generator", "m1=model-one", "--generator", "m2=model-two"]) == 0

    dev = load_manifest(root / "eval" / "dev" / "manifest.jsonl")
    held = load_manifest(root / "eval" / "heldout" / "manifest.jsonl")
    assert [entry.label for entry in dev] == ["human", "ai"] * 4
    assert [entry.label for entry in held] == ["human", "ai"] * 3
    assert all(entry.path.exists() for entry in [*dev, *held])
    assert not (root / "eval" / "heldout" / "texts" / f"{skipped.lower()}-human.txt").exists()

    rows = [
        json.loads(line)
        for line in (root / "eval" / "dev" / "manifest.jsonl").read_text("utf-8").splitlines()
    ]
    human, ai = rows[0], rows[1]
    assert human["pair"] == ai["pair"]
    assert "Licence: CC BY 4.0" in human["source"]
    assert ai["generator"] in ("model-one", "model-two")
    assert ai["source"].startswith(f"{ai['generator']}, generated 2026-12-12 for this corpus")
    ai_text = (root / "eval" / "dev" / ai["path"]).read_text("utf-8")
    assert ai_text.startswith("An answer") and ai_text.endswith("words.\n")

    printed = capsys.readouterr()
    assert not any(pmcid in printed.out + printed.err for pmcid in hidden)

    # Neither command overwrites earlier work unless told to.
    assert build.main(select) == 2
    assert build.main([*finish, "--generator", "m1=a", "--generator", "m2=b"]) == 2


def test_the_selection_does_not_depend_on_how_many_are_fetched_together(tmp_path: Path) -> None:
    records = []
    for workers in ("1", "5"):
        staging = tmp_path / f"staging{workers}"
        fill_cache(staging / "cache", 42)
        args = ["--root", str(tmp_path / f"repo{workers}"), "select", "--staging", str(staging)]
        assert build.main([*args, "--offline", "--pairs", "8", "--workers", workers]) == 0
        records.append((staging / "pairs.jsonl").read_text(encoding="utf-8"))
    assert records[0] == records[1]


def test_one_job_file_can_name_a_different_generator(tmp_path: Path) -> None:
    root, staging = tmp_path / "repo", tmp_path / "staging"
    fill_cache(staging / "cache", 42)
    common = ["--root", str(root)]
    select = [*common, "select", "--staging", str(staging), "--offline", "--pairs", "8"]
    assert build.main([*select, "--models", "m1,m2"]) == 0
    for path in (staging / "jobs").iterdir():
        for line in path.read_text(encoding="utf-8").splitlines():
            Path(json.loads(line)["output"]).write_text("Several words here. " * 40, "utf-8")
    finish = [*common, "finish", "--staging", str(staging)]
    names = ["--generator", "m1=one", "--generator", "m2=two", "--generator", "heldout-m2=other"]
    assert build.main([*finish, *names]) == 0

    def generators(half: str) -> set[str]:
        text = (root / "eval" / half / "manifest.jsonl").read_text("utf-8")
        found = (json.loads(line).get("generator") for line in text.splitlines())
        return {name for name in found if name}

    assert generators("dev") == {"one", "two"}
    assert generators("heldout") == {"one", "other"}


def test_select_reports_a_shortfall(tmp_path: Path) -> None:
    staging = tmp_path / "staging"
    fill_cache(staging / "cache", 14)
    args = ["--root", str(tmp_path / "repo"), "select", "--staging", str(staging), "--offline"]
    assert build.main([*args, "--pairs", "60"]) == 1


def test_offline_never_reaches_for_the_network(tmp_path: Path) -> None:
    args = ["--root", str(tmp_path), "select", "--staging", str(tmp_path / "s"), "--offline"]
    with pytest.raises(SystemExit, match="not in the cache"):
        build.main(args)
