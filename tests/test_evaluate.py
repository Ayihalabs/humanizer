"""SPEC section 7: corpus evaluation.

The texts here are synthetic fixtures that exercise the harness. They are not
evidence about how the signals behave on real writing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aitells.cli import main
from aitells.evaluate import (
    ManifestError,
    check_thresholds,
    evaluate,
    load_manifest,
    load_thresholds,
)

DOCS = {
    "ai1.txt": ("ai", "We delve into it. We delve again."),  # 7 words, 2 LEX001
    "ai2.txt": ("ai", "Nothing to see here at all."),  # 6 words, 0
    "human1.txt": ("human", "A plain note about the garden."),  # 6 words, 0
    "human2.txt": ("human", "We delve into the soil today."),  # 6 words, 1 LEX001
    "human3.txt": ("human", "Rain came and went."),  # 4 words, 0
}


@pytest.fixture
def manifest(tmp_path: Path) -> Path:
    lines = []
    for name, (label, text) in DOCS.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
        lines.append(json.dumps({"path": name, "label": label, "source": "synthetic"}))
    path = tmp_path / "manifest.jsonl"
    path.write_text("\n".join(lines) + "\n\n", encoding="utf-8")
    return path


def test_metrics(manifest: Path) -> None:
    result = evaluate(load_manifest(manifest))
    assert result.documents == {"ai": 2, "human": 3}
    data = result.to_dict()["signals"]
    assert data["LEX001"]["ai"] == {"hit_rate": 0.5, "per_1000_words": round(2 / 13 * 1000, 2)}
    assert data["LEX001"]["human"] == {
        "hit_rate": round(1 / 3, 4),
        "per_1000_words": round(1 / 16 * 1000, 2),
    }
    assert data["FMT001"]["ai"] == {"hit_rate": 0.0, "per_1000_words": 0.0}


def test_other_manifest_keys_are_ignored(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("We delve into it.", encoding="utf-8")
    line = {"path": "a.txt", "label": "ai", "pair": "X1", "generator": "m", "note": [1]}
    path = tmp_path / "manifest.jsonl"
    path.write_text(json.dumps(line) + "\n", encoding="utf-8")
    result = evaluate(load_manifest(path))
    assert result.documents == {"ai": 1, "human": 0}
    assert result.signals["LEX001"]["ai"].hits == 1


def test_empty_corpus_reports_null() -> None:
    data = evaluate([]).to_dict()
    assert data["documents"] == {"ai": 0, "human": 0}
    assert data["signals"]["LEX001"]["ai"] == {"hit_rate": None, "per_1000_words": None}


def test_thresholds(manifest: Path) -> None:
    result = evaluate(load_manifest(manifest))
    assert check_thresholds(result, {"LEX001": {"max_human_hit_rate": 0.5}}) == []
    assert check_thresholds(result, {"LEX001": {"min_ai_hit_rate": 0.5}}) == []
    (violation,) = check_thresholds(result, {"LEX001": {"max_human_hit_rate": 0.2}})
    assert "LEX001" in violation and "max_human_hit_rate" in violation
    (violation,) = check_thresholds(result, {"FMT001": {"min_ai_hit_rate": 0.1}})
    assert "FMT001" in violation


def test_threshold_on_an_empty_label_is_skipped() -> None:
    assert check_thresholds(evaluate([]), {"LEX001": {"min_ai_hit_rate": 1.0}}) == []


def test_cli_exit_codes(manifest: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    passing = tmp_path / "pass.json"
    passing.write_text('{"LEX001": {"max_human_hit_rate": 0.5}}', encoding="utf-8")
    failing = tmp_path / "fail.json"
    failing.write_text('{"LEX001": {"max_human_hit_rate": 0.0}}', encoding="utf-8")
    assert main(["eval", str(manifest), "--thresholds", str(passing)]) == 0
    assert main(["eval", str(manifest), "--thresholds", str(failing)]) == 1
    assert "threshold violated" in capsys.readouterr().err
    assert main(["eval", str(manifest), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["documents"] == {"ai": 2, "human": 3}


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        "[1, 2]",
        '{"label": "ai"}',
        '{"path": "", "label": "ai"}',
        '{"path": "a.txt", "label": "robot"}',
    ],
)
def test_bad_manifest_lines(tmp_path: Path, line: str) -> None:
    path = tmp_path / "manifest.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(ManifestError, match=r"manifest\.jsonl:1"):
        load_manifest(path)


def test_missing_text_file(tmp_path: Path) -> None:
    path = tmp_path / "manifest.jsonl"
    path.write_text('{"path": "gone.txt", "label": "ai"}\n', encoding="utf-8")
    with pytest.raises(ManifestError, match="cannot read"):
        evaluate(load_manifest(path))


@pytest.mark.parametrize(
    "content",
    [
        "[]",
        '{"NOPE001": {}}',
        '{"LEX001": 3}',
        '{"LEX001": {"max_ai_hit_rate": 0.1}}',
        '{"LEX001": {"max_human_hit_rate": "low"}}',
        '{"LEX001": {"max_human_hit_rate": true}}',
        "{broken",
    ],
)
def test_bad_thresholds(tmp_path: Path, content: str) -> None:
    path = tmp_path / "thresholds.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ManifestError):
        load_thresholds(path)


def test_repository_thresholds_file_is_valid() -> None:
    root = Path(__file__).resolve().parents[1]
    load_thresholds(root / "eval" / "thresholds.json")
    load_manifest(root / "eval" / "dev" / "manifest.jsonl")


def test_measurement_means(manifest: Path) -> None:
    result = evaluate(load_manifest(manifest))
    data = result.to_dict()["measurements"]
    assert list(data) == [
        "mean_sentence_length",
        "sentence_length_cv",
        "short_sentence_share",
        "paragraph_length_cv",
        "lexical_variety",
        "hedges_per_1000_words",
        "em_dashes_per_1000_words",
        "expected_word_share",
        "unsupported_per_1000_words",
    ]
    # ai: sentences of 4 and 3 words (mean 3.5), then one of 6. human: 6, 6 and 4.
    assert data["mean_sentence_length"] == {
        "ai": {"documents": 2, "mean": 4.75},
        "human": {"documents": 3, "mean": 5.33},
    }
    # The fixture texts are too short for every other measurement.
    assert data["lexical_variety"] == {
        "ai": {"documents": 0, "mean": None},
        "human": {"documents": 0, "mean": None},
    }


def test_measurement_means_skip_documents_without_a_value(tmp_path: Path) -> None:
    long_text = " ".join(f"w{i}" for i in range(250)) + "."
    (tmp_path / "long.txt").write_text(long_text, encoding="utf-8")
    (tmp_path / "short.txt").write_text("Too short to measure.", encoding="utf-8")
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(
        '{"path": "long.txt", "label": "ai"}\n{"path": "short.txt", "label": "ai"}\n',
        encoding="utf-8",
    )
    data = evaluate(load_manifest(manifest)).to_dict()
    assert data["documents"] == {"ai": 2, "human": 0}
    assert data["measurements"]["lexical_variety"]["ai"] == {"documents": 1, "mean": 1.0}
    assert data["measurements"]["mean_sentence_length"]["ai"] == {"documents": 2, "mean": 127.0}


def test_text_output_lists_the_measurements(
    manifest: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["eval", str(manifest)]) == 0
    out = capsys.readouterr().out
    assert "measurement (mean)" in out
    assert "mean_sentence_length" in out and "4.75" in out and "5.33" in out
    assert "n/a" in out


# --- languages (SPEC sections 7 and 15) ------------------------------------

FRENCH_TEXT = "Le chat est sur la table et il est noir. " * 8  # 72 words


def _manifest(tmp_path: Path, rows: list[dict[str, str]], texts: dict[str, str]) -> Path:
    for name, text in texts.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    path = tmp_path / "manifest.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    return path


def test_a_row_can_name_its_language(tmp_path: Path) -> None:
    rows = [
        {"path": "a.txt", "label": "ai", "language": "fr"},
        {"path": "b.txt", "label": "human"},
    ]
    path = _manifest(tmp_path, rows, {"a.txt": "x", "b.txt": "y"})
    assert [entry.language for entry in load_manifest(path)] == ["fr", None]


def test_an_unknown_language_in_a_row_is_an_invalid_manifest(tmp_path: Path) -> None:
    path = _manifest(tmp_path, [{"path": "a.txt", "label": "ai", "language": "de"}], {"a.txt": "x"})
    with pytest.raises(ManifestError, match="'language' must be one of"):
        load_manifest(path)


def test_a_signal_counts_only_the_texts_it_was_run_on(tmp_path: Path) -> None:
    rows = [
        {"path": "fr.txt", "label": "ai", "language": "fr"},
        {"path": "en.txt", "label": "ai", "language": "en"},
        {"path": "auto.txt", "label": "human"},
    ]
    texts = {"fr.txt": FRENCH_TEXT, "en.txt": "We delve into it.", "auto.txt": FRENCH_TEXT}
    result = evaluate(load_manifest(_manifest(tmp_path, rows, texts)))
    # LEX001 is set for both languages, STR002 for English only.
    assert result.documents == {"ai": 2, "human": 1}
    assert result.signals["LEX001"]["ai"].documents == 2
    assert result.signals["LEX001"]["human"].documents == 1
    assert result.signals["STR002"]["ai"].documents == 1
    assert result.signals["STR002"]["human"].documents == 0  # detected as French
    assert result.signals["STR002"]["human"].hit_rate is None


def test_a_signal_run_on_no_text_is_left_out(tmp_path: Path) -> None:
    rows = [{"path": "fr.txt", "label": "ai", "language": "fr"}]
    result = evaluate(load_manifest(_manifest(tmp_path, rows, {"fr.txt": FRENCH_TEXT})))
    assert "LEX001" in result.signals
    assert "STR002" not in result.signals
    assert check_thresholds(result, {"STR002": {"min_ai_hit_rate": 1.0}}) == []


def test_the_language_given_applies_to_rows_that_name_none(tmp_path: Path) -> None:
    rows = [{"path": "a.txt", "label": "ai"}]
    entries = load_manifest(_manifest(tmp_path, rows, {"a.txt": FRENCH_TEXT}))
    assert "STR002" not in evaluate(entries).signals  # detected: French
    assert "STR002" in evaluate(entries, language="en").signals  # read as English


def test_eval_takes_a_language_on_the_command_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _manifest(tmp_path, [{"path": "a.txt", "label": "ai"}], {"a.txt": FRENCH_TEXT})
    assert main(["eval", str(path), "--format", "json"]) == 0
    assert "STR002" not in json.loads(capsys.readouterr().out)["signals"]
    assert main(["eval", str(path), "--format", "json", "--language", "en"]) == 0
    assert "STR002" in json.loads(capsys.readouterr().out)["signals"]
