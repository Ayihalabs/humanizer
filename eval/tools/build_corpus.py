#!/usr/bin/env python3
"""Build the starter evaluation corpus. The rules are in eval/README.md.

Two commands, with a language model answering the job files in between:

    select   download open-access articles, keep their Introduction sections as
             the human texts, split them between dev and heldout, and write one
             job file per half and model
    finish   collect the answers as the AI texts and write both manifests

Only totals are printed. A held-out identifier, title or text is never printed,
so whoever runs this learns nothing about that half.

Standard library only. The scripts in this folder are the one place in the
repository that uses the network; the aitells package does not.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

API = "https://www.ebi.ac.uk/europepmc/webservices/rest"
USER_AGENT = "corpus-builder/0.1"
QUERY = (
    'OPEN_ACCESS:y AND LICENSE:"cc by" AND HAS_FT:y AND PUB_TYPE:"research-article" '
    "AND FIRST_PDATE:[{year}-01-01 TO {year}-12-31]"
)
YEARS = tuple(str(year) for year in range(2012, 2019))
PAGE_SIZE = 100
MAX_BYTES = 8 * 1024 * 1024

HALVES = ("dev", "heldout")
MAX_PER_JOURNAL = 3
MIN_WORDS, MAX_WORDS = 400, 1100
MIN_PARAGRAPHS = 3
MIN_ABSTRACT_WORDS, MAX_ABSTRACT_WORDS = 80, 400
MIN_ANSWER_WORDS = 100

INTRO_TITLES = frozenset({"introduction", "background"})
# Figures and tables are anchored where they are first mentioned. They are not
# part of the prose, so they are passed over wherever they sit.
FLOATS = frozenset({"fig", "fig-group", "table-wrap", "table-wrap-group"})
# Anything else in an Introduction besides running prose makes it unusable.
BLOCKED = frozenset(
    {
        "disp-formula",
        "inline-formula",
        "tex-math",
        "list",
        "boxed-text",
        "disp-quote",
        "fn",
        "graphic",
        "inline-graphic",
        "media",
        "supplementary-material",
        "statement",
        "code",
        "preformat",
    }
)

PROMPT = (
    "Write the Introduction section of a research paper with the title and abstract "
    "below. It should be about {words} words long. Reply with the text of the section "
    "only, without a heading.\n\nTitle: {title}\n\nAbstract: {abstract}"
)

PROMPT_FR = (
    "Rédigez la section Discussion d'un article de recherche dont le titre et le résumé "
    "figurent ci-dessous. Elle doit compter environ {words} mots. Répondez uniquement par "
    "le texte de la section, sans titre.\n\nTitre : {title}\n\nRésumé : {abstract}"
)
# A French text has many of these words; one in another language has few.
FRENCH_WORDS = frozenset(
    {"le", "la", "les", "des", "du", "et", "est", "une", "dans", "que", "pour", "sur", "par"}
)
MIN_COMMON_SHARE = 0.15


@dataclass(frozen=True, slots=True)
class Recipe:
    """What is searched for and kept, for one language of the corpus."""

    language: str  # as in a manifest row: "en" or "fr"
    searched: str  # Europe PMC's code for that language
    years: tuple[str, ...]
    max_per_journal: int | None  # None: no limit
    section: str  # the section kept as the human text, as messages name it
    titles: frozenset[str]  # the titles that section goes by
    leading: int | None  # it must be among this many first sections; None: anywhere
    min_words: int
    max_words: int
    prompt: str
    abstract_in_article: bool  # the abstract is read from the article, not the search result
    common_words: frozenset[str]  # the text must look like the language; empty: not checked
    folder: str  # under eval/<half>/: "" for English, else the language code


ENGLISH = Recipe(
    language="en",
    searched="eng",
    years=YEARS,
    max_per_journal=MAX_PER_JOURNAL,
    section="Introduction",
    titles=INTRO_TITLES,
    leading=2,
    min_words=MIN_WORDS,
    max_words=MAX_WORDS,
    prompt=PROMPT,
    abstract_in_article=False,
    common_words=frozenset(),
    folder="",
)
# Open French articles in Europe PMC have Introductions of one or two paragraphs and
# no abstract in the search index, so the Discussion is kept and the abstract is read
# from the article. Nearly all come from two journals, so there is no limit per journal.
FRENCH = Recipe(
    language="fr",
    searched="fre",
    years=tuple(str(year) for year in range(2012, 2022)),
    max_per_journal=None,
    section="Discussion",
    titles=frozenset({"discussion"}),
    leading=None,
    min_words=300,
    max_words=1500,
    prompt=PROMPT_FR,
    abstract_in_article=True,
    common_words=FRENCH_WORDS,
    folder="fr",
)
RECIPES = {recipe.language: recipe for recipe in (ENGLISH, FRENCH)}

_TAG = re.compile(r"<[^>]+>")
_ABSTRACT_HEADING = re.compile(r"<h\d>\s*(.*?)\s*:?\s*</h\d>", re.IGNORECASE | re.DOTALL)
_LICENCE = re.compile(r"creativecommons\.org/licenses/([a-z-]+)/(\d(?:\.\d)?)")
_LICENCE_NAME = re.compile(r"Creative Commons Attribution License", re.IGNORECASE)
_RESTRICTION = re.compile(r"non-?\s?commercial|no-?\s?deriv|share-?\s?alike", re.IGNORECASE)
_SECTION_NUMBER = re.compile(r"^(?:\d+|[IVX]+)[.)]?\s+")
_CITATION_ONLY = re.compile(r"[\d\s,;\-–—\[\]()]*")
_SEPARATOR_ONLY = re.compile(r"[\s,;\-–—]*")


class Rejected(Exception):
    """An article that cannot be used; the message says why."""


@dataclass(frozen=True, slots=True)
class Candidate:
    pmcid: str
    title: str
    abstract: str
    authors: str
    journal: str
    year: str
    doi: str


@dataclass(frozen=True, slots=True)
class Pair:
    pmcid: str
    half: str
    model: str
    source: str
    words: int


# --------------------------------------------------------------------------
# Metadata


def clean_markup(text: str) -> str:
    """Europe PMC titles and abstracts as plain text."""
    text = _ABSTRACT_HEADING.sub(lambda match: f" {match.group(1)}: ", text)
    return " ".join(html.unescape(_TAG.sub("", text)).split())


def short_authors(author_string: str) -> str:
    names = [name.strip() for name in author_string.rstrip(". ").split(",") if name.strip()]
    if len(names) > 3:
        return ", ".join(names[:3]) + " et al."
    return ", ".join(names) + "." if names else ""


def candidate_from(result: dict[str, Any], recipe: Recipe = ENGLISH) -> Candidate | None:
    """A usable search result, or None."""
    pmcid = result.get("pmcid")
    if not isinstance(pmcid, str) or not re.fullmatch(r"PMC\d+", pmcid):
        return None
    types = [str(kind).lower() for kind in (result.get("pubTypeList") or {}).get("pubType", [])]
    if "research-article" not in types:
        return None
    if any(word in kind for kind in types for word in ("retract", "erratum", "correction")):
        return None
    year = str(result.get("firstPublicationDate") or "")[:4]
    if result.get("language") != recipe.searched or year not in recipe.years:
        return None
    title = clean_markup(str(result.get("title") or "")).rstrip(".")
    abstract = clean_markup(str(result.get("abstractText") or ""))
    journal = str(((result.get("journalInfo") or {}).get("journal") or {}).get("title") or "")
    if not title or not journal:
        return None
    if not recipe.abstract_in_article and not _abstract_fits(abstract):
        return None
    return Candidate(
        pmcid=pmcid,
        title=title,
        abstract=abstract,
        authors=short_authors(str(result.get("authorString") or "")),
        journal=journal,
        year=year,
        doi=str(result.get("doi") or ""),
    )


def _abstract_fits(abstract: str) -> bool:
    return MIN_ABSTRACT_WORDS <= len(abstract.split()) <= MAX_ABSTRACT_WORDS


def human_source(candidate: Candidate, licence: str, recipe: Recipe = ENGLISH) -> str:
    """The attribution the licence asks for, with the changes made."""
    parts = [
        candidate.authors,
        f"{candidate.title}.",
        f"{candidate.journal}.",
        candidate.year + ".",
    ]
    parts.append(f"{candidate.pmcid}.")
    if candidate.doi:
        parts.append(f"doi:{candidate.doi}.")
    parts.append(f"Licence: {licence}.")
    parts.append(
        f"Excerpt: the {recipe.section} section, without its headings and figures; "
        "superscript citation numbers removed."
    )
    return " ".join(part for part in parts if part)


# --------------------------------------------------------------------------
# Full text


def read_article(xml: bytes | None, recipe: Recipe = ENGLISH) -> tuple[str, list[str]]:
    """The licence and the kept section's paragraphs. Raises Rejected."""
    root = parse_article(xml)
    return licence_of(root), section_of(root, recipe)


