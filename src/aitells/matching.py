"""Shared building blocks for matching text: phrase lists and overlap rules."""

from __future__ import annotations

import re
from collections.abc import Iterable

from aitells.text import Span


def phrase_regex(phrases: Iterable[str]) -> re.Pattern[str]:
    """Compile a phrase list under the matching rule of SPEC section 5.2."""
    alternatives = []
    # Longest first, so that at any position the longest listed phrase wins.
    for phrase in sorted(set(phrases), key=lambda p: (-len(p), p)):
        tokens = [re.escape(token).replace("'", "['’]") for token in phrase.split()]
        alternatives.append(r"\s+".join(tokens))
    return re.compile(r"(?<!\w)(?:" + "|".join(alternatives) + r")(?!\w)", re.IGNORECASE)


def drop_overlaps(candidates: Iterable[Span]) -> list[Span]:
    """Resolve overlaps per SPEC section 3: leftmost wins, then longest."""
    kept: list[Span] = []
    last_end = -1
    for span in sorted(set(candidates), key=lambda s: (s.start, -(s.end - s.start))):
        if span.start >= last_end:
            kept.append(span)
            last_end = span.end
    return kept
