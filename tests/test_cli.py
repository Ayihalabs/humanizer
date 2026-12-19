"""SPEC section 6: the command line."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from aitells.cli import main
from aitells.registry import all_signals
from builders import make_typeset_pdf

TEXT = "We delve into it. I hope this helps!"


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    path = tmp_path / "sample.txt"
    path.write_text(TEXT, encoding="utf-8")
    return path


def test_analyze_json(sample: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["analyze", str(sample), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["by_signal"] == {"FMT001": 1, "LEX001": 1}


def test_analyze_text_is_the_default(sample: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["analyze", str(sample)]) == 0
    out = capsys.readouterr().out
    assert "LEX001 stock-vocabulary [weak]" in out
    assert "not proof" in out


def test_analyze_stdin(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(TEXT))
    assert main(["analyze", "-", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["total"] == 2


def test_analyze_only_and_disable(sample: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["analyze", str(sample), "--format", "json", "--only", "LEX001,FMT001"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["total"] == 2
    assert main(["analyze", str(sample), "--format", "json", "--disable", "LEX001"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["by_signal"] == {"FMT001": 1}


def test_analyze_unknown_signal_is_a_usage_error(
    sample: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(sample), "--only", "NOPE"]) == 2
    assert "unknown signal ID" in capsys.readouterr().err


def test_analyze_missing_file_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(tmp_path / "missing.txt")]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_analyze_non_utf8_is_a_usage_error(tmp_path: Path) -> None:
    path = tmp_path / "latin1.txt"
    path.write_bytes(b"caf\xe9")
    assert main(["analyze", str(path)]) == 2


def test_signals_lists_every_signal(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["signals"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == [s.id for s in all_signals()]


def test_docs_write_then_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "SIGNALS.md"
    assert main(["docs", "--check", "--path", str(path)]) == 1
    assert main(["docs", "--write", "--path", str(path)]) == 0
    assert main(["docs", "--check", "--path", str(path)]) == 0
    path.write_text(path.read_text(encoding="utf-8") + "edited\n", encoding="utf-8")
    assert main(["docs", "--check", "--path", str(path)]) == 1
    capsys.readouterr()


def test_eval_empty_manifest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text("", encoding="utf-8")
    assert main(["eval", str(manifest)]) == 0
    assert "Documents: 0 ai, 0 human" in capsys.readouterr().out


def test_eval_invalid_manifest_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text('{"path": "a.txt", "label": "robot"}\n', encoding="utf-8")
    assert main(["eval", str(manifest)]) == 2
    assert "label" in capsys.readouterr().err


PAPER = "# Introduction\n\nWe delve into it.\n\n# References\n\n[1] A delve reference.\n"


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    path = tmp_path / "paper.md"
    path.write_text(PAPER, encoding="utf-8")
    return path


def test_paper_text_is_the_default(paper: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["paper", str(paper)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("paper.md (markdown): 1 finding in 4 words analysed")
    assert "not proof" in out


def test_paper_json(paper: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["paper", str(paper), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["source"] == {"name": "paper.md", "format": "markdown", "pages": None}
    assert [b["kind"] for b in data["blocks"]] == ["heading", "paragraph", "heading", "excluded"]
    assert data["summary"]["by_signal"] == {"LEX001": 1}


def test_paper_html_to_a_file(
    paper: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "report.html"
    assert main(["paper", str(paper), "--format", "html", "--output", str(output)]) == 0
    assert capsys.readouterr().out == f"wrote {output}\n"
    html = output.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>") and "<mark" in html


def test_paper_html_to_standard_output(paper: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["paper", str(paper), "--format", "html"]) == 0
    assert capsys.readouterr().out.startswith("<!DOCTYPE html>")


def test_paper_only_and_disable(paper: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["paper", str(paper), "--format", "json", "--disable", "LEX001"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["total"] == 0
    assert main(["paper", str(paper), "--format", "json", "--only", "LEX001"]) == 0
    assert json.loads(capsys.readouterr().out)["signals_run"] == ["LEX001"]


@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        ("paper.rtf", [], "unsupported file type"),
        ("missing.md", [], "cannot read"),
        ("paper.md", ["--only", "NOPE"], "unknown signal ID"),
        ("paper.md", ["--output", "no-such-dir/report.txt"], "cannot write"),
    ],
)
def test_paper_usage_errors(
    paper: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    arguments: list[str],
    message: str,
) -> None:
    if name == "paper.rtf":
        (tmp_path / name).write_text("text", encoding="utf-8")
    arguments = [a.replace("no-such-dir", str(tmp_path / "no-such-dir")) for a in arguments]
    assert main(["paper", str(tmp_path / name), *arguments]) == 2
    assert message in capsys.readouterr().err


def test_text_listings_include_the_measurements(
    sample: Path, paper: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for command in ("analyze", "paper"):
        path = sample if command == "analyze" else paper
        assert main([command, str(path)]) == 0
        out = capsys.readouterr().out
        assert "Measurements:\n  Mean sentence length: " in out
        assert "  Lexical variety: not measured (needs at least 200 words)" in out


# --- a model that helps to read a PDF (SPEC section 9.11) --------------------


class FakeReader:
    """Stands in for a reader: calls the first block a table."""

    remote = False

    def __init__(self, model: str, *where: str) -> None:
        if model == "nothing":
            raise ValueError("Ollama has no model named nothing")
        self.name = f"fake:{model}"
        self.identity = self.name
        self.where = where

    def label(self, question: str, numbers: Sequence[int]) -> str:
        labels = {str(number): "prose" for number in numbers}
        labels[str(numbers[0])] = "table"
        return json.dumps({"labels": labels})


@pytest.fixture
def typeset(tmp_path: Path) -> Path:
    pytest.importorskip("pypdf")
    path = tmp_path / "Paper.PDF"
    lines = [
        ("Age 45 12 Sex 40 17", "regular", 10.0, 72.0, 700.0),
        ("We asked forty people about their sleep.", "regular", 10.0, 72.0, 670.0),
    ]
    path.write_bytes(make_typeset_pdf([lines]))
    return path


def test_paper_with_a_reader(
    typeset: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("aitells.cli.OllamaLabeller", FakeReader)
    monkeypatch.setattr("aitells.cli.ClaudeLabeller", FakeReader)
    kept = tmp_path / "kept"
    arguments = ["paper", str(typeset), "--format", "json", "--reader-cache", str(kept)]
    assert main([*arguments, "--reader", "ollama:gemma4:e4b"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [(b["kind"], b["reason"]) for b in data["blocks"]] == [
        ("excluded", "table"),
        ("paragraph", ""),
    ]
    assert data["reader"]["name"] == "fake:gemma4:e4b"
    assert (data["reader"]["blocks"], data["reader"]["changed"]) == (2, 1)
    assert len(list(kept.glob("*.json"))) == 1
    assert main(["paper", str(typeset), "--reader", "claude:claude-opus-5-5"]) == 0
    assert "Reader: fake:claude-opus-5-5" in capsys.readouterr().out
    assert main(["paper", str(typeset), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["reader"] is None


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--reader-cache", "kept"], "--reader-cache needs --reader"),
        (["--reader", "gemma4:e4b"], "--reader expects ollama:NAME or claude:NAME"),
        (["--reader", "openai:gpt"], "--reader expects ollama:NAME or claude:NAME"),
        (["--reader", "ollama:nothing"], "Ollama has no model named nothing"),
        (["--reader", "ollama:gemma4:e4b", "--model-url", "http://example.org"], "this computer"),
    ],
)
def test_paper_reader_usage_errors(
    typeset: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    message: str,
) -> None:
    if "nothing" in arguments[-1]:
        monkeypatch.setattr("aitells.cli.OllamaLabeller", FakeReader)
    assert main(["paper", str(typeset), *arguments]) == 2
    assert message in capsys.readouterr().err


def test_a_reader_is_for_pdf_files(paper: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["paper", str(paper), "--reader", "ollama:gemma4:e4b"]) == 2
    assert "--reader is for PDF files" in capsys.readouterr().err


# --- languages (SPEC sections 6 and 15) ------------------------------------

FRENCH = (
    "Le chat est sur la table et il est noir. Il dort. " * 8 + "Il est important de noter ce point."
)


@pytest.fixture
def french(tmp_path: Path) -> Path:
    path = tmp_path / "texte.txt"
    path.write_text(FRENCH, encoding="utf-8")
    return path


def test_the_language_is_detected_by_default(
    french: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(french), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["language"] == {"code": "fr", "detected": True, "matches": True}
    assert data["summary"]["by_signal"] == {"LEX002": 1}
    assert main(["analyze", str(french)]) == 0
    assert "\nLanguage: French (detected).\n" in capsys.readouterr().out


def test_the_language_can_be_named(french: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["analyze", str(french), "--format", "json", "--language", "en"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["language"] == {"code": "en", "detected": False, "matches": False}
    assert data["summary"]["total"] == 0
    assert main(["analyze", str(french), "--language", "fr", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["language"]["detected"] is False


def test_an_unknown_language_is_bad_usage(french: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["analyze", str(french), "--language", "de"])
    assert stopped.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_a_signal_not_set_for_the_language_is_bad_usage(
    french: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(french), "--only", "STR002"]) == 2
    assert "STR002 is not set for French text" in capsys.readouterr().err


def test_a_judge_with_a_french_text_is_bad_usage_and_sends_nothing(
    french: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("a program was started")

    monkeypatch.setattr("subprocess.run", never)
    assert main(["analyze", str(french), "--judge", "claude:claude-opus-5-5"]) == 2
    assert "tried on English text only" in capsys.readouterr().err


def test_a_french_paper_report_names_its_language(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paper = tmp_path / "article.md"
    paper.write_text(f"# Titre\n\n## Introduction\n\n{FRENCH}\n", encoding="utf-8")
    assert main(["paper", str(paper), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["language"] == {"code": "fr", "detected": True, "matches": True}
    assert main(["paper", str(paper)]) == 0
    assert "\nLanguage: French (detected).\n" in capsys.readouterr().out
    assert main(["paper", str(paper), "--format", "html", "--language", "en"]) == 0
    html = capsys.readouterr().out
    assert '<p class="meta warn">Language: English (as asked). Fewer than 15%' in html
    assert main(["paper", str(paper), "--format", "html"]) == 0
    assert '<p class="meta">Language: French (detected).</p>' in capsys.readouterr().out