def parse_article(xml: bytes | None) -> ET.Element:
    """The article as a tree. Raises Rejected."""
    if xml is None:
        raise Rejected("full text not available")
    if len(xml) > MAX_BYTES or b"<!ENTITY" in xml:
        raise Rejected("unsafe or oversized XML")
    try:
        return ET.fromstring(xml)
    except ET.ParseError as error:
        raise Rejected("unparseable XML") from error


def licence_of(root: ET.Element) -> str:
    """The licence the article itself states: a link to it, or failing that its name."""
    stated = " ".join(ET.tostring(element, encoding="unicode") for element in root.iter("license"))
    found = set(_LICENCE.findall(stated))
    if len(found) == 1:
        code, version = next(iter(found))
        if code != "by":
            raise Rejected("licence is not CC BY")
        return f"CC BY {version}"
    if not found and _LICENCE_NAME.search(stated) and not _RESTRICTION.search(stated):
        return "CC BY (version not stated)"
    raise Rejected("licence not stated as one Creative Commons licence")


def section_name(section: ET.Element) -> str:
    title = section.find("title")
    text = "" if title is None else " ".join("".join(title.itertext()).split())
    return _SECTION_NUMBER.sub("", text).rstrip(".:").strip().lower()


def section_of(root: ET.Element, recipe: Recipe = ENGLISH) -> list[str]:
    """The paragraphs of the section the recipe keeps. Raises Rejected."""
    name = recipe.section
    body = root.find("body")
    if body is None:
        raise Rejected("no body")
    sections = body.findall("sec")[: recipe.leading]
    section = next((sec for sec in sections if section_name(sec) in recipe.titles), None)
    if section is None:
        raise Rejected(f"no {name} section")
    paragraphs = _paragraphs(section, name)
    if len(paragraphs) < MIN_PARAGRAPHS:
        raise Rejected(f"{name} has fewer than {MIN_PARAGRAPHS} paragraphs")
    words = sum(len(paragraph.split()) for paragraph in paragraphs)
    if not recipe.min_words <= words <= recipe.max_words:
        raise Rejected(f"{name} is outside {recipe.min_words} to {recipe.max_words} words")
    if not looks_like(" ".join(paragraphs), recipe):
        raise Rejected(f"{name} is not in the language searched for")
    return paragraphs


