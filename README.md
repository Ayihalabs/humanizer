# aitells

Expose the features of a text that AI-writing detectors key on.

Give it a text; it lists each place where something detectors and reviewers
associate with machine-generated prose appears, says which signal it is and
how much that signal is worth. It does not tell you whether the text was
written by AI. No tool can, and this one does not pretend to.

## Install

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

Python 3.11 or newer. No required runtime dependencies. PDF input needs the
optional package `pypdf`, which brings `fonttools` with it for reading some
embedded fonts. The command above installs both; on their own they are
`pip install "aitells[pdf]"`.

## Use

A paper (`.pdf`, `.docx`, `.md` or `.txt`) to an annotated report you open in
a browser:

```bash
.venv/bin/aitells paper paper.pdf --format html --output report.html
```

The report shows the paper's text with each finding highlighted in place, a
numbered list of the findings, counts per section and per signal, and an
explanation of every signal that fired. References, captions, tables, code
and small print are shown but not analysed. `--format json` gives the same
data for other tools; the default is a plain-text listing.

The paper can be in English or in French. The language is detected and named
in the report; `--language en` or `--language fr` sets it by hand. Each
language has its own word lists and thresholds, and a signal runs only in the
languages it was measured in. The report itself is always in English.

A PDF does not say which of its lines are headings, captions or tables. The
reader works that out from type sizes and positions, and a model can check
its work. `--reader` shows a model the first and last words of every block
and lets it say what each block is. The model can change what a block counts
as and never its text. With an Ollama model nothing leaves your computer:

```bash
.venv/bin/aitells paper paper.pdf --format html --output report.html --reader ollama:gemma4:e4b --reader-cache .aitells-reader
```

`--reader claude:claude-opus-5-5` asks a Claude model instead, through the
`claude` program. It labels more blocks correctly, and those first and last
words are sent to it; the report says so.

A bare piece of text, without structure:

```bash
.venv/bin/aitells analyze paper.txt
```

```bash
.venv/bin/aitells analyze paper.txt --format json
```

```bash
.venv/bin/aitells signals
```

With a language model on the same computer, two more signals show how
predictable the wording is, which is what detectors that measure perplexity
look at. It needs [Ollama](https://ollama.com) running with the model
`gemma4:e4b`, takes about a tenth of a second per word, and sends the text
nowhere else:

```bash
.venv/bin/aitells paper paper.pdf --format html --output report.html --model ollama:gemma4:e4b --model-cache .aitells-cache
```

A judge goes further and costs more: it sends the text to a Claude model,
through the `claude` program of Claude Code under the account you are signed
in to, and reports what that model points out: claims stated without
evidence, stock sentences about the paper itself, statements credited to
sources that are not named, lists of three abstract items, and last
sentences that restate their paragraph. It asks two questions about every
1500 words. A judge and a Claude reader are the only options that send text
off your computer, and the report says so:

```bash
.venv/bin/aitells paper paper.pdf --format html --output report.html --judge claude:claude-opus-5-5 --judge-cache .aitells-judge
```

From Python:

```python
from aitells import analyze

report = analyze(open("paper.txt", encoding="utf-8").read())
for finding in report.to_dict()["findings"]:
    print(finding["line"], finding["signal_id"], finding["excerpt"])
```

## What it looks for

Signals fall into five groups: lexical (stock words and phrases), structural
(sentence shape and rhythm), statistical (lexical variety; predictability is
planned), formatting (chatbot leftovers, Markdown, punctuation habits) and
content (unsourced claims). The implemented ones are listed in
[docs/SIGNALS.md](docs/SIGNALS.md).
Exact behaviour is defined in [docs/SPEC.md](docs/SPEC.md).

Every report also carries seven measurements of the whole text: sentence and
paragraph length variation, the share of short sentences, lexical variety,
hedging words and em dashes per 1000 words, and mean sentence length. They
are shown whether or not anything is flagged. Three of them back a signal
with a threshold; the other four are reported without one until there is
corpus data to set it from.

## How the project is run

- [docs/SPEC.md](docs/SPEC.md) is the contract. Behaviour and spec change
  together.
- One agent implements, a different one reviews from the spec and the diff.
  The rules for both are in [AGENTS.md](AGENTS.md).
- Tests come in three layers: unit tests per signal, a golden report for a
  known text, and a corpus evaluation ([eval/README.md](eval/README.md)).
- CI runs lint, type checks, tests, the docs check and the evaluation on every
  pull request.

## Limits

- English and French only. A text in another language is read as English,
  and the report says that it does not look like English.
- French is newer and thinner than English. Eight of the eighteen signals
  run on French text. Its numbers come from 60 pairs of Discussion sections
  from three medical journals ([eval/README.md](eval/README.md)), and no
  other French writing was measured, so nobody knows yet how often ordinary
  French prose is flagged. The judge and the two language-model signals are
  not run on French, and no French PDF has been read.
- The two signals that use a language model were set for one model,
  `gemma4:e4b`, on one kind of text. With another model they are not run.
- Most of what the judge points out is common in human papers too. The
  exception so far is a statement credited to a source that is not named:
  the judge found one in 23 of 30 AI texts and 5 of 32 human ones, on AI
  texts that were written with no sources to cite. The signal CNT001 now
  finds the common forms of these without a judge. A judge's reading is not
  a measurement, and Claude Opus 5.5 declines some biomedical texts.
- CNT001 takes a sentence with no citation marker for an unsourced one. An
  abstract or a news report carries none, and a PDF's superscript citations
  are recognised only by rule of thumb.
- PDF reading is rule-based and was measured on twelve published papers
  only ([eval/README.md](eval/README.md)). There it keeps 97% of the body
  text, 94% of what it analyses is body text, and it finds three in four
  section titles. Prose set in small type is left out unless a reader
  brings it back, a title that runs into its paragraph is missed, and the
  reading order is the order in which the PDF draws its lines. A letter
  whose font does not say which character it is shows as `�`. A scan with
  no text layer is refused.
- A reader corrects the rules' labels; it cannot split or join blocks or
  repair their text. Gemma undoes about half of the false headings and
  Claude Opus 5.5 three in four; Gemma also takes some licence notes and
  addresses for prose.
- Headings are shown but not analysed.
- Thresholds marked provisional in the spec were set without corpus data.
- The evaluation corpus is a starter: 66 pairs of research-article
  Introductions, with the AI texts from one model family
  ([eval/README.md](eval/README.md)). The rhythm thresholds were set on it.
  The word lists could not be: they almost never fire on it. Three
  measurements still have no threshold.
- The lexical-variety signal was set on AI text of one genre from one model
  family. About 2% to 7% of human texts in two collections of other genres
  reach its threshold, news most often.
