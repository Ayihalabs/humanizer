"""The judge that asks a Claude model through the `claude` program (SPEC section 14),
with a stand-in for that program.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from aitells.claude_cli import ClaudeJudge, ClaudeLabeller
from aitells.cli import main
from aitells.judge import SYSTEM, JudgeError
from aitells.paper.labels import LabellerDeclined, LabellerError

# Stands in for `claude`: reports a run as one JSON event per line, as that
# program does with --output-format stream-json. What it does is set by the
# first word of the question.
FAKE = """#!{python}
import json, os, sys

question = sys.stdin.read()
args = sys.argv[1:]
model = args[args.index("--model") + 1]
assert os.listdir(".") == [], "the working folder must be empty"
assert args[0] == "--print"
assert args[args.index("--tools") + 1] == ""
assert args[args.index("--system-prompt") + 1] == {system!r}
assert args[args.index("--output-format") + 1] == "stream-json" and "--verbose" in args
assert "--no-session-persistence" in args and "--strict-mcp-config" in args


def say(writer, text):
    content = [{{"type": "thinking", "thinking": "Not part of the answer."}}]
    content.append({{"type": "text", "text": text}})
    print(json.dumps({{"type": "assistant", "message": {{"model": writer, "content": content}}}}))


print(json.dumps({{"type": "system", "subtype": "init", "model": model}}))
answer = "You asked: " + question
if question.startswith("refuse"):
    print(json.dumps({{"type": "result", "is_error": True, "result": "Not logged in"}}))
    sys.exit(1)
if question.startswith("garbage"):
    print("this is not json")
    sys.exit(0)
if question.startswith("silent"):
    sys.exit(0)
if question.startswith("switch"):
    say(model, "A draft that was stopped.")
    say("claude-other", answer)
else:
    say(model, answer)
print(json.dumps({{"type": "result", "is_error": False, "result": answer}}))
"""


@pytest.fixture
def program(tmp_path: Path) -> str:
    path = tmp_path / "fake-claude"
    path.write_text(FAKE.format(python=sys.executable, system=SYSTEM), encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_it_asks_the_named_model_and_returns_its_answer(program: str) -> None:
    judge = ClaudeJudge("claude-opus-5-5", program)
    assert judge.name == "claude:claude-opus-5-5"
    assert judge.identity.startswith("claude:claude-opus-5-5#")
    assert judge.ask("What is in the text?") == "You asked: What is in the text?"
    line = judge.command_line()
    assert line[:4] == [program, "--print", "--model", "claude-opus-5-5"]
    assert line[line.index("--tools") + 1] == ""


def test_another_model_has_another_identity(program: str) -> None:
    assert ClaudeJudge("claude-haiku-5-5", program).identity != (
        ClaudeJudge("claude-opus-5-5", program).identity
    )


@pytest.mark.parametrize(
    ("first_word", "message"),
    [
        ("refuse", "claude:claude-opus-5-5 gave no answer: Not logged in"),
        ("silent", "claude:claude-opus-5-5 gave no answer"),
        ("garbage", "the program's output is not JSON"),
        ("switch", "did not answer itself: the answer is by claude-other"),
    ],
)
def test_a_run_without_the_models_own_answer_is_an_error(
    first_word: str, message: str, program: str
) -> None:
    with pytest.raises(JudgeError, match=message):
        ClaudeJudge("claude-opus-5-5", program).ask(f"{first_word} this")


def test_a_missing_program_is_named(tmp_path: Path) -> None:
    with pytest.raises(JudgeError, match="was not found; this needs Claude Code"):
        ClaudeJudge("claude-opus-5-5", str(tmp_path / "no-such-program")).ask("Anything")


# --- as the reader of a PDF (SPEC section 9.11) -------------------------------------


def test_the_reader_is_asked_as_the_judge_is(program: str) -> None:
    reader = ClaudeLabeller("claude-opus-5-5", program)
    assert (reader.name, reader.remote) == ("claude:claude-opus-5-5", True)
    assert reader.identity == ClaudeJudge("claude-opus-5-5", program).identity
    assert reader.label("What are these?", [1, 2]) == "You asked: What are these?"


def test_an_answer_by_another_model_is_declined(program: str) -> None:
    with pytest.raises(LabellerDeclined, match="the answer is by claude-other"):
        ClaudeLabeller("claude-opus-5-5", program).label("switch this", [1])


def test_a_reader_that_cannot_be_asked_is_an_error(program: str, tmp_path: Path) -> None:
    with pytest.raises(LabellerError, match="gave no answer: Not logged in") as caught:
        ClaudeLabeller("claude-opus-5-5", program).label("refuse this", [1])
    assert not isinstance(caught.value, LabellerDeclined)
    with pytest.raises(LabellerError, match="was not found"):
        ClaudeLabeller("claude-opus-5-5", str(tmp_path / "no-such-program")).label("Anything", [1])


# --- from the command line ---------------------------------------------------------

# A `claude` that judges: it points out the first sentence of the text it is sent
# as an unsupported claim, and notes each call in a file beside itself.
JUDGING = """#!{python}
import json, pathlib, re, sys

