"""Paper data types (SPEC section 9.2, 9.9, 9.10)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class PaperError(ValueError):
    """The input cannot be read as a paper."""


class BlockKind(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    EXCLUDED = "excluded"


@dataclass(frozen=True, slots=True)
class RawBlock:
    """A block as a format reader produces it, before exclusions and spans."""

    kind: BlockKind
    text: str
    level: int = 0
    page: int | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class Block:
    index: int
    kind: BlockKind
    text: str
    level: int
    page: int | None
    reason: str
    section: int
    start: int | None
    end: int | None


@dataclass(frozen=True, slots=True)
class Section:
    index: int
    title: str
    level: int
    first_block: int
    end_block: int  # exclusive


@dataclass(frozen=True, slots=True)
class Help:
    """What a model's labels did to a paper's blocks (SPEC section 9.11)."""

    name: str
    sent: bool  # whether the blocks' words left this computer
    blocks: int
    changed: int
    batches: int
    unanswered: int  # batches without a usable answer; there the rules stand

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "sent": self.sent,
            "blocks": self.blocks,
            "changed": self.changed,
            "batches": self.batches,
            "unanswered": self.unanswered,
        }


@dataclass(frozen=True, slots=True)
class Paper:
    name: str
    format: str
    pages: int | None
    blocks: tuple[Block, ...]
    sections: tuple[Section, ...]
    text: str  # the analysed text
    reader: Help | None = None  # the model that helped to read it, if one did
