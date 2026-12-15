"""The script that measures human text of other genres, on archives made here."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tarfile
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

TOOLS = Path(__file__).parent.parent / "eval" / "tools"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


baseline = _load("genre_baseline")

SYLLABLES = ["ba", "de", "fi", "go", "ku", "la", "me", "ni", "po", "ru", "sa", "te", "vi", "zo"]
DISTINCT = [a + b + c for a in SYLLABLES for b in SYLLABLES for c in SYLLABLES[:2]]  # 392 words


def varied(words: int) -> str:
    """No word twice: lexical variety 1.00, no hedging."""
    return " ".join(DISTINCT[:words]) + "."


def flat(words: int) -> str:
    """Ten words over and over, one of them a hedge: variety 0.10, hedging 100 per 1000."""
    cycle = [*DISTINCT[:9], "might"]
    return " ".join(cycle[index % 10] for index in range(words)) + "."


def tagged(text: str) -> str:
    return "\n\n\t" + " ".join(f"{word}/nn" for word in text.rstrip(".").split()) + " ./.\n"


def _add(tar: tarfile.TarFile, name: str, text: str) -> None:
    data = text.encode("utf-8")
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


@pytest.fixture
def staging(tmp_path: Path) -> Path:
    """A working folder holding a small archive of each kind."""
    folder = tmp_path / "work" / "genres"
    folder.mkdir(parents=True)
    with tarfile.open(folder / "masc_500k_texts.tgz", "w:gz") as tar:
        _add(tar, "masc_500k_texts/written/blog/a.txt", varied(300))
        _add(tar, "masc_500k_texts/written/blog/b.txt", flat(300))
        _add(tar, "masc_500k_texts/written/email/short.txt", varied(50))
        _add(tar, "masc_500k_texts/spoken/telephone/t.txt", flat(300))
        # None of these is a document of a genre.
        _add(tar, "masc_500k_texts/written/blog/notes.xml", varied(300))
        _add(tar, "masc_500k_texts/readme.txt", varied(300))
        _add(tar, "masc_500k_texts/written/../../escape.txt", varied(300))
        _add(tar, "masc_500k_texts/written/\x1b[31mred/x.txt", varied(300))
        link = tarfile.TarInfo("masc_500k_texts/written/blog/link.txt")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/hosts"
        tar.addfile(link)
    with zipfile.ZipFile(folder / "brown.zip", "w") as bundle:
        bundle.writestr(
            "brown/cats.txt", "ca01 news\ncb01 editorial\ncz99 missing\ncc01 \x1b[1mbold\n"
        )
        bundle.writestr("brown/ca01", tagged(varied(250)))
        bundle.writestr("brown/cb01", tagged(flat(250)))
        bundle.writestr("brown/cc01", tagged(varied(250)))
    return tmp_path / "work"


def rows(printed: str) -> dict[tuple[str, str], list[str]]:
    """The table as printed: (source, genre) to the cells after them."""
    table = {}
    lines = printed.splitlines()
    header = next(index for index, line in enumerate(lines) if line.startswith("source"))
    for line in lines[header + 1 :]:
        cells = [cell.strip() for cell in line.split("  ") if cell.strip()]
        table[(cells[0], cells[1])] = cells[2:]
    return table


def test_brown_tokens_become_running_text() -> None:
    sample = (
        "\n\n\tThe/at jury/nn said/vbd ``/`` no/at ''/'' ,/, twice/rb ./."
        "\n\n\n\t(/( Later/rb )/) ./.\n"
    )
    assert baseline.detokenize(sample) == 'The jury said "no", twice.\n\n(Later).'


def test_the_excerpt_ends_with_a_whole_word() -> None:
    assert baseline.excerpt("one  two\nthree four", 3) == "one  two\nthree"
    assert baseline.excerpt("one two", 5) == "one two"
    assert baseline.excerpt("", 5) == ""


def test_the_table_counts_texts_by_genre(staging: Path, capsys: pytest.CaptureFixture[str]) -> None:
    measure = ["measure", "--staging", str(staging), "--variety", "0.5", "--hedges", "10", "50"]
    assert baseline.main(measure) == 0
    printed = capsys.readouterr().out
    table = rows(printed)
    # texts, measured, variety median, at or above 0.5, hedges median, at or above 10 and 50
    assert table[("brown", "news")] == ["1", "1", "1.00", "1", "0.0", "0", "0"]
    assert table[("brown", "editorial")] == ["1", "1", "0.10", "0", "100.0", "1", "1"]
    assert table[("brown", "all genres")] == ["2", "2", "0.55", "1", "50.0", "1", "1"]
    assert table[("masc", "blog")] == ["2", "2", "0.55", "1", "50.0", "1", "1"]
    assert table[("masc", "email")] == ["1", "0", "-", "-", "-", "-", "-"]  # too short
    assert table[("masc", "telephone (spoken)")] == ["1", "1", "0.10", "0", "100.0", "1", "1"]
    assert table[("masc", "all genres")][:2] == ["4", "3"]
    assert table[("masc", "all written genres")][:2] == ["3", "2"]
    # Only Brown has no speech, so it has no separate row for writing.
    assert ("brown", "all written genres") not in table
    assert len(table) == 8
    assert "\x1b" not in printed and DISTINCT[0] not in printed


def test_a_manifest_is_measured_by_label(
    staging: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus = tmp_path / "dev"
    (corpus / "texts").mkdir(parents=True)
    (corpus / "texts" / "a.txt").write_text(varied(300), encoding="utf-8")
    (corpus / "texts" / "b.txt").write_text(flat(300), encoding="utf-8")
    lines = [
        {"path": "texts/a.txt", "label": "ai", "source": "S."},
        {"path": "texts/b.txt", "label": "human", "source": "S."},
    ]
    manifest = corpus / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    measure = ["measure", "--staging", str(staging), "--manifest", str(manifest)]
    assert baseline.main([*measure, "--variety", "0.5", "--hedges", "10"]) == 0
    table = rows(capsys.readouterr().out)
    assert table[("dev", "label ai")] == ["1", "1", "1.00", "1", "0.0", "0"]
    assert table[("dev", "label human")] == ["1", "1", "0.10", "0", "100.0", "1"]
    assert baseline.main([*measure[:3], "--manifest", str(corpus / "none.jsonl")]) == 1


def test_a_signals_findings_are_counted(
    staging: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus = tmp_path / "dev"
    (corpus / "texts").mkdir(parents=True)
    claims = "Studies show it. It is widely believed. Experts say so. " + varied(290)  # 300 words
    (corpus / "texts" / "a.txt").write_text(claims, encoding="utf-8")
    (corpus / "texts" / "b.txt").write_text("Studies show it. " + varied(297), encoding="utf-8")
    (corpus / "texts" / "c.txt").write_text(varied(300), encoding="utf-8")
    lines = [
        {"path": "texts/a.txt", "label": "ai", "source": "S."},
        {"path": "texts/b.txt", "label": "ai", "source": "S."},
        {"path": "texts/c.txt", "label": "human", "source": "S."},
    ]
    manifest = corpus / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    measure = ["measure", "--staging", str(staging), "--manifest", str(manifest)]
    measure += ["--variety", "0.5", "--hedges", "10"]
    assert baseline.main([*measure, "--signal", "CNT001", "--signal", "LEX001"]) == 0
    printed = capsys.readouterr().out
    assert "CNT001/1000w  1+  3+  LEX001/1000w  1+  3+" in printed
    table = rows(printed)
    # After the measurements: findings per 1000 words, texts with one, texts with three.
    assert table[("dev", "label ai")][6:] == ["6.67", "2", "1", "0.00", "0", "0"]  # 4 in 600
    assert table[("dev", "label human")][6:] == ["0.00", "0", "0", "0.00", "0", "0"]
    assert table[("brown", "news")][6:] == ["0.00", "0", "0", "0.00", "0", "0"]
    # Without the option the table is as before.
    assert baseline.main(measure) == 0
    assert "CNT001" not in capsys.readouterr().out
    # A signal must exist and must need nothing but the text.
    assert baseline.main([*measure, "--signal", "CNT999"]) == 2
    assert "unknown signal ID" in capsys.readouterr().err
    assert baseline.main([*measure, "--signal", "STA005"]) == 2
    assert "STA005 needs a language model or a judge" in capsys.readouterr().err


def test_measuring_needs_both_archives_and_readable_ones(
    staging: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert baseline.main(["measure", "--staging", str(tmp_path / "empty")]) == 2
    assert "run fetch first" in capsys.readouterr().err
    (staging / "genres" / "brown.zip").write_bytes(b"not a zip file")
    assert baseline.main(["measure", "--staging", str(staging)]) == 1
    assert "could not be read: BadZipFile" in capsys.readouterr().err


def test_fetch_keeps_each_archive_once(
    staging: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    served = staging / "genres"
    target = tmp_path / "fresh"
    sources = [
        f"--source=masc={(served / 'masc_500k_texts.tgz').as_uri()}",
        f"--source=brown={(served / 'brown.zip').as_uri()}",
    ]
    fetch = ["fetch", "--staging", str(target)]
    assert baseline.main([*fetch, *sources]) == 0
    printed = capsys.readouterr().out
    assert printed.count("downloaded, ") == 2 and "sha256 " in printed
    copy = target / "genres" / "brown.zip"
    assert copy.read_bytes() == (served / "brown.zip").read_bytes()

    # What is there is not fetched again, whatever the address.
    assert baseline.main([*fetch, "--source=masc=file:///no/such/file"]) == 0
    assert capsys.readouterr().out.count("already there, ") == 2

    assert baseline.main([*fetch, "--source=other=file:///x"]) == 2
    copy.unlink()
    assert baseline.main([*fetch, "--source=brown=file:///no/such/file"]) == 1
    assert "could not be fetched" in capsys.readouterr().out
    monkeypatch.setattr(baseline, "MAX_ARCHIVE_BYTES", 10)
    assert baseline.main([*fetch, sources[1]]) == 1
    assert "is larger than 10 bytes" in capsys.readouterr().out
    assert not copy.exists()


def test_a_language_model_scores_a_few_texts_of_each_written_genre(
    staging: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[tuple[str, str]] = []

    class Silent:
        """Stands in for the model: it has no guesses, so no word is expected."""

        name, identity = "ollama:stand-in", "stand-in@1"

        def guesses(self, context: str) -> list[object]:
            return []

    def model(name: str, url: str) -> Silent:
        asked.append((name, url))
        return Silent()

    monkeypatch.setattr(baseline, "OllamaPredictor", model)
    measure = ["measure", "--staging", str(staging), "--variety", "0.5", "--hedges", "10"]
    scored = [*measure, "--model", "ollama:stand-in", "--model-texts", "1", "--expected", "0.5"]
    assert baseline.main(scored) == 0
    assert asked == [("stand-in", "http://127.0.0.1:11434")]
    printed = capsys.readouterr().out
    assert "'scored' texts were also scored by ollama:stand-in" in printed
    table = rows(printed)
    # scored, median share of expected words, scored texts at or above 0.5
    assert table[("masc", "blog")][-3:] == ["1", "0.00", "0"]  # one of its two texts
    assert table[("masc", "email")][-3:] == ["0", "-", "-"]  # too short to measure
    assert table[("masc", "telephone (spoken)")][-3:] == ["0", "-", "-"]  # speech
    assert table[("brown", "news")][-3:] == ["1", "0.00", "0"]
    assert table[("brown", "all genres")][-3:] == ["2", "0.00", "0"]
    assert baseline.main([*measure, "--model", "other:x"]) == 2
    assert "--model expects ollama:NAME" in capsys.readouterr().err

    # One genre can be given another number of texts.
    assert baseline.main([*scored, "--model-more", "blog=2", "--model-more", "news=0"]) == 0
    table = rows(capsys.readouterr().out)
    assert table[("masc", "blog")][-3] == "2"
    assert table[("brown", "news")][-3:] == ["0", "-", "-"]
    assert table[("brown", "editorial")][-3] == "1"
    assert baseline.main([*scored, "--model-more", "blog"]) == 2
    assert "--model-more expects GENRE=N" in capsys.readouterr().err
