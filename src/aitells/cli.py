"""Command-line interface (SPEC section 6)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from aitells import docsgen, evaluate
from aitells.claude_cli import ClaudeJudge, ClaudeLabeller
from aitells.languages import LANGUAGES
from aitells.ollama import DEFAULT_URL, OllamaLabeller, OllamaPredictor
from aitells.paper import analyze_paper, load_paper, render_html
from aitells.paper.labels import Labeller
from aitells.paper.report import render_text as render_paper_text
from aitells.registry import all_signals
from aitells.report import analyze, render_json, render_text

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_USAGE = 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except _UsageError as error:
        print(f"aitells: {error}", file=sys.stderr)
        return EXIT_USAGE


class _UsageError(Exception):
    pass


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aitells",
        description="Expose the features of a text that AI-writing detectors key on.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    analyze_cmd = commands.add_parser("analyze", help="report the findings in a text")
    analyze_cmd.add_argument("path", help="UTF-8 text file, or - for standard input")
    analyze_cmd.add_argument("--format", choices=("text", "json"), default="text")
    analyze_cmd.add_argument("--only", type=_id_list, help="comma-separated signal IDs to run")
    analyze_cmd.add_argument(
        "--disable", type=_id_list, default=[], help="comma-separated signal IDs to skip"
    )
    _add_model_options(analyze_cmd)
    analyze_cmd.set_defaults(handler=_cmd_analyze)

    signals_cmd = commands.add_parser("signals", help="list the implemented signals")
    signals_cmd.set_defaults(handler=_cmd_signals)

    docs_cmd = commands.add_parser("docs", help="write or check the signal reference")
    mode = docs_cmd.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    docs_cmd.add_argument("--path", default=docsgen.DEFAULT_PATH)
    docs_cmd.set_defaults(handler=_cmd_docs)

    eval_cmd = commands.add_parser("eval", help="evaluate the signals on a labelled corpus")
    eval_cmd.add_argument("manifest")
    eval_cmd.add_argument("--thresholds")
    eval_cmd.add_argument("--format", choices=("text", "json"), default="text")
    _add_model_options(eval_cmd)
    eval_cmd.set_defaults(handler=_cmd_eval)

    paper_cmd = commands.add_parser("paper", help="report on a paper: text, Markdown, Word or PDF")
    paper_cmd.add_argument("path", help=".txt, .md, .docx or .pdf file")
    paper_cmd.add_argument("--format", choices=("text", "json", "html"), default="text")
    paper_cmd.add_argument("--output", help="write the report here instead of standard output")
    paper_cmd.add_argument("--only", type=_id_list, help="comma-separated signal IDs to run")
    paper_cmd.add_argument(
        "--disable", type=_id_list, default=[], help="comma-separated signal IDs to skip"
    )
    _add_model_options(paper_cmd)
    paper_cmd.add_argument(
        "--reader",
        metavar="ollama:NAME|claude:NAME",
        help="for a PDF: ask this model what each block is. An Ollama model is asked on "
        "this computer; a Claude model is sent the first and last words of every block",
    )
    paper_cmd.add_argument(
        "--reader-cache", metavar="DIR", help="keep the reader's answers in this folder"
    )
    paper_cmd.set_defaults(handler=_cmd_paper)

    return parser


def _add_model_options(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--language",
        choices=("auto", *LANGUAGES),
        default="auto",
        help="the language the text is read in (default: auto, which detects it)",
    )
    command.add_argument(
        "--model",
        metavar="ollama:NAME",
        help="score every word with this language model, served by Ollama on this computer",
    )
    command.add_argument(
        "--model-url",
        default=DEFAULT_URL,
        metavar="URL",
        help=f"where Ollama listens; it must be on this computer (default: {DEFAULT_URL})",
    )
    command.add_argument(
        "--model-cache", metavar="DIR", help="keep the model's answers in this folder"
    )
    command.add_argument(
        "--judge",
        metavar="claude:NAME",
        help="send the text to this Claude model, through the `claude` program, and "
        "report the passages it points out",
    )
    command.add_argument(
        "--judge-cache", metavar="DIR", help="keep the judge's answers in this folder"
    )


def _judge(args: argparse.Namespace) -> tuple[ClaudeJudge | None, Path | None]:
    """The judge asked for on the command line, and its cache folder."""
    if not args.judge:
        if args.judge_cache:
            raise _UsageError("--judge-cache needs --judge")
        return None, None
    provider, _, name = args.judge.partition(":")
    if provider != "claude" or not name:
        raise _UsageError(f"--judge expects claude:NAME, got {args.judge!r}")
    return ClaudeJudge(name), Path(args.judge_cache) if args.judge_cache else None


def _reader(args: argparse.Namespace) -> tuple[Labeller | None, Path | None]:
    """The model asked for on the command line to help read a PDF, and its cache folder."""
    if not args.reader:
        if args.reader_cache:
            raise _UsageError("--reader-cache needs --reader")
        return None, None
    if not args.path.lower().endswith(".pdf"):
        raise _UsageError("--reader is for PDF files")
    provider, _, name = args.reader.partition(":")
    reader: Labeller
    try:
        if provider == "ollama" and name:
            reader = OllamaLabeller(name, args.model_url)
        elif provider == "claude" and name:
            reader = ClaudeLabeller(name)
        else:
            raise _UsageError(f"--reader expects ollama:NAME or claude:NAME, got {args.reader!r}")
    except ValueError as error:
        raise _UsageError(str(error)) from error
    return reader, Path(args.reader_cache) if args.reader_cache else None


def _predictor(args: argparse.Namespace) -> tuple[OllamaPredictor | None, Path | None]:
    """The language model asked for on the command line, and its cache folder."""
    if not args.model:
        if args.model_cache:
            raise _UsageError("--model-cache needs --model")
        return None, None
    provider, _, name = args.model.partition(":")
    if provider != "ollama" or not name:
        raise _UsageError(f"--model expects ollama:NAME, got {args.model!r}")
    try:
        predictor = OllamaPredictor(name, args.model_url)
    except ValueError as error:
        raise _UsageError(str(error)) from error
    return predictor, Path(args.model_cache) if args.model_cache else None


def _language(args: argparse.Namespace) -> str | None:
    """The language asked for on the command line; None to detect it."""
    return None if args.language == "auto" else str(args.language)


def _id_list(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _cmd_analyze(args: argparse.Namespace) -> int:
    if args.path == "-":
        text, source = sys.stdin.read(), "<stdin>"
    else:
        try:
            text, source = Path(args.path).read_text(encoding="utf-8"), args.path
        except (OSError, UnicodeDecodeError) as error:
            raise _UsageError(f"cannot read {args.path}: {error}") from error
    predictor, cache = _predictor(args)
    judge, judge_cache = _judge(args)
    try:
        report = analyze(
            text,
            only=args.only,
            disable=args.disable,
            predictor=predictor,
            cache=cache,
            judge=judge,
            judge_cache=judge_cache,
            language=_language(args),
        )
    except ValueError as error:
        raise _UsageError(str(error)) from error
    sys.stdout.write(render_json(report) if args.format == "json" else render_text(report, source))
    return EXIT_OK


def _cmd_signals(args: argparse.Namespace) -> int:
    for signal in all_signals():
        print(
            f"{signal.id}  {signal.name:<26} {signal.group.value:<11} "
            f"{signal.scope.value:<9} {signal.strength.value}"
        )
    return EXIT_OK


def _cmd_docs(args: argparse.Namespace) -> int:
    path = Path(args.path)
    expected = docsgen.render_reference()
    if args.write:
        path.write_text(expected, encoding="utf-8")
        print(f"wrote {path}")
        return EXIT_OK
    try:
        current = path.read_text(encoding="utf-8")
    except OSError:
        current = None
    if current != expected:
        print(f"{path} is out of date; run: aitells docs --write", file=sys.stderr)
        return EXIT_CHECK_FAILED
    print(f"{path} is up to date")
    return EXIT_OK


def _cmd_eval(args: argparse.Namespace) -> int:
    try:
        entries = evaluate.load_manifest(Path(args.manifest))
        thresholds = evaluate.load_thresholds(Path(args.thresholds)) if args.thresholds else {}
        predictor, cache = _predictor(args)
        judge, judge_cache = _judge(args)
        result = evaluate.evaluate(
            entries, predictor, cache, judge, judge_cache, language=_language(args)
        )
    except (OSError, ValueError) as error:  # ManifestError, or a model that cannot be asked
        raise _UsageError(str(error)) from error
    if args.format == "json":
        print(json.dumps(result.to_dict(), indent=2))
    else:
        sys.stdout.write(evaluate.render_text(result))
    violations = evaluate.check_thresholds(result, thresholds)
    for violation in violations:
        print(f"threshold violated: {violation}", file=sys.stderr)
    return EXIT_CHECK_FAILED if violations else EXIT_OK


def _cmd_paper(args: argparse.Namespace) -> int:
    predictor, cache = _predictor(args)
    judge, judge_cache = _judge(args)
    reader, reader_cache = _reader(args)
    try:
        report = analyze_paper(
            load_paper(args.path, reader=reader, reader_cache=reader_cache),
            only=args.only,
            disable=args.disable,
            predictor=predictor,
            cache=cache,
            judge=judge,
            judge_cache=judge_cache,
            language=_language(args),
        )
    except OSError as error:
        raise _UsageError(f"cannot read {args.path}: {error}") from error
    except ValueError as error:  # PaperError, or an unknown signal ID
        raise _UsageError(str(error)) from error
    if args.format == "json":
        rendered = json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"
    elif args.format == "html":
        rendered = render_html(report)
    else:
        rendered = render_paper_text(report)
    if not args.output:
        sys.stdout.write(rendered)
        return EXIT_OK
    try:
        Path(args.output).write_text(rendered, encoding="utf-8")
    except OSError as error:
        raise _UsageError(f"cannot write {args.output}: {error}") from error
    print(f"wrote {args.output}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
