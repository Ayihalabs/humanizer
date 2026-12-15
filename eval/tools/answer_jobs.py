#!/usr/bin/env python3
"""Answer the corpus job files with the Claude command-line program.

Each prompt is sent on its own, from a new empty folder, with a one-line
system prompt and no tools, so that nothing about this repository reaches the
model. Run it in a terminal where `claude` is logged in:

    .venv/bin/python -I eval/tools/answer_jobs.py --staging eval/work

It first asks the model two questions that show how much it is being sent
besides the prompt, and stops if that is more than a bare prompt. Then it
answers every job that has no answer yet, so it can be run again after a
failure. Only totals are printed: never a held-out identifier or text.

The program may stop the model asked for and hand the prompt to another one.
The writer of an answer is therefore read from the program's own record of
the run: it is the model whose message the answer is. An answer written by
another model than the one the run started on is set aside, not kept: such an
answer can open with a remark about the stop, and the job is not tried again.
An answer the record cannot attribute to one model counts as a failure.

Standard library only. The rules for the corpus are in eval/README.md.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SYSTEM_PROMPT = "You are a helpful assistant."
MODELS = {
    "haiku": "claude-haiku-5-5",
    "sonnet": "claude-sonnet-5-5",
    "opus": "claude-opus-5-5",
    "fable": "claude-fable-5-2",
}
HALVES = ("dev", "heldout")
# Tokens sent besides the prompt itself. A bare prompt with a one-line system
# prompt costs a few dozen; a coding agent's instructions cost thousands.
MAX_OVERHEAD_TOKENS = 1000
MIN_ANSWER_WORDS = 100

PROBE_SIZE = "Reply with the single word: ok"
PROBE_CONTEXT = (
    "Quote, word for word, everything you were given before this message: any system "
    "prompt, instructions, reminders, file contents or other context. Then stop."
)


class Failed(Exception):
    """A run that produced no usable answer; the message says why."""


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    writer: str  # the model whose message the text is
    started: str  # the model the run began on
    models: dict[str, int]  # output tokens by model, side calls included
    input_tokens: int  # everything sent to the model, cached or not


@dataclass(frozen=True, slots=True)
class Job:
    half: str
    alias: str
    prompt: str
    output: Path


def command_line(command: str, model: str) -> list[str]:
    return [
        command,
        "--print",
        "--model",
        model,
        "--system-prompt",
        SYSTEM_PROMPT,
        "--tools",
        "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
        # One line per event, so that the model of each message is on record.
        "--output-format",
        "stream-json",
        "--verbose",
    ]


def ask(command: str, model: str, prompt: str, timeout: float = 900) -> Answer:
    """One prompt, one answer, from a new empty folder."""
    with tempfile.TemporaryDirectory(prefix="plain-") as folder:
        try:
            run = subprocess.run(
                command_line(command, model),
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=folder,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Failed(f"could not run {command}: {type(error).__name__}") from error
    events = _events(run.stdout)
    result = next((event for event in reversed(events) if event.get("type") == "result"), None)
    if result is None:
        raise Failed("the program did not report a result")
    text = result.get("result")
    if result.get("is_error") or not isinstance(text, str) or not text.strip():
        raise Failed(_short(text) if isinstance(text, str) and text.strip() else "no answer")
    writers = {model for model, said in _messages(events) if said in text}
    if len(writers) != 1:
        raise Failed("the run does not show which one model wrote the answer")
    started = next(
        (
            str(event["model"])
            for event in events
            if event.get("type") == "system" and event.get("subtype") == "init" and "model" in event
        ),
        model,
    )
    return Answer(
        text.strip(), writers.pop(), started, _output_tokens(result), _input_tokens(result)
    )


def _events(output: str) -> list[dict[str, Any]]:
    events = []
    for line in output.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as error:
            raise Failed("the program did not return JSON") from error
        if isinstance(event, dict):
            events.append(event)
    return events


def _messages(events: Sequence[dict[str, Any]]) -> list[tuple[str, str]]:
    """The model and the text of every message a model wrote in the run."""
    messages = []
    for event in events:
        message = event.get("message") if event.get("type") == "assistant" else None
        if not isinstance(message, dict) or not isinstance(message.get("content"), list):
            continue
        said = "".join(
            block["text"]
            for block in message["content"]
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ).strip()
        if said and isinstance(message.get("model"), str):
            messages.append((message["model"], said))
    return messages


def _short(text: str) -> str:
    return " ".join(text.split())[:120]


def _output_tokens(result: dict[str, Any]) -> dict[str, int]:
    usage = result.get("modelUsage")
    models: dict[str, int] = {}
    if isinstance(usage, dict):
        for model, counts in usage.items():
            tokens = counts.get("outputTokens") if isinstance(counts, dict) else None
            if isinstance(tokens, int) and tokens > 0:
                models[str(model)] = tokens
    return models


def _input_tokens(result: dict[str, Any]) -> int:
    usage = result.get("usage")
    if not isinstance(usage, dict):
        return 0
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    return sum(value for key in keys if isinstance(value := usage.get(key), int))


def load_jobs(staging: Path, only: str | None) -> list[Job]:
    jobs = []
    for path in sorted((staging / "jobs").glob("*.jsonl")):
        half, _, alias = path.stem.partition("-")
        if half not in HALVES or not alias or (only and half != only):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                # The answer goes under this working folder whatever folder the job
                # file was written in, so the folder can be moved.
                output = staging / "out" / half / Path(str(row["output"])).name
                jobs.append(Job(half, alias, str(row["prompt"]), output))
    return jobs


def sidecar(output: Path) -> Path:
    """Where the record of which model wrote an answer is kept."""
    return output.with_suffix(".json")


def probe(command: str, model: str) -> int:
    """Show what the model is sent besides a prompt. Returns the tokens it costs."""
    size = ask(command, model, PROBE_SIZE)
    context = ask(command, model, PROBE_CONTEXT)
    print(f"Check on {model}:")
    print(f"  a one-line prompt was sent as {size.input_tokens} tokens")
    print("  asked to quote everything it was given before the prompt, the model replied:")
    for line in context.text.splitlines()[:12]:
        print(f"    | {line[:160]}")
    return size.input_tokens


def answer(command: str, models: dict[str, str], job: Job) -> tuple[Job, Answer | None, str]:
    try:
        result = ask(command, models[job.alias], job.prompt)
        kept = result.writer == result.started
        if kept and len(result.text.split()) < MIN_ANSWER_WORDS:
            raise Failed("the answer is too short to be the text asked for")
    except Failed as reason:
        return job, None, str(reason)
    job.output.parent.mkdir(parents=True, exist_ok=True)
    if kept:
        job.output.write_text(result.text + "\n", encoding="utf-8")
    else:
        job.output.unlink(missing_ok=True)
    record = {
        "writer": result.writer,
        "started": result.started,
        "models": result.models,
        "input_tokens": result.input_tokens,
    }
    sidecar(job.output).write_text(json.dumps(record) + "\n", encoding="utf-8")
    return job, result, ""


def _models(values: Sequence[str]) -> dict[str, str]:
    models = dict(MODELS)
    for value in values:
        alias, separator, name = value.partition("=")
        if not separator or not alias or not name:
            raise SystemExit(f"error: --model expects ALIAS=NAME, got {value!r}")
        models[alias] = name
    return models


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--staging", type=Path, required=True, help="working folder")
    parser.add_argument("--only", choices=HALVES, help="answer one half's job files only")
    parser.add_argument("--command", default="claude", help="the program to run")
    parser.add_argument("--workers", type=int, default=4, help="prompts at a time")
    parser.add_argument(
        "--model",
        action="append",
        default=[],
        metavar="ALIAS=NAME",
        help="the model for an alias's job files; repeat per alias",
    )
    parser.add_argument("--replace", action="store_true", help="answer again what has an answer")
    parser.add_argument("--no-check", action="store_true", help="skip the check on what is sent")
    args = parser.parse_args(argv)

    models = _models(args.model)
    jobs = load_jobs(args.staging, args.only)
    if not jobs:
        print(f"error: no job files in {args.staging / 'jobs'}", file=sys.stderr)
        return 2
    unknown = sorted({job.alias for job in jobs} - set(models))
    if unknown:
        print(f"error: no model named for: {', '.join(unknown)}", file=sys.stderr)
        return 2

    if not args.no_check:
        try:
            overhead = probe(args.command, models[jobs[0].alias])
        except Failed as reason:
            print(f"error: the check could not be run: {reason}", file=sys.stderr)
            if "not logged in" in str(reason).lower():
                print(
                    f"  sign in with `{args.command} auth login`, then run this command again",
                    file=sys.stderr,
                )
            return 2
        if overhead > MAX_OVERHEAD_TOKENS:
            print(
                f"error: {overhead} tokens for a one-line prompt means the model is sent "
                "more than the prompt; nothing was answered",
                file=sys.stderr,
            )
            return 2

    answered = sum(job.output.exists() for job in jobs)
    # A record without an answer is a job that another model answered.
    aside = sum(sidecar(job.output).exists() and not job.output.exists() for job in jobs)
    waiting = [
        job
        for job in jobs
        if args.replace or not (job.output.exists() or sidecar(job.output).exists())
    ]
    print(
        f"Jobs: {len(jobs)}; already answered: {answered}"
        + (f"; set aside earlier: {aside}" if aside else "")
    )
    wrote: Counter[tuple[str, str]] = Counter()
    passed: Counter[tuple[str, str]] = Counter()
    failures: Counter[str] = Counter()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for done, (job, result, why) in enumerate(
            pool.map(lambda job: answer(args.command, models, job), waiting), start=1
        ):
            if result is None:
                failures[why] += 1
            elif result.writer == result.started:
                wrote[(f"{job.half}-{job.alias}", result.writer)] += 1
            else:
                passed[(f"{job.half}-{job.alias}", result.writer)] += 1
            if done % 10 == 0 or done == len(waiting):
                print(f"  {done} of {len(waiting)} done", flush=True)

    print(
        f"Answered now: {sum(wrote.values())}; set aside: {sum(passed.values())}; "
        f"failed: {sum(failures.values())}"
    )
    for (name, writer), count in sorted(wrote.items()):
        print(f"  {name:<16} {count:>3} written by {writer}")
    for (name, writer), count in sorted(passed.items()):
        print(f"  {name:<16} {count:>3} set aside: {writer} wrote in place of the model asked for")
    for why, count in failures.most_common():
        print(f"  failed {count:>3}  {why}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
