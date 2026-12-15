#!/usr/bin/env python3
"""Measure how well aitells reads a research article out of its PDF.

The answer key is the article's XML full text, which says what every piece of
the article is: body paragraph, section title, abstract, caption, table,
reference. The corpus build left that XML in the working folder. The PDF of
the same article comes from Europe PMC's bulk file server.

Two commands:

    fetch    download the PDFs of some development-half articles
    measure  compare what aitells extracts from each PDF with the article's XML,
             with or without a model that helps to read the PDF

Development half only. Identifiers are read from the development manifest, and
of the corpus cache only the files named after those identifiers are opened.

Needs the aitells package with its PDF extra; otherwise standard library only.
The rules and the results are in eval/README.md.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from aitells.claude_cli import ClaudeLabeller
from aitells.ollama import DEFAULT_URL, OllamaLabeller
from aitells.paper.labels import Labeller
from aitells.paper.load import load_paper
from aitells.paper.model import BlockKind, Paper, PaperError

BULK = "https://ftp.ebi.ac.uk/pub/databases/pmc/pdf/OA"
USER_AGENT = "corpus-builder/0.1"
MAX_ARCHIVE_BYTES = 12 * 1024 * 1024
MAX_PDF_BYTES = 24 * 1024 * 1024
MAX_XML_BYTES = 8 * 1024 * 1024
DEFAULT_COUNT = 12
DEFAULT_BUDGET = 50 * 1024 * 1024

# A run of this many words identifies where a piece of text came from.
GRAM = 4
# Reading order is compared on runs of this many words.
ORDER_GRAM = 3
# A paragraph is recognised by its first words.
START_WORDS = 5
MIN_PARAGRAPH_WORDS = 8
# This many words in a row from somewhere else make a paragraph mixed.
FOREIGN_RUN = 4

# Where analysed words can come from, most wanted first. A run of words found
# in two parts of the article counts for the earlier one.
ORIGINS = ("body", "abstract", "back", "captions", "tables", "references", "front")
OTHER = "other"

FLOATS = frozenset({"fig", "fig-group", "table-wrap", "table-wrap-group"})
NOT_TEXT = frozenset(
    {
        "tex-math",
        "disp-formula",
        "graphic",
        "inline-graphic",
        "media",
        "supplementary-material",
        "object-id",
    }
)
# These sit inside a paragraph and hold paragraphs of their own.
CONTAINERS = frozenset({"list", "def-list", "disp-quote", "boxed-text", "statement"})
STANDARD_TITLES = ("abstract", "references", "acknowledgements", "acknowledgments")

_ID_RE = re.compile(r"texts/(pmc\d+)-")
_WORD_RE = re.compile(r"[^\W\d_]+")

Words = tuple[str, ...]


# --------------------------------------------------------------------------
# Which articles


def development_ids(manifest: Path) -> list[str]:
    """The articles of the development half, as `PMC` identifiers."""
    found = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line.strip():
            match = _ID_RE.match(str(json.loads(line).get("path", "")))
            if match:
                found.add(match.group(1).upper())
    return sorted(found)


def in_fixed_order(pmcids: Iterable[str]) -> list[str]:
    """A shuffle that depends on nothing but the identifiers."""
    return sorted(pmcids, key=lambda pmcid: hashlib.sha256(f"extraction:{pmcid}".encode()).digest())


def bulk_address(pmcid: str) -> str:
    """Where the bulk server keeps the archive with an article's PDF."""
    number = int(pmcid.removeprefix("PMC"))
    return f"{BULK}/PMCxxxx{number // 10000 + 1:03d}/{pmcid}.zip"


# --------------------------------------------------------------------------
# Fetch


def pdf_in(archive: bytes) -> bytes | None:
    """The article's PDF from the archive, read in memory; None if there is none.

    An archive holds one PDF. If it ever holds more, the largest is the article.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as opened:
            members = [
                info
                for info in opened.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(".pdf")
                and info.file_size <= MAX_PDF_BYTES
            ]
            for info in sorted(members, key=lambda info: info.file_size, reverse=True):
                with opened.open(info) as member:
                    data = member.read(MAX_PDF_BYTES + 1)
                if len(data) <= MAX_PDF_BYTES and data.startswith(b"%PDF-"):
                    return data
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
        return None
    return None


def download(url: str) -> bytes | None:
    """The file at ``url``; None when the server has none. The server drops some connections."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    problem: Exception = RuntimeError("no attempt was made")
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data: bytes = response.read(MAX_ARCHIVE_BYTES + 1)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            problem = error
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            problem = error
        else:
            return data
        time.sleep(2 * (attempt + 1))
    raise SystemExit(f"error: could not fetch {url}: {problem}")


