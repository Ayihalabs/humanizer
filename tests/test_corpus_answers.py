"""The script that answers the corpus job files, with a stand-in for the program it runs."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

TOOLS = Path(__file__).parent.parent / "eval" / "tools"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


answers = _load("answer_jobs")
build = _load("build_corpus")

# Stands in for `claude`: reports a run on standard output as one JSON event per
# line, as that program does with --output-format stream-json.
FAKE = """#!{python}
import json, os, sys

prompt = sys.stdin.read()
args = sys.argv[1:]
model = args[args.index("--model") + 1]
assert os.listdir(".") == [], "the working folder must be empty"
assert args[args.index("--tools") + 1] == ""
assert args[args.index("--system-prompt") + 1] == "You are a helpful assistant."
assert args[args.index("--output-format") + 1] == "stream-json" and "--verbose" in args


def say(writer, text):
    content = [{{"type": "thinking", "thinking": "Not part of the answer."}}]
    content.append({{"type": "text", "text": text}})
    message = {{"model": writer, "content": content}}
    print(json.dumps({{"type": "assistant", "message": message}}))


def fail(why):
    print(json.dumps({{"type": "result", "is_error": True, "result": why}}))
    sys.exit(1)


print(json.dumps({{"type": "system", "subtype": "init", "model": model}}))
if os.environ.get("FAKE_SIGNED_OUT"):
    fail("Not logged in · Please run /login")
if "single word" in prompt:
    text, sent = "ok", int(os.environ.get("FAKE_OVERHEAD", "40"))
elif prompt.startswith("Quote"):
    text, sent = "You are a helpful assistant.", 60
elif "FAIL" in prompt and os.environ.get("FAKE_FAIL"):
    fail("Not logged in")
else:
    text, sent = "An answer of several words. " * 30, 500
used = {{model: {{"outputTokens": 200}}, "side-model": {{"outputTokens": 20}}}}
shared = "FAIL" in prompt and os.environ.get("FAKE_SHARED")
if shared == "unsaid":
    pass  # a result with no message behind it
elif shared:
    # Two models each wrote a part of what is returned.
    say(model, text[:200])
    say("other-model", text[200:])
elif model == "model-two" and os.environ.get("FAKE_SWITCH"):
    # The model asked for is stopped and another writes the answer. The one that
    # was stopped has used more tokens, so tokens do not say who the writer is.
    used = {{model: {{"outputTokens": 450}}, "other-model": {{"outputTokens": 400}}}}
    say(model, "A draft that was stopped.")
    say("other-model", text)
else:
    say(model, text)
