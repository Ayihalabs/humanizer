"""The signal registry. Signals register themselves when their module is imported."""

from __future__ import annotations

import re

from aitells.measures import FLAG_WHEN, get_measure
from aitells.model import GROUP_PREFIXES, Scope, Signal

_ID_RE = re.compile(r"[A-Z]{3}\d{3}")
_REGISTRY: dict[str, Signal] = {}


def register(signal: Signal) -> Signal:
    if not _ID_RE.fullmatch(signal.id):
        raise ValueError(f"invalid signal ID: {signal.id!r}")
    if not signal.id.startswith(GROUP_PREFIXES[signal.group]):
        raise ValueError(f"{signal.id}: ID prefix does not match group {signal.group.value!r}")
    if signal.id in _REGISTRY:
        raise ValueError(f"duplicate signal ID: {signal.id}")
    for example in (*signal.flagged_examples, *signal.clean_examples):
        if "\n" in example:
            raise ValueError(f"{signal.id}: examples must be single-line")
    if signal.measure_id:
        get_measure(signal.measure_id)  # raises ValueError if unknown
        if signal.scope is not Scope.DOCUMENT:
            raise ValueError(f"{signal.id}: only document signals can use a measurement")
        if signal.threshold is None or signal.flag_when not in FLAG_WHEN:
            raise ValueError(f"{signal.id}: a measurement needs a threshold and a direction")
    _REGISTRY[signal.id] = signal
    return signal


def all_signals() -> list[Signal]:
    """Every implemented signal, in ID order."""
    _load()
    return [_REGISTRY[key] for key in sorted(_REGISTRY)]


def get_signal(signal_id: str) -> Signal:
    _load()
    try:
        return _REGISTRY[signal_id]
    except KeyError:
        raise ValueError(f"unknown signal ID: {signal_id!r}") from None


def _load() -> None:
    import aitells.signals  # noqa: F401  (importing registers the signals)
