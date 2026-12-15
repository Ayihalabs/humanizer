"""Papers: structured input, a per-section report and the HTML report view
(SPEC sections 9 to 11).
"""

from aitells.paper.load import load_paper, paper_from_text
from aitells.paper.model import Block, BlockKind, Paper, PaperError, Section
from aitells.paper.report import PaperReport, analyze_paper
from aitells.paper.view import render_html

__all__ = [
    "Block",
    "BlockKind",
    "Paper",
    "PaperError",
    "PaperReport",
    "Section",
    "analyze_paper",
    "load_paper",
    "paper_from_text",
    "render_html",
]
