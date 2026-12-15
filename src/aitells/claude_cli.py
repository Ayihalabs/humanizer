"""A judge that is a Claude model, asked through the `claude` command-line program
(SPEC section 14).

This sends the text to Anthropic, under the account the program is signed in
to. It is used only when a caller names a judge. Each question goes out on its
own, from a new empty folder, with a one-line system prompt and no tools, so
the model is given the question and nothing of the caller's files.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from collections.abc import Sequence
from typing import Any

from aitells.judge import SYSTEM, JudgeDeclined, JudgeError
from aitells.paper.labels import LabellerDeclined, LabellerError

DEFAULT_COMMAND = "claude"


class ClaudeJudge:
    def __init__(self, model: str, command: str = DEFAULT_COMMAND, timeout: float = 900.0) -> None:
        self.model = model
        self._command = command
        self._timeout = timeout

    @property
    def name(self) -> str:
        return f"claude:{self.model}"

    @property
    def identity(self) -> str:
        return f"{self.name}#{hashlib.sha256(SYSTEM.encode('utf-8')).hexdigest()[:12]}"

    def command_line(self) -> list[str]:
        return [
            self._command,
            "--print",
            "--model",
            self.model,
            "--system-prompt",
            SYSTEM,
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

    def ask(self, question: str) -> str:
        with tempfile.TemporaryDirectory(prefix="aitells-judge-") as folder:
            try:
                run = subprocess.run(
                    self.command_line(),
                    input=question,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    cwd=folder,
                    timeout=self._timeout,
                    check=False,
                )
            except FileNotFoundError as error:
                raise JudgeError(
                    f"the program `{self._command}` was not found; this needs Claude Code"
                ) from error
            except (OSError, subprocess.TimeoutExpired) as error:
                raise JudgeError(
                    f"`{self._command}` could not be run: {type(error).__name__}"
                ) from error
        events = _events(run.stdout)
        result = next((event for event in reversed(events) if event.get("type") == "result"), None)
        text = result.get("result") if result else None
        if result is None or result.get("is_error") or not isinstance(text, str) or not text:
            said = " ".join(text.split())[:160] if isinstance(text, str) and text.strip() else ""
            raise JudgeError(f"{self.name} gave no answer" + (f": {said}" if said else ""))
        writers = {model for model, said in _messages(events) if said and said in text}
        if writers != {self.model}:
            # The model was stopped and the program handed the question to another
            # one. That answer is not this judge's, so it is not used.
            others = ", ".join(sorted(writers - {self.model})) or "no one model"
            raise JudgeDeclined(f"{self.name} did not answer itself: the answer is by {others}")
        return text


class ClaudeLabeller:
    """Says what each block of a PDF is (SPEC section 9.11), asked as the judge is."""

    remote = True

    def __init__(self, model: str, command: str = DEFAULT_COMMAND, timeout: float = 900.0) -> None:
        self._judge = ClaudeJudge(model, command, timeout)

    @property
    def name(self) -> str:
        return self._judge.name

    @property
    def identity(self) -> str:
        return self._judge.identity

    def label(self, question: str, numbers: Sequence[int]) -> str:
        try:
            return self._judge.ask(question)
        except JudgeDeclined as error:
            raise LabellerDeclined(str(error)) from error
        except JudgeError as error:
            raise LabellerError(str(error)) from error


def _events(output: str) -> list[dict[str, Any]]:
    events = []
    for line in output.splitlines():
        if line.strip():
            try:
                event = json.loads(line)
            except ValueError as error:
                raise JudgeError("the program's output is not JSON") from error
            if isinstance(event, dict):
                events.append(event)
    return events


def _messages(events: list[dict[str, Any]]) -> list[tuple[str, str]]:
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
        if isinstance(message.get("model"), str):
            messages.append((message["model"], said))
    return messages
