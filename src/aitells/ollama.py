"""A model served by Ollama on this computer: its next-word guesses (SPEC
section 13) and its labels for the blocks of a PDF (SPEC section 9.11).

The only network access in the package, and only to a loopback address: the
text never leaves the machine by this route. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from typing import Any

from aitells.paper.labels import LABELS, LabellerError
from aitells.predict import GUESSES, Guess, PredictorError

DEFAULT_URL = "http://127.0.0.1:11434"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
CONTEXT_TOKENS = 4096
LABEL_CONTEXT_TOKENS = 8192
ATTEMPTS = 3

# What is put before the text, by model family. A chat model asked to continue
# bare text guesses poorly; told that it is writing, it guesses as a writer.
PREAMBLES = {
    "gemma": (
        "<bos><start_of_turn>user\nWrite a passage of prose.<end_of_turn>\n<start_of_turn>model\n"
    ),
}


class _Server:
    """A model on an Ollama server, which must be on this computer."""

    def __init__(self, model: str, url: str, timeout: float) -> None:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "http" or parts.hostname not in LOOPBACK_HOSTS:
            raise PredictorError(
                f"the model server must be on this computer (http://127.0.0.1 or localhost): {url}"
            )
        self.model = model
        self._url = url.rstrip("/")
        self._timeout = timeout

    @property
    def name(self) -> str:
        return f"ollama:{self.model}"

    def _digest(self) -> str:
        models = self._call("/api/tags", None).get("models")
        for item in models if isinstance(models, list) else []:
            if isinstance(item, dict) and self.model in (item.get("name"), item.get("model")):
                return str(item.get("digest") or "")
        return ""

    def _call(self, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self._url + path, data=data, headers={"Content-Type": "application/json"}
        )
        problem = "no answer"
        for attempt in range(ATTEMPTS):
            try:
                with urllib.request.urlopen(request, timeout=self._timeout) as response:
                    answer = json.loads(response.read())
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    raise PredictorError(
                        f"Ollama has no model named {self.model}; see `ollama list`"
                    ) from error
                problem = f"HTTP {error.code}"
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                reason = getattr(error, "reason", error)
                raise PredictorError(
                    f"no Ollama server answers at {self._url} ({reason}); start Ollama first"
                ) from error
            except ValueError:
                problem = "an answer that is not JSON"
            else:
                if isinstance(answer, dict):
                    return answer
                problem = "an answer that is not a JSON object"
            time.sleep(0.5 * (attempt + 1))
        raise PredictorError(f"the Ollama server at {self._url} gave {problem} to {path}")


class OllamaLabeller(_Server):
    """Says what each block of a PDF is (SPEC section 9.11)."""

    remote = False

    def __init__(self, model: str, url: str = DEFAULT_URL, timeout: float = 600.0) -> None:
        super().__init__(model, url, timeout)
        if not self._call("/api/show", {"model": model}):
            raise LabellerError(f"Ollama says nothing about a model named {model}")
        self.digest = self._digest()

    @property
    def identity(self) -> str:
        return f"{self.name}@{self.digest}#labels"

    def label(self, question: str, numbers: Sequence[int]) -> str:
        names = [str(number) for number in numbers]
        # The server holds the model to this form, so every piece gets a label from the list.
        form = {
            "type": "object",
            "required": ["labels"],
            "properties": {
                "labels": {
                    "type": "object",
                    "required": names,
                    "additionalProperties": False,
                    "properties": {
                        name: {"type": "string", "enum": list(LABELS)} for name in names
                    },
                }
            },
        }
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": question}],
            "format": form,
            "think": False,
            "stream": False,
            "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": LABEL_CONTEXT_TOKENS, "num_predict": 1200},
        }
        message = self._call("/api/chat", body).get("message")
        said = message.get("content") if isinstance(message, dict) else None
        if not isinstance(said, str):
            raise LabellerError(f"{self.name} gave no answer")
        return said


class OllamaPredictor(_Server):
    def __init__(self, model: str, url: str = DEFAULT_URL, timeout: float = 120.0) -> None:
        super().__init__(model, url, timeout)
        details = self._call("/api/show", {"model": model}).get("details")
        family = str(details.get("family") or "") if isinstance(details, dict) else ""
        preamble = next((text for key, text in PREAMBLES.items() if family.startswith(key)), None)
        if preamble is None:
            raise PredictorError(
                f"no prompt is defined for models of the {family or 'unnamed'} family; "
                f"known: {', '.join(sorted(PREAMBLES))}"
            )
        self._preamble = preamble
        self.digest = self._digest()

    @property
    def identity(self) -> str:
        prompt = hashlib.sha256(self._preamble.encode("utf-8")).hexdigest()[:12]
        return f"{self.name}@{self.digest}#{prompt}"

    def guesses(self, context: str) -> list[Guess]:
        body = {
            "model": self.model,
            "prompt": self._preamble + context,
            "raw": True,
            "think": False,
            "stream": False,
            "keep_alive": "10m",
            "logprobs": True,
            "top_logprobs": GUESSES,
            "options": {"num_predict": 1, "temperature": 0, "num_ctx": CONTEXT_TOKENS},
        }
        for attempt in range(ATTEMPTS):
            answer = self._call("/api/generate", body)
            if answer.get("done_reason") == "stop" and answer.get("response") == "":
                # The model's best guess is that the passage ends here. It then
                # writes nothing, and the server has no probabilities to give.
                return []
            try:
                return [
                    Guess(str(item["token"]), float(item["logprob"]))
                    for item in answer["logprobs"][0]["top_logprobs"]
                ]
            except (KeyError, IndexError, TypeError, ValueError):
                time.sleep(0.5 * (attempt + 1))
        raise PredictorError(
            f"{self.name} returned no word probabilities; this needs a version of "
            "Ollama that supports logprobs"
        )
