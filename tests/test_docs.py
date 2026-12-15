"""The generated signal reference must match the registry."""

from __future__ import annotations

from pathlib import Path

from aitells.docsgen import DEFAULT_PATH, render_reference
from aitells.registry import all_signals

ROOT = Path(__file__).resolve().parents[1]


def test_reference_is_up_to_date() -> None:
    current = (ROOT / DEFAULT_PATH).read_text(encoding="utf-8")
    assert current == render_reference(), "run: aitells docs --write"


def test_reference_covers_every_signal() -> None:
    rendered = render_reference()
    for signal in all_signals():
        assert f"## {signal.id} {signal.name}" in rendered
        assert signal.caveat in rendered
