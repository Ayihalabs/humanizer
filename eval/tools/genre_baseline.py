#!/usr/bin/env python3
"""Measure human-written text of other genres. Results are in eval/README.md.

The evaluation corpus is one genre: Introductions of research articles. Before
a measurement gets a threshold from it, this script shows what the same
measurement is in other human writing. Two commands:

    fetch     download two archives of human-written English into the working
              folder
    measure   print, for each genre, where the measurements lie; with
              --manifest, the texts of a corpus manifest are measured the same
              way and shown by label; with --model, a language model on this
              computer scores a few texts of each written genre as well;
              with --signal, a signal's findings are counted too

The archives stay in the working folder, which is not in git. Their members
are read in memory and never extracted, and only numbers are printed: for a
manifest, one line per label.

Needs the aitells package for the measurements. Only `fetch` uses the network;
`--model` asks a model server on this computer (SPEC section 13).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
import tarfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from aitells.measures import expected_word_share, hedges_per_1000_words, lexical_variety
from aitells.model import Signal
from aitells.ollama import DEFAULT_URL, OllamaPredictor
from aitells.predict import Predictor, PredictorError, score
from aitells.registry import get_signal
from aitells.text import Document

USER_AGENT = "corpus-builder/0.1"
MAX_ARCHIVE_BYTES = 16 * 1024 * 1024
MAX_MEMBER_BYTES = 4 * 1024 * 1024
# About the length of a text in the evaluation corpus, so that rates per 1000
# words vary as much here as they do there.
EXCERPT_WORDS = 700
# A genre is named by a folder or a line of an archive, and is printed, so a
# name of any other shape is not taken.
GENRE_RE = re.compile(r"[\w&:\- ]{1,40}")


@dataclass(frozen=True, slots=True)
class Source:
    name: str
    file: str
    url: str
    about: str


SOURCES = (
    Source(
        "masc",
        "masc_500k_texts.tgz",
        "https://anc.org/MASC/download/masc_500k_texts.tgz",
        "Manually Annotated Sub-Corpus of the American National Corpus: American "
        "English from about 1990 to 2010. No licence restrictions.",
    ),
    Source(
        "brown",
        "brown.zip",
        "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/brown.zip",
        "Brown Corpus, as distributed with NLTK: published American English of "
        "1961. Non-commercial use.",
    ),
)


def folder(staging: Path) -> Path:
    return staging / "genres"


# --- fetch --------------------------------------------------------------------


def fetch(args: argparse.Namespace) -> int:
    urls = {source.name: source.url for source in SOURCES}
    for value in args.source:
        name, separator, url = value.partition("=")
        if not separator or name not in urls or not url:
            print(f"error: --source expects NAME=URL with a known name, got {value!r}")
            return 2
        urls[name] = url
    target = folder(args.staging)
    target.mkdir(parents=True, exist_ok=True)
    for source in SOURCES:
        path = target / source.file
        if path.exists():
            data = path.read_bytes()
            state = "already there"
        else:
            request = urllib.request.Request(urls[source.name], headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    data = response.read(MAX_ARCHIVE_BYTES + 1)
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                print(f"error: {source.file} could not be fetched: {type(error).__name__}")
                return 1
            if len(data) > MAX_ARCHIVE_BYTES:
                print(f"error: {source.file} is larger than {MAX_ARCHIVE_BYTES} bytes")
                return 1
            path.write_bytes(data)
            state = "downloaded"
        digest = hashlib.sha256(data).hexdigest()
        print(f"{source.file}: {state}, {len(data)} bytes, sha256 {digest}")
    return 0


# --- reading the archives -----------------------------------------------------


def masc_texts(archive: Path) -> Iterator[tuple[str, str]]:
    """Genre and text of every MASC document. Speech is marked as such."""
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            parts = PurePosixPath(member.name).parts
            if (
                not member.isreg()
                or member.size > MAX_MEMBER_BYTES
                or not member.name.endswith(".txt")
                or len(parts) < 3
                or parts[-3] not in ("written", "spoken")
                or not GENRE_RE.fullmatch(parts[-2])
            ):
                continue
            handle = tar.extractfile(member)
            if handle is None:
                continue
            genre = parts[-2] + (SPOKEN if parts[-3] == "spoken" else "")
            yield genre, handle.read().decode("utf-8", errors="replace")


def brown_texts(archive: Path) -> Iterator[tuple[str, str]]:
    """Genre and text of every Brown sample, with the word tags removed."""
    with zipfile.ZipFile(archive) as bundle:
        members = {PurePosixPath(info.filename).name: info for info in bundle.infolist()}
        if "cats.txt" not in members:
            return
        for line in bundle.read(members["cats.txt"]).decode("utf-8", "replace").splitlines():
            sample, _, genre = line.strip().partition(" ")
            info = members.get(sample)
            genre = genre.strip()
            if (
                not GENRE_RE.fullmatch(genre)
                or info is None
                or info.is_dir()
                or info.file_size > MAX_MEMBER_BYTES
            ):
                continue
            yield genre, detokenize(bundle.read(info).decode("utf-8", "replace"))


def detokenize(tagged: str) -> str:
    """Brown's `word/tag` tokens as running text, one paragraph per block."""
    paragraphs = []
    for block in re.split(r"\n[ \t]*\n", tagged):
        words = [token.rsplit("/", 1)[0] for token in block.split()]
        if not words:
            continue
        text = " ".join(words)
        text = text.replace("`` ", '"').replace(" ''", '"')
        text = re.sub(r" ([,.;:?!)])", r"\1", text).replace("( ", "(")
        paragraphs.append(text)
    return "\n\n".join(paragraphs)