usage = {{"input_tokens": sent, "cache_read_input_tokens": 0}}
result = {{"type": "result", "is_error": False, "result": text}}
print(json.dumps({{**result, "usage": usage, "modelUsage": used}}))
"""

JOBS = [
    ("dev", "m1", "plain"),
    ("dev", "m2", "FAIL"),
    ("heldout", "m1", "plain"),
    ("heldout", "m2", "p"),
]


@pytest.fixture
def fake(tmp_path: Path) -> str:
    path = tmp_path / "fake-claude"
    path.write_text(FAKE.format(python=sys.executable), encoding="utf-8")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def staging(tmp_path: Path) -> Path:
    """Four jobs, their pairs and their human texts, as `select` leaves them."""
    work, root = tmp_path / "staging", tmp_path / "repo"
    pairs = []
    for index, (half, alias, word) in enumerate(JOBS):
        pmcid = f"PMC90000{index}"
        human = root / "eval" / half / "texts" / f"{pmcid.lower()}-human.txt"
        human.parent.mkdir(parents=True, exist_ok=True)
        human.write_text("A human sentence here. " * 40, encoding="utf-8")
        output = work / "out" / half / f"{pmcid.lower()}-ai.txt"
        job = {"id": pmcid, "prompt": f"Write {word} text {index}.", "output": str(output)}
        path = work / "jobs" / f"{half}-{alias}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job) + "\n", encoding="utf-8")
        pairs.append({"pmcid": pmcid, "half": half, "model": alias, "source": "S.", "words": 160})
    lines = "".join(json.dumps(pair) + "\n" for pair in pairs)
    (work / "pairs.jsonl").write_text(lines, encoding="utf-8")
    return work


def run(staging: Path, fake: str, *more: str) -> int:
    models = ["--model", "m1=model-one", "--model", "m2=model-two"]
    code: int = answers.main(["--staging", str(staging), "--command", fake, *models, *more])
    return code


def outputs(staging: Path) -> list[Path]:
    return sorted((staging / "out").glob("*/*-ai.txt"))


def test_every_job_is_answered_and_the_writer_recorded(
    staging: Path, fake: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(staging, fake) == 0
    written = outputs(staging)
    assert len(written) == 4
    assert all(path.read_text("utf-8").startswith("An answer of several") for path in written)
    records = [json.loads(path.with_suffix(".json").read_text("utf-8")) for path in written]
    assert [record["input_tokens"] for record in records] == [500] * 4
    assert [record["writer"] for record in records] == ["model-one", "model-two"] * 2
    assert [record["started"] for record in records] == ["model-one", "model-two"] * 2
    assert records[0]["models"] == {"model-one": 200, "side-model": 20}
    printed = capsys.readouterr().out
    assert "a one-line prompt was sent as 40 tokens" in printed
    assert "| You are a helpful assistant." in printed
    assert "heldout-m2         1 written by model-two" in printed
    assert "PMC9" not in printed and "pmc9" not in printed

    # A second run finds nothing left to do.
    assert run(staging, fake) == 0
    assert "already answered: 4" in capsys.readouterr().out


def test_the_manifests_name_the_recorded_writer(staging: Path, fake: str) -> None:
    assert run(staging, fake) == 0
    root = staging.parent / "repo"
    finish = ["--root", str(root), "finish", "--staging", str(staging), "--date", "2026-12-12"]
    assert build.main(finish) == 0  # no --generator needed: every answer has a record
    rows = [
        json.loads(line)
        for half in ("dev", "heldout")
        for line in (root / "eval" / half / "manifest.jsonl").read_text("utf-8").splitlines()
    ]
    ai = [row for row in rows if row["label"] == "ai"]
    assert [row["generator"] for row in ai] == ["model-one", "model-two"] * 2
    assert all(row["source"].endswith("Prompt: see eval/README.md.") for row in ai)


def test_an_answer_another_model_wrote_is_set_aside_and_not_tried_again(
    staging: Path, fake: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_SWITCH", "1")
    assert run(staging, fake) == 0
    assert [path.parent.name for path in outputs(staging)] == ["dev", "heldout"]
    records = sorted((staging / "out").glob("*/*-ai.json"))
    assert len(records) == 4
    aside = json.loads(records[1].read_text("utf-8"))
    assert (aside["writer"], aside["started"]) == ("other-model", "model-two")
    assert aside["models"] == {"model-two": 450, "other-model": 400}
    printed = capsys.readouterr().out
    assert "Answered now: 2; set aside: 2; failed: 0" in printed
    assert "dev-m2             1 set aside: other-model wrote in place of the model" in printed

    # The model asked for was stopped once; the job is not sent again.
    monkeypatch.delenv("FAKE_SWITCH")
    assert run(staging, fake) == 0
    assert "already answered: 2; set aside earlier: 2" in capsys.readouterr().out
    assert len(outputs(staging)) == 2

    # The pairs of the jobs set aside leave the corpus: the human text, and the
    # AI text an earlier build left there.
    root = staging.parent / "repo"
    (root / "eval" / "dev" / "texts" / "pmc900001-ai.txt").write_text("Old.", encoding="utf-8")
    finish = ["--root", str(root), "finish", "--staging", str(staging), "--date", "2026-12-12"]
    assert build.main(finish) == 0
    assert "1 pairs written, 1 dropped for a missing answer" in capsys.readouterr().out
    for half in ("dev", "heldout"):
        rows = (root / "eval" / half / "manifest.jsonl").read_text("utf-8").splitlines()
        assert [json.loads(row).get("generator") for row in rows] == [None, "model-one"]
        assert len(list((root / "eval" / half / "texts").iterdir())) == 2

    # Asked to, it answers everything again.
    assert run(staging, fake, "--replace") == 0
    assert len(outputs(staging)) == 4


def test_an_answer_is_not_named_without_a_recorded_writer(staging: Path, fake: str) -> None:
    assert run(staging, fake) == 0
    for record in (staging / "out").glob("*/*-ai.json"):
        models = json.loads(record.read_text("utf-8"))["models"]
        record.write_text(json.dumps({"models": models}), encoding="utf-8")
    root = staging.parent / "repo"
    finish = ["--root", str(root), "finish", "--staging", str(staging), "--date", "2026-12-12"]
    assert build.main(finish) == 2
    assert build.main([*finish, "--generator", "m1=model-one", "--generator", "m2=named"]) == 0
    rows = (root / "eval" / "dev" / "manifest.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(row).get("generator") for row in rows] == [None, "model-one", None, "named"]


@pytest.mark.parametrize("shared", ["two-models", "unsaid"])
def test_an_answer_that_is_not_one_models_message_is_not_kept(
    shared: str,
    staging: Path,
    fake: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FAKE_SHARED", shared)
    assert run(staging, fake) == 1
    assert len(outputs(staging)) == 3
    assert "failed   1  the run does not show which one model wrote" in capsys.readouterr().out


def test_nothing_is_answered_when_the_model_is_sent_more_than_the_prompt(
    staging: Path, fake: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_OVERHEAD", "9000")
    assert run(staging, fake) == 2
    assert outputs(staging) == []
    assert "9000 tokens for a one-line prompt" in capsys.readouterr().err


def test_a_signed_out_program_is_reported_with_the_way_to_sign_in(
    staging: Path, fake: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_SIGNED_OUT", "1")
    assert run(staging, fake) == 2
    assert outputs(staging) == []
    error = capsys.readouterr().err
    assert "the check could not be run: Not logged in" in error
    assert f"sign in with `{fake} auth login`" in error


def test_a_failed_job_is_reported_and_can_be_run_again(
    staging: Path, fake: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_FAIL", "1")
    assert run(staging, fake) == 1
    assert len(outputs(staging)) == 3
    assert "failed   1  Not logged in" in capsys.readouterr().out
    monkeypatch.delenv("FAKE_FAIL")
    assert run(staging, fake) == 0
    assert "already answered: 3" in capsys.readouterr().out
    assert len(outputs(staging)) == 4


def test_one_half_only(staging: Path, fake: str) -> None:
    assert run(staging, fake, "--only", "dev") == 0
    assert [path.parent.name for path in outputs(staging)] == ["dev", "dev"]


def test_a_missing_program_or_job_folder_is_an_error(
    staging: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(staging, str(tmp_path / "no-such-program")) == 2
    assert "the check could not be run" in capsys.readouterr().err
    assert answers.main(["--staging", str(tmp_path / "empty")]) == 2
    assert answers.main(["--staging", str(staging), "--no-check", "--model", "m1=x"]) == 2


def test_the_program_is_run_with_no_tools_and_a_one_line_system_prompt() -> None:
    line = answers.command_line("claude", "some-model")
    assert line[:4] == ["claude", "--print", "--model", "some-model"]
    assert line[line.index("--tools") + 1] == ""
    assert line[line.index("--system-prompt") + 1] == "You are a helpful assistant."
    assert "--no-session-persistence" in line and "--strict-mcp-config" in line
    assert line[line.index("--output-format") + 1] == "stream-json"