def folder(staging: Path) -> Path:
    return staging / "extraction" / "pdf"


def answer_key(staging: Path, pmcid: str) -> Path:
    return staging / "cache" / f"{pmcid}.xml"


def fetch(args: argparse.Namespace) -> int:
    target = folder(args.staging)
    target.mkdir(parents=True, exist_ok=True)
    kept = requests = downloaded = 0
    skipped: Counter[str] = Counter()
    stopped = ""
    for pmcid in in_fixed_order(development_ids(args.manifest)):
        if kept >= args.count:
            break
        path = target / f"{pmcid}.pdf"
        if path.exists():
            kept += 1
            continue
        key = answer_key(args.staging, pmcid)
        if not key.is_file() or key.stat().st_size == 0:
            skipped["no XML in the working folder"] += 1
            continue
        if downloaded >= args.max_bytes:
            stopped = "the download limit was reached"
            break
        archive = download(bulk_address(pmcid))
        requests += 1
        time.sleep(args.pause)
        if archive is None:
            skipped["no archive on the server"] += 1
            continue
        if downloaded + len(archive) > args.max_bytes or len(archive) > MAX_ARCHIVE_BYTES:
            stopped = "the next archive would pass the download limit"
            break
        downloaded += len(archive)
        pdf = pdf_in(archive)
        if pdf is None:
            skipped["no PDF in the archive"] += 1
            continue
        path.write_bytes(pdf)
        kept += 1
    print(f"PDFs in {target}: {kept} of {args.count} wanted")
    print(f"requests: {requests}; downloaded: {downloaded / 1024 / 1024:.1f} MB")
    for reason, count in sorted(skipped.items()):
        print(f"skipped, {reason}: {count}")
    if stopped:
        print(f"stopped early: {stopped}")
    return 0


# --------------------------------------------------------------------------
# The answer key


def words_of(text: str) -> Words:
    """Lower-case words. Digits and marks are left out, so a citation number
    set against a word, or a missing one, changes nothing."""
    return tuple(_WORD_RE.findall(unicodedata.normalize("NFKC", text).lower()))


@dataclass(frozen=True)
class Truth:
    """What the XML says the article consists of, as words."""

    body: tuple[Words, ...]  # the paragraphs of the body, in reading order
    titles: tuple[Words, ...]  # the section titles of the body
    all_titles: frozenset[Words]  # every title in the article
    parts: dict[str, tuple[Words, ...]]  # the other origins, as pieces of text


def read_truth(xml: bytes) -> Truth:
    if len(xml) > MAX_XML_BYTES or b"<!ENTITY" in xml:
        raise ValueError("unsafe or oversized XML")
    root = ET.fromstring(xml)
    front, body, back = root.find("front"), root.find("body"), root.find("back")
    if body is None:
        raise ValueError("the XML has no body")

    figures = [node for node in root.iter() if _local(node.tag) == "fig"]
    tables = [node for node in root.iter() if _local(node.tag) == "table-wrap"]
    captions = [_caption(node) for node in figures + tables]
    cells = [
        _spaced(part, NOT_TEXT)
        for node in tables
        for part in node
        if _local(part.tag) not in ("label", "caption")
    ]
    references = [
        _spaced(ref, NOT_TEXT) for listing in root.iter("ref-list") for ref in listing.iter("ref")
    ]
    abstracts = [] if front is None else list(front.iter("abstract"))
    abstract = [text for node in abstracts for text in _paragraphs(node)]
    front_text = [] if front is None else [_spaced(front, NOT_TEXT | {"abstract"})]
    back_text = [] if back is None else list(_paragraphs(back))

    titles = [_mixed(title, NOT_TEXT) for sec in body.iter("sec") for title in sec.findall("title")]
    every_title = [_mixed(node, NOT_TEXT) for node in root.iter() if _is_title(node)]
    return Truth(
        body=_pieces(_paragraphs(body)),
        titles=_pieces(titles),
        all_titles=frozenset(_pieces(every_title)) | {(name,) for name in STANDARD_TITLES},
        parts={
            "abstract": _pieces(abstract),
            "back": _pieces(back_text),
            "captions": _pieces(captions),
            "tables": _pieces(cells),
            "references": _pieces(references),
            "front": _pieces(front_text),
        },
    )


