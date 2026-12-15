"""The script that measures how well a PDF is read, on files made here."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

from aitells.paper.build import build_paper
from aitells.paper.model import BlockKind, RawBlock
from builders import make_typeset_pdf

TOOLS = Path(__file__).parent.parent / "eval" / "tools"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


baseline = _load("extraction_baseline")

P1 = "Sleep is known to change with age and many older adults report waking early in the morning."
P2 = "We asked forty people about their sleep and wrote down what each of them said to us."
P3 = "Each person kept a diary for two weeks, as listed here:"
ITEM = "bed time and rising time on every single day;"
P5 = "The formula was applied to every diary that was returned."
CAPTION = "Hours of sleep by age group in the whole sample."

XML = f"""<article>
 <front>
  <journal-meta><journal-title>Journal of Sleep</journal-title></journal-meta>
  <article-meta>
   <title-group><article-title>A Study of Sleep in Older Adults</article-title></title-group>
   <contrib-group><contrib><name><surname>Ruiz</surname><given-names>Ana</given-names></name>
   </contrib></contrib-group>
   <aff>Department of Sleep Research, University of Somewhere</aff>
   <abstract><p>Sleep changes with age and we measured how much in forty adults.</p></abstract>
  </article-meta>
 </front>
 <body>
  <sec><title>1. Introduction</title>
   <p>Sleep is known to change with age<xref ref-type="bibr"><sup>1</sup></xref> and many older
      adults report waking early in the morning.</p>
   <p>{P2}<fig><label>Figure 1</label><caption><p>{CAPTION}</p></caption></fig></p>
  </sec>
  <sec><title>Methods</title>
   <p>{P3} <list><list-item><p>{ITEM}</p></list-item></list></p>
   <table-wrap><label>Table 1</label><caption><p>Characteristics of the people.</p></caption>
    <table><tr><td>Age</td><td>mean of sixty eight years</td></tr></table></table-wrap>
   <p>The formula was <disp-formula>x equals a plus b</disp-formula> applied to every diary
      that was returned.</p>
  </sec>
 </body>
 <back>
  <ack><title>Acknowledgements</title><p>We thank everyone who kept a diary for two weeks.</p></ack>
  <ref-list><title>References</title><ref><element-citation><name><surname>Smith</surname>
   <given-names>J</given-names></name><article-title>Sleep and age in a large cohort</article-title>
   <source>Journal of Sleep</source></element-citation></ref></ref-list>
 </back>