READERS = {"masc": masc_texts, "brown": brown_texts}
SPOKEN = " (spoken)"


def manifest_texts(manifest: Path) -> Iterator[tuple[str, str]]:
    """Label and text of every document a corpus manifest lists."""
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            text = (manifest.parent / str(row["path"])).read_text(encoding="utf-8")
            yield str(row["label"]), text


# --- measure ------------------------------------------------------------------


def excerpt(text: str, words: int = EXCERPT_WORDS) -> str:
    """The text up to the end of its first `words` words."""
    end = 0
    for count, match in enumerate(re.finditer(r"\S+", text), start=1):
        end = match.end()
        if count == words:
            break
    return text[:end]


@dataclass(slots=True)
class Row:
    documents: int = 0  # read
    variety: list[float] | None = None
    hedges: list[float] | None = None
    expected: list[float] | None = None  # of the texts the language model scored
    words: int = 0
    found: dict[str, list[int]] = field(default_factory=dict)  # findings per text, by signal

    def add(self, document: Document, signals: Sequence[Signal] = ()) -> None:
        self.documents += 1
        self.words += len(document.words)
        for signal in signals:
            self.found.setdefault(signal.id, []).append(len(signal.detect(document)))
        variety, hedges = lexical_variety(document), hedges_per_1000_words(document)
        if variety is not None and hedges is not None:
            self.variety = [*(self.variety or []), variety]
            self.hedges = [*(self.hedges or []), hedges]
        expected = expected_word_share(document)
        if expected is not None:
            self.expected = [*(self.expected or []), expected]


def _cells(values: list[float], thresholds: Sequence[float], digits: int) -> list[str]:
    cells = [f"{statistics.median(values):.{digits}f}"]
    cells += [f"{sum(value >= threshold for value in values)}" for threshold in thresholds]
    return cells


def _model(args: argparse.Namespace) -> Predictor | None:
    if not args.model:
        return None
    provider, _, name = args.model.partition(":")
    if provider != "ollama" or not name:
        raise PredictorError(f"--model expects ollama:NAME, got {args.model!r}")
    return OllamaPredictor(name, args.model_url)