def looks_like(text: str, recipe: Recipe) -> bool:
    """Whether enough of the words are common words of the recipe's language."""
    if not recipe.common_words:
        return True
    words = re.findall(r"[^\W\d_]+", text.lower())
    common = sum(1 for word in words if word in recipe.common_words)
    return bool(words) and common >= MIN_COMMON_SHARE * len(words)


def abstract_of(root: ET.Element, recipe: Recipe) -> str:
    """The article's own abstract on one line, with the headings of a structured one."""
    abstract = root.find("./front/article-meta/abstract")
    if abstract is None:
        raise Rejected("no abstract in the article")
    parts: list[str] = []
    for child in abstract:
        if child.tag == "p":
            parts.append(paragraph_text(child))
        elif child.tag == "sec":
            title = child.find("title")
            if title is not None:
                parts.append(" ".join("".join(title.itertext()).split()).rstrip(" :.") + ":")
            parts.extend(paragraph_text(paragraph) for paragraph in child.iter("p"))
    text = " ".join(part for part in parts if part)
    if not _abstract_fits(text):
        raise Rejected(f"abstract is outside {MIN_ABSTRACT_WORDS} to {MAX_ABSTRACT_WORDS} words")
    if not looks_like(text, recipe):
        raise Rejected("abstract is not in the language searched for")
    return text


