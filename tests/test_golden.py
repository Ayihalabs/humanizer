"""Regression snapshot of a full report.

The golden file is produced by the implementation, so it proves stability, not
correctness. Correctness is checked against the spec in the other test files.

Regenerate with: AITELLS_UPDATE_GOLDEN=1 pytest tests/test_golden.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from aitells import analyze
from aitells.report import render_json

GOLDEN = Path(__file__).parent / "golden"


def test_sample_report_matches_golden() -> None:
    text = (GOLDEN / "sample.txt").read_text(encoding="utf-8")
    actual = render_json(analyze(text))
    expected_path = GOLDEN / "sample.report.json"
    if os.environ.get("AITELLS_UPDATE_GOLDEN"):
        expected_path.write_text(actual, encoding="utf-8")
    assert json.loads(actual) == json.loads(expected_path.read_text(encoding="utf-8"))