question = sys.stdin.read()
model = sys.argv[sys.argv.index("--model") + 1]
log = pathlib.Path(__file__).with_name("calls.txt")
log.write_text(log.read_text() + "x" if log.exists() else "x")
tag = re.search(r"^=== TEXT [0-9a-f]+ ===$", question, re.MULTILINE).group(0)
text = question.split(tag + "\\n")[1]
passage = {{"quote": text.split(". ")[0] + ".", "category": "unsupported", "why": "No source."}}
answer = json.dumps({{"passages": [passage]}})
message = {{"model": model, "content": [{{"type": "text", "text": answer}}]}}
print(json.dumps({{"type": "assistant", "message": message}}))
print(json.dumps({{"type": "result", "is_error": False, "result": answer}}))
"""


@pytest.fixture
def judging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Puts a judging `claude` first on the path; returns the folder it is in."""
    folder = tmp_path / "bin"
    folder.mkdir()
    program = folder / "claude"
    program.write_text(JUDGING.format(python=sys.executable), encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))
    return folder


@pytest.fixture
def claims(tmp_path: Path) -> Path:
    path = tmp_path / "claims.txt"
    path.write_text("Cancer is common. " + "It kills many people. " * 80, encoding="utf-8")
    return path


def test_analyze_with_a_judge_and_a_cache(
    judging: Path, claims: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "cache"
    judge = ["--judge", "claude:claude-opus-5-5", "--judge-cache", str(cache)]
    assert main(["analyze", str(claims), *judge]) == 0
    out = capsys.readouterr().out
    assert "CNT003 unsupported-claim [weak]" in out and '"Cancer is common."' in out
    assert "A claim with no evidence beside it. The judge's reason: No source." in out
    assert "  Judge: claude:claude-opus-5-5. The text was sent to this model." in out
    assert (judging / "calls.txt").read_text() == "xx"  # one call for each of the two questions
    # The second run reads the cache: the text is not sent again.
    assert main(["analyze", str(claims), "--format", "json", *judge]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["judge"] == {"name": "claude:claude-opus-5-5", "blocks": 1, "not_read": 0}
    assert (judging / "calls.txt").read_text() == "xx"


def test_without_the_option_the_program_is_not_run(
    judging: Path, claims: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(claims), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["judge"] is None
    assert not (judging / "calls.txt").exists()


def test_paper_and_eval_take_the_judge_too(
    judging: Path, claims: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    judge = ["--judge", "claude:claude-opus-5-5"]
    assert main(["paper", str(claims), "--format", "json", *judge]) == 0
    assert json.loads(capsys.readouterr().out)["judge"]["name"] == "claude:claude-opus-5-5"
    manifest = tmp_path / "manifest.jsonl"
    lines = [
        {"path": "claims.txt", "label": label, "source": "Made here."} for label in ("ai", "human")
    ]
    manifest.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    assert main(["eval", str(manifest), "--format", "json", *judge]) == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["judge"], data["judge_unread"]) == ("claude:claude-opus-5-5", 0)
    assert data["signals"]["CNT003"]["ai"]["hit_rate"] == 1.0
    assert main(["eval", str(manifest), *judge]) == 0
    assert "Judge: claude:claude-opus-5-5. The texts were sent to this model." in (
        capsys.readouterr().out
    )
    # Without a judge its signals are left out.
    assert main(["eval", str(manifest), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["judge"] is None and "CNT003" not in data["signals"]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--judge", "openai:gpt"], "--judge expects claude:NAME"),
        (["--judge", "claude:"], "--judge expects claude:NAME"),
        (["--judge-cache", "somewhere"], "--judge-cache needs --judge"),
    ],
)
def test_judge_options_that_cannot_work_are_usage_errors(
    options: list[str], message: str, claims: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(claims), *options]) == 2
    assert message in capsys.readouterr().err


def test_a_missing_claude_program_is_a_usage_error(
    claims: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert main(["paper", str(claims), "--judge", "claude:claude-opus-5-5"]) == 2
    assert "the program `claude` was not found" in capsys.readouterr().err