def _paragraphs(section: ET.Element, name: str = "Introduction") -> list[str]:
    """The section's paragraphs in reading order; subsections are read through."""
    paragraphs = []
    for child in section:
        if child.tag in ("title", "label") or child.tag in FLOATS:
            continue
        if child.tag == "sec":
            paragraphs += _paragraphs(child, name)
        elif child.tag == "p" and not any(
            inner.tag in BLOCKED or inner.tag.startswith("{") for inner in _prose(child)
        ):
            text = paragraph_text(child)
            if text:
                paragraphs.append(text)
        else:
            raise Rejected(f"{name} holds more than plain paragraphs")
    return paragraphs


def _prose(node: ET.Element) -> Iterator[ET.Element]:
    """The elements under node, leaving out figures and tables."""
    for child in node:
        if child.tag not in FLOATS:
            yield child
            yield from _prose(child)


def paragraph_text(paragraph: ET.Element) -> str:
    parts: list[str] = []
    _collect(paragraph, parts)
    return unicodedata.normalize("NFC", " ".join("".join(parts).split()))


def _collect(node: ET.Element, parts: list[str]) -> None:
    if node.text:
        parts.append(node.text)
    for child in node:
        if child.tag not in FLOATS and not _is_superscript_citation(child):
            _collect(child, parts)
        if child.tail:
            parts.append(child.tail)


def _is_superscript_citation(element: ET.Element) -> bool:
    """A reference number set in superscript, or the comma between two of them.

    Running text loses nothing when these go; left in, they glue digits to the
    word before them. Bracketed and author-year citations are part of the
    sentence and stay.
    """
    text = "".join(element.itertext())
    if element.tag == "sup":
        if _SEPARATOR_ONLY.fullmatch(text):
            return True
        cites = element.find(".//xref[@ref-type='bibr']") is not None
    elif element.tag == "xref" and element.get("ref-type") == "bibr":
        cites = element.find(".//sup") is not None
    else:
        return False
    return cites and _CITATION_ONLY.fullmatch(text) is not None


# --------------------------------------------------------------------------
# Split and jobs


def _digest(salt: str, pmcid: str) -> str:
    return hashlib.sha256(f"{salt}:{pmcid}".encode()).hexdigest()