def _pieces(texts: Iterable[str]) -> tuple[Words, ...]:
    return tuple(words for words in map(words_of, texts) if words)


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _is_title(node: ET.Element) -> bool:
    return _local(node.tag) in ("title", "article-title")


def _mixed(node: ET.Element, leave: frozenset[str] | set[str]) -> str:
    """Running text, as written: `micro<italic>RNA</italic>` is one word."""
    parts = [node.text or ""]
    for child in node:
        if _local(child.tag) not in leave:
            parts.append(_mixed(child, leave))
        parts.append(child.tail or "")
    return "".join(parts)


def _spaced(node: ET.Element, leave: frozenset[str] | set[str]) -> str:
    """Text of structured markup, where neighbouring elements are separate words."""
    parts = [node.text or ""]
    for child in node:
        if _local(child.tag) not in leave:
            parts.append(_spaced(child, leave))
        parts.append(child.tail or "")
    return " ".join(parts)


_INSIDE_PARAGRAPH = FLOATS | NOT_TEXT | CONTAINERS


def _paragraphs(node: ET.Element) -> Iterator[str]:
    """The paragraphs under ``node`` in reading order, without figures, tables,
    reference lists and titles."""
    for child in node:
        tag = _local(child.tag)
        if tag in FLOATS or tag in NOT_TEXT or tag in ("ref-list", "title", "label"):
            continue
        if tag == "p":
            yield _mixed(child, _INSIDE_PARAGRAPH)
        yield from _paragraphs(child)


def _caption(node: ET.Element) -> str:
    parts = [
        _spaced(part, NOT_TEXT) if _local(part.tag) == "label" else _mixed(part, NOT_TEXT)
        for part in node
        if _local(part.tag) in ("label", "caption")
    ]
    return " ".join(parts)


# --------------------------------------------------------------------------
# Compare


@dataclass
class Scores:
    """Counts for one article, or summed over several."""

    articles: int = 0
    pages: int = 0
    # Where the words of the body went.
    body_words: int = 0
    body_analysed: int = 0
    body_excluded: Counter[str] = field(default_factory=Counter)
    body_heading: int = 0
    # Reading order.
    order_runs: int = 0
    order_matched: int = 0
    # Where the analysed words came from.
    analysed_words: int = 0
    origin: Counter[str] = field(default_factory=Counter)
    # Section titles.
    titles: int = 0
    titles_found: int = 0
    headings: int = 0
    headings_false: int = 0
    # Paragraphs.
    starts: int = 0
    starts_found: int = 0
    paragraphs: int = 0
    paragraphs_right: int = 0
    paragraphs_mixed: int = 0

    def add(self, other: Scores) -> None:
        for name, value in vars(other).items():
            if isinstance(value, Counter):
                getattr(self, name).update(value)
            else:
                setattr(self, name, getattr(self, name) + value)

    @property
    def body_missing(self) -> int:
        return (
            self.body_words
            - self.body_analysed
            - sum(self.body_excluded.values())
            - self.body_heading
        )


def grams(pieces: Iterable[Sequence[str]], size: int = GRAM) -> frozenset[Words]:
    return frozenset(
        tuple(piece[i : i + size]) for piece in pieces for i in range(len(piece) - size + 1)
    )


def covered(words: Sequence[str], known: frozenset[Words]) -> list[bool]:
    """For each word, whether a run of GRAM words that holds it is in ``known``."""
    marks = [False] * len(words)
    for i in range(len(words) - GRAM + 1):
        if tuple(words[i : i + GRAM]) in known:
            marks[i : i + GRAM] = [True] * GRAM
    return marks


def origins(words: Sequence[str], known: Sequence[tuple[str, frozenset[Words]]]) -> list[str]:
    """For each word, the first origin in ``known`` with a run of GRAM words that holds it."""
    rank = [len(known)] * len(words)
    for i in range(len(words) - GRAM + 1):
        run = tuple(words[i : i + GRAM])
        for position, (_, runs) in enumerate(known):
            if run in runs:
                for j in range(i, i + GRAM):
                    rank[j] = min(rank[j], position)
                break
    return [known[r][0] if r < len(known) else OTHER for r in rank]


