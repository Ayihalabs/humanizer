# Agent instructions

These apply to every coding agent in this repository (Codex, Claude Code,
others) and to human contributors.

## What this project is

`aitells` reads a text and reports the features in it that AI-writing
detectors key on. It shows located evidence. It never states whether a text is
AI-generated.

`docs/SPEC.md` is the contract. Read it before changing or reviewing anything.

## Layout

| Path | Contents |
| --- | --- |
| `docs/SPEC.md` | Normative behaviour, hand-written |
| `docs/SIGNALS.md` | Signal reference, generated from the registry |
| `src/aitells/text.py` | Words, sentences, paragraphs, offsets (SPEC section 2) |
| `src/aitells/languages.py` | The languages a text can be read in, and how one is chosen (SPEC section 15) |
| `src/aitells/measures.py` | Document-level measurements (SPEC section 12) |
| `src/aitells/predict.py` | A language model's guesses for each word (SPEC section 13) |
| `src/aitells/ollama.py` | The local model server, for word guesses and for help reading a PDF; loopback only, and only when asked for |
| `src/aitells/judge.py` | A judge's questions and the checking of its answers (SPEC section 14) |
| `src/aitells/claude_cli.py` | The judge, and the PDF reader, that send text to a Claude model; only when asked for |
| `src/aitells/signals/` | One module per signal group |
| `src/aitells/report.py` | `analyze` and the report format (SPEC section 4) |
| `src/aitells/evaluate.py` | Corpus evaluation (SPEC section 7) |
| `src/aitells/paper/` | Paper ingest, a model's labels for a PDF's blocks, paper report, HTML view (SPEC sections 9 to 11) |
| `examples/` | A synthetic sample paper |
| `tests/` | Unit, spec-sync, golden and CLI tests |
| `eval/dev/` | Development half of the corpus; the French texts are under `fr/` |
| `eval/heldout/` | Held-out half, French under `fr/`; see the rule below |
| `eval/tools/` | Scripts that build the corpus, measure other human text and measure PDF reading; the only code that uses the network |
| `eval/work/` | The corpus scripts' working folder; not in git |

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/pytest
```

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

```bash
.venv/bin/mypy
```

```bash
.venv/bin/aitells docs --check
```

All four checks must pass before a pull request is opened. CI runs the same
commands.

## Rules for implementing

- Spec and behaviour change in the same pull request. No behaviour without a
  spec section; no spec section without tests.
- One signal or one concern per pull request.
- No runtime dependencies and no network access without the owner's decision
  recorded in the spec.
- Never add a verdict, probability or overall "AI score" to any output.
- After changing a signal's metadata, run `aitells docs --write`.
- Golden files under `tests/golden/` are regenerated with
  `AITELLS_UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_golden.py tests/test_paper_report.py`.
  Read the diff before committing it.
- Pull request descriptions state what changed and which spec sections are
  touched. They do not argue that the change is correct; the reviewer decides.

## Rules for reviewing

The reviewer is a different agent or person from the implementer. The point of
the review is an independent reading of the spec.

1. Work from `docs/SPEC.md` and the diff. Do not take the pull request
   description, code comments or commit messages as evidence of what the code
   does.
2. For every signal the diff adds or changes, write at least five inputs of
   your own from the spec text, without looking at the existing tests first.
   Include inputs that should not be flagged. Run them and compare with what
   the spec requires.
3. Treat `tests/golden/` as a regression snapshot made by the implementation.
   It is not evidence of correctness.
4. For changes to the report view, open a generated report in a browser as
   well as reading the code, and try text that contains HTML markup. The
   paper's text is untrusted input.
5. Always check: offsets and excerpts are exact; findings of one signal do not
   overlap; ordering matches SPEC section 4; no output states or estimates AI
   authorship; lists in the spec and the code are identical; ordinary human
   prose is not flooded with findings.
6. Report, do not repair. List defects most severe first, each with: file and
   line, the input, what the spec requires (with section number), and what
   happened. Spec ambiguities are findings too.
7. If you found nothing, say "No defects found" and list what you ran. Do not
   pad the review.

Disagreements between implementer and reviewer are settled by the spec. If the
spec is silent, the repository owner decides and the spec is updated.

Only the repository owner merges.

## Held-out data

`eval/heldout/` exists so that results on it mean something.

- The implementing agent MUST NOT read, list, search or copy anything under
  `eval/heldout/` except its `README.md`, and MUST NOT ask for per-document
  results from it.
- The reviewer or CI runs `aitells eval eval/heldout/manifest.jsonl`, and
  `aitells eval eval/heldout/fr/manifest.jsonl` for French, and reports
  aggregate numbers only.
- Thresholds and word lists are tuned on `eval/dev/` only.
- The scripts in `eval/tools/` write both halves and print totals only. An
  implementing agent may run them, and MUST NOT open what they leave for the
  held-out half in the working folder `eval/work/` (`pairs.jsonl`, `cache/`,
  and the `heldout` job and answer files), nor the same files of the French
  corpus under `eval/work/fr/`.

## Definition of done

- Spec section written or updated, with flagged and unflagged examples.
- Tests cover every row of the spec's example tables.
- `pytest`, `ruff`, `mypy` and `aitells docs --check` pass.
- An independent review has been requested.