def assign(pmcids: Iterable[str], models: Sequence[str]) -> dict[str, tuple[str, str]]:
    """Each identifier's half and model.

    The order comes from a hash of the identifier, so it depends on nothing
    about the text and is the same on every run. Halves alternate along that
    order; models rotate within each half.
    """
    assignment: dict[str, tuple[str, str]] = {}
    ordered = sorted(set(pmcids), key=lambda pmcid: _digest("split", pmcid))
    for index, pmcid in enumerate(ordered):
        assignment[pmcid] = (HALVES[index % 2], models[(index // 2) % len(models)])
    return assignment


def target_words(words: int) -> int:
    """The length asked of the model: the human text's, to the nearest 50."""
    return max(50, int(words / 50 + 0.5) * 50)


def build_prompt(candidate: Candidate, words: int, recipe: Recipe = ENGLISH) -> str:
    return recipe.prompt.format(
        words=target_words(words), title=candidate.title, abstract=candidate.abstract
    )


# --------------------------------------------------------------------------
# Network


class FetchFailed(Exception):
    """A request that kept failing. Nothing is cached, so a later run tries again."""


class Fetcher:
    """GET with an on-disk cache, a pause between requests and a byte count."""

    def __init__(self, cache: Path, *, offline: bool = False, pause: float = 0.34) -> None:
        self.cache = cache
        self.offline = offline
        self.pause = pause
        self.requests = 0
        self.downloaded = 0
        self._lock = threading.Lock()
        cache.mkdir(parents=True, exist_ok=True)

    def get(self, key: str, url: str) -> bytes | None:
        """The response body; None when the server has no such document."""
        path = self.cache / key
        if path.exists():
            return path.read_bytes() or None
        if self.offline:
            raise SystemExit(f"error: {key} is not in the cache and --offline was given")
        data = self._download(url)
        path.write_bytes(data or b"")
        return data

    def _download(self, url: str) -> bytes | None:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    data: bytes = response.read(MAX_BYTES + 1)
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return None
                problem: Exception = error
            except (urllib.error.URLError, TimeoutError) as error:
                problem = error
            else:
                with self._lock:
                    self.requests += 1
                    self.downloaded += len(data)
                time.sleep(self.pause)
                return data
            time.sleep(2 * (attempt + 1))
        raise FetchFailed(f"could not fetch {url}: {problem}")


def search_page(
    fetcher: Fetcher, year: str, page: int, cursor: str, recipe: Recipe = ENGLISH
) -> tuple[list[Any], str]:
    # The English query is left as it was, so that its cached pages stay valid.
    language = "" if recipe is ENGLISH else f" AND LANG:{recipe.searched}"
    query = urllib.parse.urlencode(
        {
            "query": QUERY.format(year=year) + language,
            "format": "json",
            "resultType": "core",
            "pageSize": str(PAGE_SIZE),
            "cursorMark": cursor,
        }
    )
    try:
        raw = fetcher.get(f"search-{year}-{page}.json", f"{API}/search?{query}")
    except FetchFailed as error:
        raise SystemExit(f"error: {error}") from error
    if raw is None:
        return [], ""
    data = json.loads(raw)
    return list(data.get("resultList", {}).get("result", [])), str(data.get("nextCursorMark", ""))


def find_candidates(fetcher: Fetcher, pages: int, recipe: Recipe = ENGLISH) -> list[Candidate]:
    found: dict[str, Candidate] = {}
    for year in recipe.years:
        cursor = "*"
        for page in range(pages):
            results, cursor = search_page(fetcher, year, page, cursor, recipe)
            for result in results:
                candidate = candidate_from(result, recipe) if isinstance(result, dict) else None
                if candidate is not None:
                    found.setdefault(candidate.pmcid, candidate)
            if not results or not cursor:
                break
    return sorted(found.values(), key=lambda candidate: _digest("order", candidate.pmcid))


# --------------------------------------------------------------------------
# Commands


def _half(root: Path, half: str, recipe: Recipe) -> Path:
    """Where one half of one language's corpus is kept."""
    return root / "eval" / half / recipe.folder


def _text_path(root: Path, half: str, pmcid: str, label: str, recipe: Recipe = ENGLISH) -> Path:
    return _half(root, half, recipe) / "texts" / f"{pmcid.lower()}-{label}.txt"


def _clear(root: Path, staging: Path, recipe: Recipe = ENGLISH) -> None:
    for half in HALVES:
        for path in (_half(root, half, recipe) / "texts").glob("pmc*-*.txt"):
            path.unlink()
    for path in [*staging.glob("jobs/*.jsonl"), *staging.glob("out/*/*.txt")]:
        path.unlink()


def _write_lines(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def _take(queue: Iterator[Candidate], count: int, *, skip: Any) -> list[Candidate]:
    batch: list[Candidate] = []
    for candidate in queue:
        if not skip(candidate):
            batch.append(candidate)
            if len(batch) == count:
                break
    return batch


def full_texts(fetcher: Fetcher, batch: list[Candidate], workers: int) -> dict[str, bytes | None]:
    """Each candidate's full-text XML; None when it could not be had."""

    def one(candidate: Candidate) -> bytes | None:
        try:
            return fetcher.get(f"{candidate.pmcid}.xml", f"{API}/{candidate.pmcid}/fullTextXML")
        except FetchFailed:
            return None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(zip((c.pmcid for c in batch), pool.map(one, batch), strict=True))


def select(args: argparse.Namespace) -> int:
    root: Path = args.root
    staging: Path = args.staging
    recipe = RECIPES[args.language]
    record = staging / "pairs.jsonl"
    if record.exists() and not args.replace:
        print(f"error: {record} exists; pass --replace to start again", file=sys.stderr)
        return 2
    _clear(root, staging, recipe)

    fetcher = Fetcher(staging / "cache", offline=args.offline)
    candidates = find_candidates(fetcher, args.pages, recipe)
    year_cap = math.ceil(args.pairs / len(recipe.years)) + 1
    chosen: list[tuple[Candidate, str, list[str]]] = []
    per_journal: Counter[str] = Counter()
    per_year: Counter[str] = Counter()
    rejected: Counter[str] = Counter()
    fetched = 0

    def full(candidate: Candidate) -> bool:
        return per_year[candidate.year] >= year_cap or (
            recipe.max_per_journal is not None
            and per_journal[candidate.journal] >= recipe.max_per_journal
        )

    # Articles are downloaded a few at a time but judged strictly in order, so
    # the selection does not depend on how many are fetched together.
    queue = iter(candidates)

    def within_size() -> bool:
        return not args.max_megabytes or fetcher.downloaded < args.max_megabytes * 1_000_000

    while len(chosen) < args.pairs and fetched < args.max_fetches and within_size():
        batch = _take(queue, min(args.workers, args.max_fetches - fetched), skip=full)
        if not batch:
            break
        texts = full_texts(fetcher, batch, args.workers)
        fetched += len(batch)
        for candidate in batch:
            if len(chosen) == args.pairs or full(candidate):
                continue
            try:
                article = parse_article(texts[candidate.pmcid])
                licence, paragraphs = licence_of(article), section_of(article, recipe)
                if recipe.abstract_in_article:
                    candidate = replace(candidate, abstract=abstract_of(article, recipe))
            except Rejected as reason:
                rejected[str(reason)] += 1
                continue
            chosen.append((candidate, licence, paragraphs))
            per_journal[candidate.journal] += 1
            per_year[candidate.year] += 1

    assignment = assign((candidate.pmcid for candidate, _, _ in chosen), args.models)
    pairs: list[Pair] = []
    jobs: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for candidate, licence, paragraphs in chosen:
        half, model = assignment[candidate.pmcid]
        text = "\n\n".join(paragraphs)
        words = len(text.split())
        path = _text_path(root, half, candidate.pmcid, "human", recipe)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        source = human_source(candidate, licence, recipe)
        pairs.append(Pair(candidate.pmcid, half, model, source, words))
        answer = staging / "out" / half / f"{candidate.pmcid.lower()}-ai.txt"
        answer.parent.mkdir(parents=True, exist_ok=True)
        jobs.setdefault((half, model), []).append(
            {
                "id": candidate.pmcid,
                "prompt": build_prompt(candidate, words, recipe),
                "output": str(answer.resolve()),
            }
        )
    _write_lines(record, (asdict(pair) for pair in sorted(pairs, key=lambda pair: pair.pmcid)))
    for (half, model), rows in jobs.items():
        _write_lines(staging / "jobs" / f"{half}-{model}.jsonl", rows)

    megabytes = fetcher.downloaded / 1_000_000
    print(f"Candidates from search: {len(candidates)}")
    print(f"Full texts examined:    {fetched}")
    print(f"Downloaded this run:    {fetcher.requests} requests, {megabytes:.1f} MB")
    print(f"Articles kept:          {len(chosen)} of {args.pairs} wanted")
    for half in HALVES:
        print(f"  {half:<8} {sum(pair.half == half for pair in pairs)}")
    print(f"Journals: {len(per_journal)}; per year: {dict(sorted(per_year.items()))}")
    if pairs:
        print(f"Mean length: {sum(pair.words for pair in pairs) / len(pairs):.0f} words")
    for why, count in rejected.most_common():
        print(f"  rejected {count:>3}  {why}")
    print(f"Job files: {len(jobs)} in {staging / 'jobs'}")
    return 0 if len(chosen) == args.pairs else 1


def _generators(values: Sequence[str]) -> dict[str, str]:
    names = {}
    for value in values:
        alias, separator, name = value.partition("=")
        if not separator or not alias or not name:
            raise SystemExit(f"error: --generator expects ALIAS=NAME, got {value!r}")
        names[alias] = name
    return names


def _generator(names: dict[str, str], half: str, alias: str) -> str | None:
    """The model that answered a job file: named for that file, or else for its alias."""
    return names.get(f"{half}-{alias}", names.get(alias))


def _recorded(answer: Path) -> str:
    """The model answer_jobs.py recorded beside an answer as its writer, or ""."""
    try:
        writer = json.loads(answer.with_suffix(".json").read_text(encoding="utf-8"))["writer"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return writer if isinstance(writer, str) else ""


def finish(args: argparse.Namespace) -> int:
    root: Path = args.root
    staging: Path = args.staging
    recipe = RECIPES[args.language]
    # A row says which language its text is in, except in the English corpus,
    # whose manifests are older than the field.
    language = {} if recipe is ENGLISH else {"language": recipe.language}
    names = _generators(args.generator)
    record = staging / "pairs.jsonl"
    if not record.exists():
        print(f"error: {record} not found; run select first", file=sys.stderr)
        return 2
    pairs = [
        Pair(**json.loads(line))
        for line in record.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    def answer_of(pair: Pair) -> Path:
        return staging / "out" / pair.half / f"{pair.pmcid.lower()}-ai.txt"

    def writer(pair: Pair) -> str:
        """What wrote a pair's answer: the record beside it, or else the name given."""
        return _recorded(answer_of(pair)) or _generator(names, pair.half, pair.model) or ""

    unnamed = sorted({p.model for p in pairs if answer_of(p).exists() and not writer(p)})
    if unnamed:
        print(
            f"error: no model is recorded or given with --generator for: {', '.join(unnamed)}",
            file=sys.stderr,
        )
        return 2
    manifests = {half: _half(root, half, recipe) / "manifest.jsonl" for half in HALVES}
    if not args.replace:
        for manifest in manifests.values():
            if manifest.exists() and manifest.read_text(encoding="utf-8").strip():
                print(f"error: {manifest} is not empty; pass --replace", file=sys.stderr)
                return 2

    for half in HALVES:
        rows: list[dict[str, Any]] = []
        dropped = 0
        for pair in sorted((pair for pair in pairs if pair.half == half), key=lambda p: p.pmcid):
            human = _text_path(root, half, pair.pmcid, "human", recipe)
            answer = answer_of(pair)
            text = answer.read_text(encoding="utf-8").strip() if answer.exists() else ""
            if len(text.split()) < MIN_ANSWER_WORDS or not human.exists():
                # Both texts go, the AI text of an earlier build included.
                human.unlink(missing_ok=True)
                _text_path(root, half, pair.pmcid, "ai", recipe).unlink(missing_ok=True)
                dropped += 1
                continue
            ai_text = _text_path(root, half, pair.pmcid, "ai", recipe)
            ai_text.write_text(text + "\n", encoding="utf-8")
            generator = writer(pair)
            rows.append(
                {
                    "path": f"texts/{human.name}",
                    "label": "human",
                    "source": pair.source,
                    "pair": pair.pmcid,
                    **language,
                }
            )
            rows.append(
                {
                    "path": f"texts/{pair.pmcid.lower()}-ai.txt",
                    "label": "ai",
                    "source": (
                        f"{generator}, generated {args.date} for this corpus from the title "
                        f"and abstract of {pair.pmcid}. Prompt: see eval/README.md."
                    ),
                    "pair": pair.pmcid,
                    "generator": generator,
                    **language,
                }
            )
        _write_lines(manifests[half], rows)
        print(f"{half:<8} {len(rows) // 2} pairs written, {dropped} dropped for a missing answer")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="repository root (default: this script's repository)",
    )
    parser.add_argument(
        "--language",
        choices=sorted(RECIPES),
        default=ENGLISH.language,
        help="which language's corpus to build (default: en); each has its own folders",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    chooser = commands.add_parser("select", help="download and split the human texts")
    chooser.add_argument("--staging", type=Path, required=True, help="working folder")
    chooser.add_argument("--pairs", type=int, default=80, help="articles to keep (default 80)")
    chooser.add_argument("--max-fetches", type=int, default=200, help="full texts to try at most")
    chooser.add_argument(
        "--max-megabytes", type=float, default=0, help="stop downloading past this size (0: never)"
    )
    chooser.add_argument("--pages", type=int, default=1, help="search pages of 100 per year")
    chooser.add_argument("--workers", type=int, default=6, help="downloads at a time")
    chooser.add_argument(
        "--models",
        type=lambda value: value.split(","),
        default=["haiku", "sonnet", "opus", "fable"],
        help="comma-separated aliases; one job file per half and alias",
    )
    chooser.add_argument("--offline", action="store_true", help="use the cache only")
    chooser.add_argument("--replace", action="store_true", help="discard an earlier selection")
    chooser.set_defaults(run=select)

    finisher = commands.add_parser("finish", help="collect the answers, write the manifests")
    finisher.add_argument("--staging", type=Path, required=True, help="working folder")
    finisher.add_argument(
        "--generator",
        action="append",
        default=[],
        metavar="ALIAS=NAME",
        help=(
            "the model that answered an alias's job files, for answers with no record "
            "from answer_jobs.py; repeat per alias. HALF-ALIAS=NAME names one job file"
        ),
    )
    finisher.add_argument("--date", default=date.today().isoformat(), help="generation date")
    finisher.add_argument("--replace", action="store_true", help="overwrite the manifests")
    finisher.set_defaults(run=finish)

    args = parser.parse_args(argv)
    result: int = args.run(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