def in_order(truth: Sequence[str], found: Sequence[str]) -> tuple[int, int]:
    """How many of the truth's runs of ORDER_GRAM words appear in ``found`` in
    the same order, and how many runs there are."""
    first = [tuple(truth[i : i + ORDER_GRAM]) for i in range(len(truth) - ORDER_GRAM + 1)]
    second = [tuple(found[i : i + ORDER_GRAM]) for i in range(len(found) - ORDER_GRAM + 1)]
    matcher = SequenceMatcher(None, first, second, autojunk=False)
    return sum(block.size for block in matcher.get_matching_blocks()), len(first)


def longest_foreign_run(marks: Sequence[str]) -> int:
    longest = current = 0
    for mark in marks:
        current = 0 if mark == "body" else current + 1
        longest = max(longest, current)
    return longest


def compare(paper: Paper, truth: Truth) -> Scores:
    scores = Scores(articles=1, pages=paper.pages or 0)
    analysed = [words_of(b.text) for b in paper.blocks if b.kind is BlockKind.PARAGRAPH]
    headings = [words_of(b.text) for b in paper.blocks if b.kind is BlockKind.HEADING]
    excluded: dict[str, list[Words]] = {}
    for block in paper.blocks:
        if block.kind is BlockKind.EXCLUDED:
            excluded.setdefault(block.reason, []).append(words_of(block.text))

    # Where the words of the body went.
    in_analysed = grams(analysed)
    in_excluded = {reason: grams(pieces) for reason, pieces in excluded.items()}
    in_headings = grams(headings)
    for paragraph in truth.body:
        if len(paragraph) < GRAM:
            continue
        scores.body_words += len(paragraph)
        kept = covered(paragraph, in_analysed)
        dropped = {reason: covered(paragraph, runs) for reason, runs in in_excluded.items()}
        titled = covered(paragraph, in_headings)
        for i in range(len(paragraph)):
            if kept[i]:
                scores.body_analysed += 1
            elif reason := next((r for r, marks in dropped.items() if marks[i]), ""):
                scores.body_excluded[reason] += 1
            elif titled[i]:
                scores.body_heading += 1

    # Reading order.
    scores.order_matched, scores.order_runs = in_order(
        [word for paragraph in truth.body for word in paragraph],
        [word for paragraph in analysed for word in paragraph],
    )

    # Where the analysed words came from, and the paragraphs.
    known = [("body", grams(truth.body))]
    known += [(name, grams(truth.parts.get(name, ()))) for name in ORIGINS[1:]]
    starts = {p[:START_WORDS] for p in truth.body if len(p) >= MIN_PARAGRAPH_WORDS}
    begun = {p[:START_WORDS] for p in analysed}
    scores.starts = len(starts)
    scores.starts_found = len(starts & begun)
    for paragraph in analysed:
        marks = origins(paragraph, known)
        scores.analysed_words += len(paragraph)
        scores.origin.update(marks)
        if len(paragraph) >= MIN_PARAGRAPH_WORDS and marks.count("body") * 2 >= len(marks):
            scores.paragraphs += 1
            scores.paragraphs_right += paragraph[:START_WORDS] in starts
            scores.paragraphs_mixed += longest_foreign_run(marks) >= FOREIGN_RUN

    # Section titles.
    found_titles = set(headings)
    scores.titles = len(truth.titles)
    scores.titles_found = sum(title in found_titles for title in truth.titles)
    scores.headings = len(headings)
    scores.headings_false = sum(heading not in truth.all_titles for heading in headings)
    return scores


# --------------------------------------------------------------------------
# Report


def share(part: int, whole: int) -> str:
    return f"{100 * part / whole:5.1f}%" if whole else "    -"


def _row(label: str, cells: Iterable[str]) -> str:
    return f"{label:<12}" + "".join(f"{cell:>9}" for cell in cells)