def measure(args: argparse.Namespace) -> int:
    try:
        predictor = _model(args)
    except PredictorError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    more: dict[str, int] = {}
    for value in args.model_more:
        genre, separator, count = value.partition("=")
        if not separator or not genre or not count.isdigit():
            print(f"error: --model-more expects GENRE=N, got {value!r}", file=sys.stderr)
            return 2
        more[genre] = int(count)
    signals: list[Signal] = []
    for signal_id in args.signal:
        try:
            signal = get_signal(signal_id)
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        if signal.models or signal.judges:
            print(f"error: {signal_id} needs a language model or a judge", file=sys.stderr)
            return 2
        signals.append(signal)
    rows: dict[tuple[str, str], Row] = {}
    scored: dict[tuple[str, str], int] = {}
    for source in SOURCES:
        archive = folder(args.staging) / source.file
        if not archive.exists():
            print(f"error: {archive} not found; run fetch first", file=sys.stderr)
            return 2
        try:
            texts = list(READERS[source.name](archive))
        except (tarfile.TarError, zipfile.BadZipFile, OSError) as error:
            print(f"error: {archive} could not be read: {type(error).__name__}", file=sys.stderr)
            return 1
        speech = any(genre.endswith(SPOKEN) for genre, _ in texts)
        for genre, text in texts:
            written = not genre.endswith(SPOKEN)
            document = Document(excerpt(text))
            # The model takes about a minute a text, so it scores the first few
            # texts of each written genre that are long enough to measure.
            place = (source.name, genre)
            if (
                predictor is not None
                and written
                and scored.get(place, 0) < more.get(genre, args.model_texts)
                and lexical_variety(document) is not None
            ):
                document.word_scores = score(document, predictor, args.model_cache)
                scored[place] = scored.get(place, 0) + 1
            keys = [genre, "all genres"]
            if speech and written:
                keys.append("all written genres")
            for key in keys:
                rows.setdefault((source.name, key), Row()).add(document, signals)
    for manifest in args.manifest:
        try:
            for label, text in manifest_texts(manifest):
                document = Document(excerpt(text))
                if predictor is not None:
                    document.word_scores = score(document, predictor, args.model_cache)
                row = rows.setdefault((manifest.parent.name, f"label {label}"), Row())
                row.add(document, signals)
        except (OSError, ValueError, KeyError) as error:
            print(f"error: {manifest} could not be read: {type(error).__name__}", file=sys.stderr)
            return 1

    header = ["source", "genre", "texts", "measured", "variety"]
    header += [f">={threshold:g}" for threshold in args.variety]
    header += ["hedges"] + [f">={threshold:g}" for threshold in args.hedges]
    if predictor is not None:
        header += ["scored", "expected"] + [f">={threshold:g}" for threshold in args.expected]
    for signal in signals:
        header += [f"{signal.id}/1000w", "1+", "3+"]
    table = [header]
    for (name, genre), row in sorted(rows.items(), key=lambda item: (item[0][0], item[0][1])):
        measured = len(row.variety or [])
        cells = [name, genre, str(row.documents), str(measured)]
        if row.variety and row.hedges:
            cells += _cells(row.variety, args.variety, 2) + _cells(row.hedges, args.hedges, 1)
        else:
            cells += ["-"] * (2 + len(args.variety) + len(args.hedges))
        if predictor is not None:
            cells.append(str(len(row.expected or [])))
            cells += (
                _cells(row.expected, args.expected, 2)
                if row.expected
                else ["-"] * (1 + len(args.expected))
            )
        for signal in signals:
            found = row.found.get(signal.id, [])
            cells.append(f"{1000 * sum(found) / row.words:.2f}" if row.words else "-")
            cells += [str(sum(n >= 1 for n in found)), str(sum(n >= 3 for n in found))]
        table.append(cells)
    widths = [max(len(line[column]) for line in table) for column in range(len(header))]
    print(
        f"First {EXCERPT_WORDS} words of each text. 'measured' texts have the 200 words "
        "the measurements need.\nvariety and hedges are medians; the columns after "
        "each count the measured texts at or above that value."
    )
    if predictor is not None:
        print(
            f"'scored' texts were also scored by {predictor.name}; expected is the median "
            "share of their words\namong its five best guesses, then the scored texts at "
            "or above each value."
        )
    if signals:
        print(
            "For a signal: its findings per 1000 words over all the texts of the row, then "
            "the texts\nwith at least one finding and with at least three."
        )
    for line in table:
        print(
            "  ".join(cell.ljust(width) for cell, width in zip(line, widths, strict=True)).rstrip()
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    fetching = commands.add_parser("fetch", help="download the archives")
    fetching.add_argument("--staging", type=Path, required=True, help="working folder")
    fetching.add_argument(
        "--source",
        action="append",
        default=[],
        metavar="NAME=URL",
        help="another address for an archive",
    )
    fetching.set_defaults(run=fetch)
    measuring = commands.add_parser("measure", help="print the measurements by genre")
    measuring.add_argument("--staging", type=Path, required=True, help="working folder")
    measuring.add_argument(
        "--variety",
        type=float,
        nargs="*",
        default=[0.76, 0.78, 0.80],
        help="lexical variety values to count texts at or above",
    )
    measuring.add_argument(
        "--hedges",
        type=float,
        nargs="*",
        default=[10.0, 14.0],
        help="hedging rates to count texts at or above",
    )
    measuring.add_argument(
        "--manifest",
        type=Path,
        action="append",
        default=[],
        help="a corpus manifest whose texts are measured too, by label",
    )
    measuring.add_argument("--model", metavar="ollama:NAME", help="a language model to ask")
    measuring.add_argument("--model-url", default=DEFAULT_URL, help="where Ollama listens")
    measuring.add_argument("--model-cache", type=Path, help="folder for the model's answers")
    measuring.add_argument(
        "--model-texts",
        type=int,
        default=2,
        help="texts of each written genre that the model scores (default: 2)",
    )
    measuring.add_argument(
        "--signal",
        action="append",
        default=[],
        metavar="ID",
        help="count the findings of this signal too; repeat per signal",
    )
    measuring.add_argument(
        "--model-more",
        action="append",
        default=[],
        metavar="GENRE=N",
        help="another number of texts for one genre; repeat per genre",
    )
    measuring.add_argument(
        "--expected",
        type=float,
        nargs="*",
        default=[0.67],
        help="shares of expected words to count scored texts at or above",
    )
    measuring.set_defaults(run=measure)
    args = parser.parse_args(argv)
    code: int = args.run(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
