"""The Ollama client (SPEC section 13), against a stand-in server on this computer."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from aitells.cli import main
from aitells.ollama import PREAMBLES, OllamaLabeller, OllamaPredictor
from aitells.paper.labels import LABELS, LabellerError
from aitells.predict import Guess, PredictorError


class Stand:
    """Answers as an Ollama server would, and keeps what it was sent."""

    def __init__(self) -> None:
        self.family = "gemma4"
        self.models = [{"name": "gemma4:e4b", "model": "gemma4:e4b", "digest": "abc123def456"}]
        self.generate: Any = {
            "logprobs": [
                {
                    "token": " cat",
                    "top_logprobs": [
                        {"token": " cat", "logprob": -0.25},
                        {"token": " dog", "logprob": -2.5},
                    ],
                }
            ]
        }
        self.chat: Any = {"message": {"role": "assistant", "content": '{"labels": {"1": "prose"}}'}}
        self.fail_first = 0  # answer this many generate requests with a 500
        self.bare_first = 0  # answer this many with a token but no probabilities
        self.requests: list[tuple[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.requests.append((self.path, None))
                self._send(200, {"models": outer.models})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, body))
                if self.path == "/api/show":
                    known = any(body["model"] == item["name"] for item in outer.models)
                    answer = {"details": {"family": outer.family}}
                    self._send(200 if known else 404, answer if known else {"error": "not found"})
                elif self.path == "/api/chat":
                    self._send(200, outer.chat)
                elif outer.fail_first > 0:
                    outer.fail_first -= 1
                    self._send(500, {"error": "busy"})
                elif outer.bare_first > 0:
                    outer.bare_first -= 1
                    self._send(200, {"response": " cat", "done": True})
                else:
                    self._send(200, outer.generate)

            def _send(self, status: int, answer: Any) -> None:
                data = json.dumps(answer).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args: Any) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def stand() -> Iterator[Stand]:
    server = Stand()
    yield server
    server.server.shutdown()
    server.server.server_close()


def test_it_names_the_model_and_its_version(stand: Stand) -> None:
    predictor = OllamaPredictor("gemma4:e4b", stand.url)
    assert predictor.name == "ollama:gemma4:e4b"
    assert predictor.digest == "abc123def456"
    assert predictor.identity.startswith("ollama:gemma4:e4b@abc123def456#")
    stand.models[0]["digest"] = "0000"
    assert OllamaPredictor("gemma4:e4b", stand.url).identity != predictor.identity


def test_it_asks_for_one_token_after_the_writing_prompt(stand: Stand) -> None:
    predictor = OllamaPredictor("gemma4:e4b", stand.url)
    assert predictor.guesses("The") == [Guess(" cat", -0.25), Guess(" dog", -2.5)]
    path, body = stand.requests[-1]
    assert path == "/api/generate"
    assert body["prompt"] == PREAMBLES["gemma"] + "The"
    assert (body["raw"], body["stream"], body["think"]) == (True, False, False)
    assert (body["logprobs"], body["top_logprobs"]) == (True, 20)
    assert body["options"] == {"num_predict": 1, "temperature": 0, "num_ctx": 4096}


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org:11434",
        "http://192.168.1.20:11434",
        "https://127.0.0.1:11434",
        "http://127.0.0.1.example.org",
        "file:///tmp/x",
    ],
)
def test_only_this_computer_is_ever_asked(url: str) -> None:
    with pytest.raises(PredictorError, match="must be on this computer"):
        OllamaPredictor("gemma4:e4b", url)


def test_localhost_names_are_accepted(stand: Stand) -> None:
    port = stand.url.rsplit(":", 1)[1]
    assert OllamaPredictor("gemma4:e4b", f"http://localhost:{port}/").name == "ollama:gemma4:e4b"


def test_a_model_that_is_not_installed_is_named(stand: Stand) -> None:
    with pytest.raises(PredictorError, match="no model named llama9; see `ollama list`"):
        OllamaPredictor("llama9", stand.url)


def test_a_family_without_a_prompt_is_refused(stand: Stand) -> None:
    stand.family = "llama"
    with pytest.raises(PredictorError, match="no prompt is defined for models of the llama family"):
        OllamaPredictor("gemma4:e4b", stand.url)


def test_no_server_is_reported_as_such(stand: Stand) -> None:
    url = stand.url
    stand.server.shutdown()
    stand.server.server_close()
    with pytest.raises(PredictorError, match=r"no Ollama server answers at .*start Ollama first"):
        OllamaPredictor("gemma4:e4b", url, timeout=2)


def test_an_answer_without_probabilities_is_asked_for_again(
    stand: Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aitells.ollama.time.sleep", lambda seconds: None)
    predictor = OllamaPredictor("gemma4:e4b", stand.url)
    stand.bare_first = 2
    assert predictor.guesses("The")[0] == Guess(" cat", -0.25)
    # A server that never gives them cannot be used.
    stand.generate = {"response": " cat"}
    with pytest.raises(PredictorError, match="returned no word probabilities"):
        predictor.guesses("The")


def test_a_model_that_expects_the_text_to_end_has_no_guesses(stand: Stand) -> None:
    predictor = OllamaPredictor("gemma4:e4b", stand.url)
    stand.generate = {"response": "", "done": True, "done_reason": "stop"}
    assert predictor.guesses("The end.") == []
    assert _generate_calls(stand) == 1  # a real answer: not asked for again


def test_a_passing_server_error_is_tried_again(
    stand: Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aitells.ollama.time.sleep", lambda seconds: None)
    predictor = OllamaPredictor("gemma4:e4b", stand.url)
    stand.fail_first = 2
    assert predictor.guesses("The")[0] == Guess(" cat", -0.25)
    stand.fail_first = 3
    with pytest.raises(PredictorError, match="gave HTTP 500 to /api/generate"):
        predictor.guesses("The")


# --- from the command line ---------------------------------------------------------


@pytest.fixture
def cats(tmp_path: Path) -> Path:
    """A text the stand-in guesses nearly every word of: its first guess is always ' cat'."""
    path = tmp_path / "cats.txt"
    path.write_text(" ".join(["cat"] * 240) + ".", encoding="utf-8")
    return path


def _generate_calls(stand: Stand) -> int:
    return sum(1 for path, _ in stand.requests if path == "/api/generate")


def test_analyze_with_a_model_and_a_cache(
    stand: Stand, cats: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "cache"
    model = ["--model", "ollama:gemma4:e4b", "--model-url", stand.url, "--model-cache", str(cache)]
    assert main(["analyze", str(cats), *model]) == 0
    assert "  Expected words: 1.00" in capsys.readouterr().out
    assert _generate_calls(stand) == 240
    # The second run reads the cache and asks the model for nothing.
    assert main(["analyze", str(cats), "--format", "json", *model]) == 0
    assert json.loads(capsys.readouterr().out)["model"] == "ollama:gemma4:e4b"
    assert _generate_calls(stand) == 240


def test_without_the_option_no_server_is_contacted(
    stand: Stand, cats: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["analyze", str(cats), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["model"] is None
    assert stand.requests == []


def test_paper_and_eval_take_the_model_too(
    stand: Stand, cats: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model = ["--model", "ollama:gemma4:e4b", "--model-url", stand.url]
    assert main(["paper", str(cats), "--format", "json", *model]) == 0
    assert json.loads(capsys.readouterr().out)["model"] == "ollama:gemma4:e4b"
    manifest = tmp_path / "manifest.jsonl"
    lines = [
        {"path": "cats.txt", "label": label, "source": "Made for this test."}
        for label in ("ai", "human")
    ]
    manifest.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    assert main(["eval", str(manifest), "--format", "json", *model]) == 0
    measured = json.loads(capsys.readouterr().out)["measurements"]["expected_word_share"]
    assert measured["ai"] == {"documents": 1, "mean": 0.996}
    # Without a model the measurement has no value for any text.
    assert main(["eval", str(manifest), "--format", "json"]) == 0
    measured = json.loads(capsys.readouterr().out)["measurements"]["expected_word_share"]
    assert measured["human"] == {"documents": 0, "mean": None}


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--model", "llamacpp:gemma"], "--model expects ollama:NAME"),
        (["--model", "ollama:"], "--model expects ollama:NAME"),
        (["--model-cache", "somewhere"], "--model-cache needs --model"),
        (["--model", "ollama:gemma4:e4b", "--model-url", "http://example.org"], "on this computer"),
        (["--model", "ollama:gemma4:e4b", "--model-url", "http://127.0.0.1:9"], "no Ollama server"),
    ],
)
def test_model_options_that_cannot_work_are_usage_errors(
    options: list[str], message: str, cats: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for command in (["analyze", str(cats)], ["paper", str(cats)]):
        assert main([*command, *options]) == 2
        assert message in capsys.readouterr().err


# --- as the reader of a PDF (SPEC section 9.11) -------------------------------


def test_the_reader_is_asked_on_this_computer_and_held_to_the_form(stand: Stand) -> None:
    reader = OllamaLabeller("gemma4:e4b", stand.url)
    assert (reader.name, reader.remote) == ("ollama:gemma4:e4b", False)
    assert reader.identity == "ollama:gemma4:e4b@abc123def456#labels"
    assert reader.label("What are these?", [7, 8]) == '{"labels": {"1": "prose"}}'
    path, body = stand.requests[-1]
    assert path == "/api/chat"
    assert body["messages"] == [{"role": "user", "content": "What are these?"}]
    assert (body["think"], body["stream"]) == (False, False)
    assert body["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 1200}
    labels = body["format"]["properties"]["labels"]
    assert (labels["required"], labels["additionalProperties"]) == (["7", "8"], False)
    assert labels["properties"]["7"] == {"type": "string", "enum": list(LABELS)}


def test_a_reader_of_any_family_will_do(stand: Stand) -> None:
    stand.family = "llama"
    assert OllamaLabeller("gemma4:e4b", stand.url).name == "ollama:gemma4:e4b"


def test_a_reader_elsewhere_is_refused() -> None:
    with pytest.raises(ValueError, match="must be on this computer"):
        OllamaLabeller("gemma4:e4b", "http://example.org:11434")


def test_a_reader_that_is_not_there_is_an_error(stand: Stand) -> None:
    with pytest.raises(ValueError, match="no model named nothing"):
        OllamaLabeller("nothing", stand.url)


def test_a_reader_without_an_answer_is_an_error(stand: Stand) -> None:
    stand.chat = {"done": True}
    with pytest.raises(LabellerError, match="gave no answer"):
        OllamaLabeller("gemma4:e4b", stand.url).label("What are these?", [1])