def tables(rows: Sequence[tuple[str, Scores]]) -> list[str]:
    """The three tables, one line per row of ``rows``."""
    lines = ["Where the words of the body went (share of the body's words)"]
    lines.append(
        _row("", ["pages", "words", "analysed", "in order", "excluded", "heading", "lost"])
    )
    for label, s in rows:
        cells = [
            str(s.pages),
            str(s.body_words),
            share(s.body_analysed, s.body_words),
            share(s.order_matched, s.order_runs),
            share(sum(s.body_excluded.values()), s.body_words),
            share(s.body_heading, s.body_words),
            share(s.body_missing, s.body_words),
        ]
        lines.append(_row(label, cells))

    lines += ["", "Where the analysed words came from (share of the analysed words)"]
    lines.append(_row("", ["words", *(name[:8] for name in ORIGINS), OTHER]))
    for label, s in rows:
        cells = [str(s.analysed_words)]
        cells += [share(s.origin[name], s.analysed_words) for name in (*ORIGINS, OTHER)]
        lines.append(_row(label, cells))

    lines += ["", "Section titles and paragraphs"]
    lines.append(
        _row(
            "",
            ["titles", "found", "headings", "false", "starts", "found", "paras", "right", "mixed"],
        )
    )
    for label, s in rows:
        cells = [
            str(s.titles),
            share(s.titles_found, s.titles),
            str(s.headings),
            str(s.headings_false),
            str(s.starts),
            share(s.starts_found, s.starts),
            str(s.paragraphs),
            share(s.paragraphs_right, s.paragraphs),
            share(s.paragraphs_mixed, s.paragraphs),
        ]
        lines.append(_row(label, cells))
    return lines


def labeller(args: argparse.Namespace) -> Labeller | None:
    """The model named on the command line to help read the PDFs."""
    if not args.reader:
        return None
    provider, _, name = args.reader.partition(":")
    if provider == "ollama" and name:
        return OllamaLabeller(name, args.model_url)
    if provider == "claude" and name:
        return ClaudeLabeller(name)
    raise SystemExit(f"error: --reader expects ollama:NAME or claude:NAME, got {args.reader!r}")


def measure(args: argparse.Namespace) -> int:
    source = folder(args.staging)
    helper = labeller(args)
    helped: Counter[str] = Counter()
    wanted = set(development_ids(args.manifest))
    rows: list[tuple[str, Scores]] = []
    total = Scores()
    unread: Counter[str] = Counter()
    for path in sorted(source.glob("PMC*.pdf")) if source.is_dir() else []:
        pmcid = path.stem
        key = answer_key(args.staging, pmcid)
        if pmcid not in wanted or not key.is_file():
            continue
        try:
            truth = read_truth(key.read_bytes())
            paper = load_paper(path, reader=helper, reader_cache=args.reader_cache)
        except (PaperError, ET.ParseError) as error:
            unread[str(error).replace(path.name, "the file")] += 1
            continue
        scores = compare(paper, truth)
        if paper.reader:
            helped.update({k: v for k, v in paper.reader.to_dict().items() if isinstance(v, int)})
        rows.append((pmcid, scores))
        total.add(scores)
    if not rows:
        print(f"error: no development PDFs with an answer key in {source}", file=sys.stderr)
        return 2
    shown = [*rows, ("all", total)] if args.each else [("all", total)]
    print(f"{total.articles} articles, {total.pages} pages")
    if helper:
        print(
            f"reader {helper.name}: its labels changed {helped['changed']} of {helped['blocks']} "
            f"blocks; no usable answer for {helped['unanswered']} of {helped['batches']} batches"
        )
    print("\n".join(tables(shown)))
    for reason, count in sorted(unread.items()):
        print(f"not read, {reason}: {count}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, helps in (("fetch", "download the PDFs"), ("measure", "print the comparison")):
        command = commands.add_parser(name, help=helps)
        command.add_argument("--staging", type=Path, required=True, help="working folder")
        command.add_argument(
            "--manifest",
            type=Path,
            default=Path("eval/dev/manifest.jsonl"),
            help="the development manifest (default: eval/dev/manifest.jsonl)",
        )
        if name == "fetch":
            command.add_argument(
                "--count", type=int, default=DEFAULT_COUNT, help="how many PDFs to have"
            )
            command.add_argument(
                "--max-bytes", type=int, default=DEFAULT_BUDGET, help="stop downloading after this"
            )
            command.add_argument(
                "--pause", type=float, default=0.5, help="seconds between requests"
            )
        else:
            command.add_argument(
                "--each", action="store_true", help="one line per article as well as the total"
            )
            command.add_argument(
                "--reader",
                metavar="ollama:NAME|claude:NAME",
                help="a model that says what each block of a PDF is",
            )
            command.add_argument(
                "--reader-cache", type=Path, help="folder for the reader's answers"
            )
            command.add_argument("--model-url", default=DEFAULT_URL, help="where Ollama listens")
    args = parser.parse_args(argv)
    return fetch(args) if args.command == "fetch" else measure(args)


if __name__ == "__main__":
    sys.exit(main())