</article>""".encode()

words = baseline.words_of


def test_words_are_letters_in_lower_case() -> None:
    assert words("Sleep12 changes, 3 times; ﬁrst H2O") == (
        "sleep",
        "changes",
        "times",
        "first",
        "h",
        "o",
    )


def test_the_answer_key_is_read_from_the_xml() -> None:
    truth = baseline.read_truth(XML)
    assert truth.body == (words(P1), words(P2), words(P3), words(ITEM), words(P5))
    assert truth.titles == (("introduction",), ("methods",))
    assert words("A Study of Sleep in Older Adults") in truth.all_titles
    assert {("acknowledgements",), ("references",), ("abstract",)} <= truth.all_titles
    parts = truth.parts
    assert parts["abstract"] == (
        words("Sleep changes with age and we measured how much in forty adults"),
    )
    assert parts["back"] == (words("We thank everyone who kept a diary for two weeks"),)
    assert parts["captions"] == (
        words(f"Figure {CAPTION}"),
        words("Table Characteristics of the people"),
    )
    assert parts["tables"] == (words("Age mean of sixty eight years"),)
    assert parts["references"] == (
        words("Smith J Sleep and age in a large cohort Journal of Sleep"),
    )
    front = parts["front"][0]
    assert words("Ruiz Ana") == front[front.index("ruiz") : front.index("ruiz") + 2]
    assert "measured" not in front  # the abstract is counted apart


def test_unsafe_xml_is_refused() -> None:
    with pytest.raises(ValueError, match="unsafe"):
        baseline.read_truth(b'<!DOCTYPE a [<!ENTITY x "y">]><article><body/></article>')
    with pytest.raises(ValueError, match="no body"):
        baseline.read_truth(b"<article><front/></article>")


def test_runs_of_words_say_where_text_came_from() -> None:
    known = [
        ("body", baseline.grams([words(P1)])),
        ("captions", baseline.grams([words(CAPTION)])),
    ]
    text = words(f"{CAPTION} Something else entirely. {P1}")
    marks = baseline.origins(text, known)
    assert marks[: len(words(CAPTION))] == ["captions"] * len(words(CAPTION))
    assert marks[len(words(CAPTION)) : -len(words(P1))] == ["other"] * 3
    assert marks[-len(words(P1)) :] == ["body"] * len(words(P1))
    assert baseline.longest_foreign_run(marks) == len(words(CAPTION)) + 3
    partly = (*words(P1)[:5], "x")
    assert baseline.covered(partly, baseline.grams([words(P1)])) == [True] * 5 + [False]


def test_reading_order_is_compared_on_runs_of_three_words() -> None:
    first, second = list(words(P1)), list(words(P2))
    assert baseline.in_order(first + second, first + second) == (len(first + second) - 2,) * 2
    matched, runs = baseline.in_order(first + second, second + first)
    assert runs == len(first + second) - 2
    assert matched == max(len(first), len(second)) - 2


def test_an_extraction_is_compared_with_the_answer_key() -> None:
    truth = baseline.read_truth(XML)
    blocks = [
        RawBlock(BlockKind.HEADING, "1 Introduction", 1, page=1),
        RawBlock(BlockKind.PARAGRAPH, P1, page=1),
        RawBlock(BlockKind.PARAGRAPH, f"{P2} Figure 1 {CAPTION}", page=1),
        RawBlock(BlockKind.HEADING, "Results", 1, page=1),
        RawBlock(BlockKind.EXCLUDED, P3, page=1, reason="small-print"),
        RawBlock(BlockKind.PARAGRAPH, "Smith J. Sleep and age in a large cohort.", page=2),
    ]
    scores = baseline.compare(build_paper("p.pdf", "pdf", 2, blocks), truth)
    assert (scores.articles, scores.pages) == (1, 2)
    assert scores.body_words == sum(len(p) for p in truth.body)
    assert scores.body_analysed == len(words(P1)) + len(words(P2))
    assert scores.body_excluded == {"small-print": len(words(P3))}
    assert scores.body_missing == len(words(ITEM)) + len(words(P5))
    assert scores.origin["body"] == len(words(P1)) + len(words(P2))
    assert scores.origin["captions"] == len(words(f"Figure {CAPTION}"))
    assert scores.origin["references"] == len(words("Smith J Sleep and age in a large cohort"))
    assert sum(scores.origin.values()) == scores.analysed_words
    assert (scores.titles, scores.titles_found) == (2, 1)
    assert (scores.headings, scores.headings_false) == (2, 1)
    assert (scores.starts, scores.starts_found) == (5, 2)
    assert (scores.paragraphs, scores.paragraphs_right, scores.paragraphs_mixed) == (2, 2, 1)
    total = baseline.Scores()
    total.add(scores)
    total.add(scores)
    assert (total.articles, total.body_words) == (2, 2 * scores.body_words)
    assert total.body_excluded == {"small-print": 2 * len(words(P3))}


# --- which articles, and fetching them ----------------------------------------


def _manifest(folder: Path, ids: list[str]) -> Path:
    rows = [
        {"path": f"texts/{pmcid.lower()}-{label}.txt"} for pmcid in ids for label in ("ai", "human")
    ]
    path = folder / "manifest.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def _archive(members: dict[str, bytes]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return data.getvalue()


def test_the_development_articles_in_a_fixed_order(tmp_path: Path) -> None:
    ids = ["PMC30", "PMC10", "PMC20"]
    manifest = _manifest(tmp_path, ids)
    assert baseline.development_ids(manifest) == ["PMC10", "PMC20", "PMC30"]
    order = baseline.in_fixed_order(ids)
    assert sorted(order) == sorted(ids) and order == baseline.in_fixed_order(reversed(ids))


def test_where_the_bulk_server_keeps_an_archive() -> None:
    assert baseline.bulk_address("PMC3538441").endswith("/pdf/OA/PMCxxxx354/PMC3538441.zip")
    assert baseline.bulk_address("PMC4400006").endswith("/pdf/OA/PMCxxxx441/PMC4400006.zip")


def test_the_pdf_is_taken_from_the_archive_in_memory() -> None:
    assert baseline.pdf_in(_archive({"PMC1/a.pdf": b"%PDF-1.4 small"})) == b"%PDF-1.4 small"
    largest = _archive(
        {"a.pdf": b"%PDF-1.4 x", "../b.PDF": b"%PDF-1.4 the article", "c.txt": b"no"}
    )
    assert baseline.pdf_in(largest) == b"%PDF-1.4 the article"
    assert baseline.pdf_in(_archive({"a.pdf": b"not a pdf", "notes.txt": b"%PDF-"})) is None
    assert baseline.pdf_in(b"not a zip") is None


def test_fetch_keeps_pdfs_and_prints_totals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = ["PMC10", "PMC20", "PMC30", "PMC40"]
    manifest = _manifest(tmp_path, ids)
    (tmp_path / "cache").mkdir()
    for pmcid in ids[:3]:  # PMC40 has no answer key
        (tmp_path / "cache" / f"{pmcid}.xml").write_bytes(XML)
    asked: list[str] = []

    def download(url: str) -> bytes | None:
        asked.append(url)
        return None if "PMC20" in url else _archive({"a.pdf": b"%PDF-1.4 " + url.encode()})

    monkeypatch.setattr(baseline, "download", download)
    arguments = ["fetch", "--staging", str(tmp_path), "--manifest", str(manifest), "--pause", "0"]
    assert baseline.main(arguments) == 0
    out = capsys.readouterr().out
    kept = sorted(p.name for p in (tmp_path / "extraction" / "pdf").iterdir())
    assert kept == ["PMC10.pdf", "PMC30.pdf"]
    assert "PDFs in" in out and ": 2 of 12 wanted" in out
    assert "skipped, no archive on the server: 1" in out
    assert "skipped, no XML in the working folder: 1" in out
    assert not any(pmcid in out for pmcid in ids)
    assert len(asked) == 3

    asked.clear()
    assert baseline.main([*arguments, "--count", "2"]) == 0
    assert not any("PMC10" in url or "PMC30" in url for url in asked)  # kept ones are not refetched


def test_fetch_stops_at_the_download_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = ["PMC10", "PMC20", "PMC30"]
    manifest = _manifest(tmp_path, ids)
    (tmp_path / "cache").mkdir()
    for pmcid in ids:
        (tmp_path / "cache" / f"{pmcid}.xml").write_bytes(XML)
    archive = _archive({"a.pdf": b"%PDF-1.4 " + b"x" * 500})
    monkeypatch.setattr(baseline, "download", lambda url: archive)
    limit = str(len(archive) + 10)
    arguments = ["fetch", "--staging", str(tmp_path), "--manifest", str(manifest), "--pause", "0"]
    assert baseline.main([*arguments, "--max-bytes", limit]) == 0
    assert len(list((tmp_path / "extraction" / "pdf").iterdir())) == 1
    assert "stopped early" in capsys.readouterr().out


# --- measuring ----------------------------------------------------------------


def _staging(tmp_path: Path) -> tuple[Path, Path]:
    pytest.importorskip("pypdf")
    manifest = _manifest(tmp_path, ["PMC10"])
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "PMC10.xml").write_bytes(XML)
    folder = tmp_path / "extraction" / "pdf"
    folder.mkdir(parents=True)
    lines = [
        ("Introduction", "bold", 12.0, 72.0, 700.0),
        (P1, "regular", 10.0, 72.0, 684.0),
        (f"Figure 1 {CAPTION}", "regular", 8.0, 72.0, 660.0),
        ("Methods", "bold", 12.0, 72.0, 630.0),
        (P5, "regular", 10.0, 72.0, 614.0),
    ]
    (folder / "PMC10.pdf").write_bytes(make_typeset_pdf([lines]))
    (folder / "PMC99.pdf").write_bytes(make_typeset_pdf([lines]))  # not a development article
    return tmp_path, manifest


def test_measure_prints_the_comparison(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    staging, manifest = _staging(tmp_path)
    arguments = ["measure", "--staging", str(staging), "--manifest", str(manifest)]
    assert baseline.main(arguments) == 0
    out = capsys.readouterr().out
    assert out.startswith("1 articles, 1 pages\n")
    assert "PMC10" not in out
    titles = out[out.index("Section titles and paragraphs") :].splitlines()[2].split()
    assert titles[:5] == ["all", "2", "100.0%", "2", "0"]
    assert baseline.main([*arguments, "--each"]) == 0
    assert "PMC10" in capsys.readouterr().out


def test_measure_with_a_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    staging, manifest = _staging(tmp_path)

    class Reader:
        name, identity, remote = "fake:reader", "fake:reader", False

        def __init__(self, model: str, url: str) -> None:
            self.model = model

        def label(self, question: str, numbers: list[int]) -> str:
            labels = {str(number): "heading" for number in numbers}
            labels["2"] = "table"
            return json.dumps({"labels": labels})

    monkeypatch.setattr(baseline, "OllamaLabeller", Reader)
    arguments = ["measure", "--staging", str(staging), "--manifest", str(manifest)]
    assert baseline.main([*arguments, "--reader", "ollama:any"]) == 0
    out = capsys.readouterr().out
    assert (
        "reader fake:reader: its labels changed 1 of 5 blocks; no usable answer for 0 of 1" in out
    )
    with pytest.raises(SystemExit, match="--reader expects"):
        baseline.main([*arguments, "--reader", "any"])


def test_measure_without_pdfs_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = _manifest(tmp_path, ["PMC10"])
    arguments = ["measure", "--staging", str(tmp_path), "--manifest", str(manifest)]
    assert baseline.main(arguments) == 2
    assert "no development PDFs" in capsys.readouterr().err
