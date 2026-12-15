"""The corpus in this repository is well formed (eval/README.md).

Failure messages give counts only. The held-out half must stay unread, so a
failing check here must not print what is in it.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from aitells.evaluate import load_manifest

EVAL = Path(__file__).parent.parent / "eval"
HALVES = ("dev", "heldout")


def rows(half: str) -> list[dict[str, Any]]:
    text = (EVAL / half / "manifest.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


@pytest.mark.parametrize("half", HALVES)
def test_every_listed_text_exists_and_is_listed_once(half: str) -> None:
    entries = load_manifest(EVAL / half / "manifest.jsonl")
    missing = sum(not entry.path.is_file() for entry in entries)
    assert missing == 0, f"{missing} texts in the {half} manifest do not exist"
    repeated = len(entries) - len({entry.path for entry in entries})
    assert repeated == 0, f"{repeated} texts are listed more than once in {half}"
    listed = {entry.path.name for entry in entries}
    unlisted = sum(path.name not in listed for path in (EVAL / half / "texts").glob("*.txt"))
    assert unlisted == 0, f"{unlisted} texts in {half} are not in its manifest"


@pytest.mark.parametrize("half", HALVES)
def test_every_text_says_where_it_came_from(half: str) -> None:
    unsourced = sum(not row.get("source") for row in rows(half))
    assert unsourced == 0, f"{unsourced} texts in {half} have no source"
    unnamed = sum(row["label"] == "ai" and not row.get("generator") for row in rows(half))
    assert unnamed == 0, f"{unnamed} AI texts in {half} do not name their generator"


@pytest.mark.parametrize("half", HALVES)
def test_every_pair_has_one_human_and_one_ai_text(half: str) -> None:
    labels: dict[str, Counter[str]] = {}
    for row in rows(half):
        if "pair" in row:
            labels.setdefault(row["pair"], Counter())[row["label"]] += 1
    uneven = sum(counts != Counter(ai=1, human=1) for counts in labels.values())
    assert uneven == 0, f"{uneven} pairs in {half} are not one human and one AI text"


def test_no_pair_is_in_both_halves() -> None:
    dev, heldout = ({row["pair"] for row in rows(half) if "pair" in row} for half in HALVES)
    shared = len(dev & heldout)
    assert shared == 0, f"{shared} pairs are in both halves"
