# Held-out corpus

Texts here are never read by whoever implements or tunes the signals. That is
what makes results on them meaningful.

- Implementing agents: do not open, list or search anything in this folder
  other than this file.
- Reviewers and CI: run `aitells eval eval/heldout/manifest.jsonl` and share
  aggregate numbers only. The French half is under `fr/` and the same rules
  hold for it: `aitells eval eval/heldout/fr/manifest.jsonl`.

The texts were put here by `eval/tools/build_corpus.py`, which assigns each
pair of texts to a half from a hash of its identifier and prints totals only.
Nobody chose what went where, and nobody needs to look to rebuild it.

Format and sources: see [../README.md](../README.md).
