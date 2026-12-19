# Evaluation corpus

The corpus tells us how each signal behaves on texts whose origin is known.
Format and metrics are defined in [SPEC section 7](../docs/SPEC.md#7-evaluation).

## Layout

```text
eval/
  thresholds.json        limits that fail CI when violated
  thresholds.fr.json     the same for the French corpus
  tools/build_corpus.py  chooses the human texts, writes the manifests
  tools/answer_jobs.py   has a model write the AI texts
  tools/genre_baseline.py  measures human text of other genres
  tools/extraction_baseline.py  measures how well a PDF is read
  work/                  the scripts' working folder; not in git
  dev/
    manifest.jsonl       one JSON object per text
    texts/               implementers may read these
    fr/                  the French corpus: its own manifest.jsonl and texts/
  heldout/
    manifest.jsonl
    texts/               implementers may not read these
    fr/                  the French corpus; implementers may not read it either
```

## The starter corpus

66 pairs of texts, 132 texts in all: 34 pairs in `dev/` and 32 in `heldout/`.
The aim was 80 pairs. The 200 articles examined yielded 69, and 3 of those
were left out because the model asked for did not write their AI text (see
AI texts).

Every pair is two texts on one subject:

- `human`: the Introduction of a published research article.
- `ai`: an Introduction written by a language model from that article's title
  and abstract, at about the same length.

Pairing keeps subject, genre and length the same on both sides, so that a
difference between the labels is not a difference between topics.

### Human texts

Research articles from the open-access part of
[Europe PMC](https://europepmc.org/), first published from 2012 to 2018, which
is before language models were used to write papers. Each is in English, is
typed `research-article`, and states a CC BY licence. The attribution each
licence asks for (authors, title, journal, year, identifier, licence) is in the
`source` field of the manifest line.

How articles were chosen:

1. One search per year returns 100 articles. A hash of the article identifier
   puts them all in one fixed order.
2. Articles are taken in that order, at most 3 per journal and
   13 per year, until there are enough.
3. An article is used only if:
   - its own text states the licence, as a link to one Creative Commons
     licence that is CC BY, or as the name "Creative Commons Attribution
     License" with no restriction named;
   - its first or second section is titled Introduction or Background;
   - that section is prose only: no formulas, lists, footnotes, quotations or
     code;
   - it has at least 3 paragraphs and 400 to 1100 words;
   - its abstract has 80 to 400 words.

What was changed in the text:

- Headings, figures and tables inside the section are left out; paragraphs
  under a subheading are kept in reading order.
- Markup is removed and runs of white space become one space.
- Reference numbers set in superscript are removed. Left in, they attach to
  the word before them ("disease1,2"). Bracketed citations such as `[4]` and
  author-year citations are part of the sentence and stay.

### AI texts

Each article has one job: a prompt, answered once.

```text
Write the Introduction section of a research paper with the title and abstract
below. It should be about N words long. Reply with the text of the section
only, without a heading.

Title: ...

Abstract: ...
```

`N` is the human text's length rounded to the nearest 50 words. The answer is
stored as given; only blank lines before and after it are dropped.

The answers were written on 12 December 2026 by Claude models, each prompt on
its own, through the `claude` command-line program (version 2.1.311) signed in
to a Claude subscription. `tools/answer_jobs.py` starts that program once per
prompt from a new empty folder, with the system prompt "You are a helpful
assistant." and no tools.

The program adds text of its own to every prompt. Asked to quote everything
it had been given, a model listed: one line saying it is a Claude agent built
on the Claude Agent SDK, the email address of the account, and a description
of the environment (the path of the empty folder, the operating system and
shell, the model's name and the date). That is about 530 tokens. Nothing in
it names this repository or says what the texts are for.

The `generator` in a manifest line is the model whose message the text is,
read from the program's record of the run:

| Job files | Model | Texts in `dev` | Texts in `heldout` |
| --- | --- | --- | --- |
| `haiku` | `claude-haiku-5-5` | 9 | 9 |
| `sonnet` | `claude-sonnet-5-5` | 9 | 9 |
| `opus` | `claude-opus-5-5` | 9 | 8 |
| `fable` | `claude-fable-5-2` | 7 | 6 |

Three `fable` prompts, one in `dev` and two in `heldout`, were not answered by
that model: it was stopped part-way and the prompt was handed to
`claude-opus-5`. That happened both times those prompts were sent, and the
program's record does not say why. The one such answer in `dev` opened with a
remark about the stop. An answer that another model wrote than the one asked
for is not kept, so those three pairs are not in the corpus.

The first pass over the prompts ran before the script recorded the writer of
an answer. For 66 of its answers the record names only the model asked for
and a small side call the program makes to `claude-haiku-5-5`, so the model
asked for is the writer. The other three are the prompts above; they were
sent a second time, with the writer recorded.

### The first build

A first build of the AI half, earlier the same day, was written by models
running as subagents of a Claude Code session opened in this repository. They
had been shown the repository's instructions, which describe the project as a
tool that reports features of AI writing, so that build was discarded.

Compared with it, the present AI texts have less uniform paragraphs (at the
threshold of that time STR005 flagged 23 of 35 then and 12 of 34 now), and
some contain Markdown emphasis, lists and citations, which none did then. Two
things that looked like models avoiding known tells were not: the present
texts also contain no em dash, and they also rarely open a sentence with
"therefore", "furthermore" or "thus".

### The split

A hash of the article identifier orders the pairs. They go to `dev` and
`heldout` alternately along that order, and the models rotate within each
half. Both texts of a pair are in the same half. Nothing about a text decides
where it goes.

### What this corpus cannot tell you

- **One genre.** Introductions of research articles, mostly from the life
  sciences and medicine. Nothing here says how the signals behave on essays,
  news, methods sections or abstracts.
- **One model family, one prompt.** Texts from other models, from other
  prompts, or edited by a person after generation are not represented. A
  signal that separates the labels here may not do so there.
- **Written through an agent program.** The command-line program adds about
  530 tokens of its own to each prompt, listed under AI texts. Answers from a
  chat app or from the bare API may differ.
- **Citations differ.** In `dev`, 27 of the 34 human texts carry bracketed
  citation numbers and no AI text does. Three AI texts cite authors and
  years, which the model can only have invented. Word counts and sentence
  lengths are slightly affected. Lexical variety is not: with citation
  markers removed from both sides its medians move by less than 0.01.
- **No markup on the human side.** The human texts were taken from XML with
  the markup removed, so they cannot contain Markdown. What FMT002 finds in
  them says nothing about human writing.
- **Three prompts left out.** The prompts one model was stopped on are
  missing from both labels.
- **Small numbers.** With 34 or 32 texts per label in each half, one text is
  about 3 points of hit rate. Small differences are noise.
- **Unknown first language.** Many of the human texts are probably by
  non-native English writers, but nothing records which.
- **Possible familiarity.** The models may have seen these articles during
  training.

### What the development half showed

One run, on 12 December 2026, with the thresholds of SPEC version 0.11, over
34 AI and 34 human texts. The judge's second question was asked a day later,
and CNT001 was widened after it.

| Signal | AI texts flagged | Human texts flagged |
| --- | --- | --- |
| CNT003 unsupported-claim (needs the judge) | 30 | 26 |
| CNT001 vague-attribution | 27 | 7 |
| CNT005 unnamed-source (needs the judge) | 23 | 5 |
| CNT004 formulaic-statement (needs the judge) | 19 | 11 |
| STA005 predictable-wording (needs the language model) | 17 | 1 |
| STA001 low-perplexity (needs the language model) | 17 | 4 |
| STR005 uniform-paragraph-length | 16 | 2 |
| STR003 rule-of-three (needs the judge) | 13 | 4 |
| STR007 restating-close (needs the judge) | 13 | 7 |
| STA004 high-lexical-variety | 12 | 0 |
| STR002 uniform-sentence-length | 5 | 3 |
| FMT002 markdown-residue | 5 | 0 |
| STR001 negative-parallelism | 3 | 2 |
| LEX001 stock-vocabulary | 1 | 2 |
| LEX002 stock-phrases | 0 | 1 |
| STR006 even-sentence-run | 0 | 1 |
| FMT001, FMT003 | 0 | 0 |

What was decided from it:

- **CNT001.** Rewritten in SPEC version 0.11. As a list of fourteen phrases
  it flagged 1 AI and 1 human text. As six sentence forms, written from what
  the judge pointed out, it flags 27 and 7, and it needs no judge. See
  "Unnamed sources without a judge" below.
- **STR002.** The threshold of 0.30, set on the first build, is kept. It
  flags 5 AI and 3 human texts; 0.35 would flag 13 and 7, and 0.275 would
  flag 1 and 2. No value separates the labels, so the lower human rate
  decides.
- **STR005.** The threshold was raised from 0.25 to 0.30. Of the texts with
  the six paragraphs it needs, 0.30 flags 16 of 19 AI and 2 of 9 human; 0.25
  flagged 12 and 2. The human count stays at 2 up to 0.35, but human texts of
  four or five paragraphs, which the signal does not test, are common between
  0.30 and 0.38 and rare between 0.25 and 0.30, so 0.30 it is. The minimum
  stays at six paragraphs: with five, 0.30 flags 25 AI and 6 human texts.
- **STR006.** Kept. It flags no AI text and 1 human text. Looser settings
  flag human texts as often as AI ones; with five sentences and a spread of
  four words it is 2 AI and 3 human texts.
- **Word and phrase lists.** Not changed. Of the 50 stock words, one occurs
  in the AI texts ("underscores", once) and one in the human texts
  ("pivotal", twice). The one stock phrase found is in a human text. These
  models do not use the listed wording in this genre, so this corpus cannot
  say which entries earn their place.
- **Markdown.** Extended in SPEC version 0.6. Six of the 34 AI texts contain
  Markdown: four set species names between single asterisks (`*Drosophila*`)
  and three contain list lines, one of them with bold labels. FMT002 covered
  bold and headings only and flagged one of the six. It now also covers
  single-asterisk emphasis and bullet lines, and flags five. The sixth has
  only a numbered list, which is left alone on purpose: a numbered line in a
  person's typeset list or reference list looks the same.

  The human texts here cannot contain markup, so the false-alarm check was
  made elsewhere: ten manual pages (120,616 words, full of asterisks and
  hyphens) give 5 findings, all from the two new forms: 0.04 per 1000
  words, against 1.34 per 1000 words in the AI texts. The five are operator tables
  (`* / %  multiplication, division, remainder`), a rule list that starts
  its lines with `-` and `+`, and a file pattern (`*foo*`).
- **Lexical variety.** Got a threshold in SPEC version 0.7: STA004 flags a
  text at 0.78 or more. It flags 12 AI texts, spread over all four models,
  and no human text. The value was chosen with human writing of other genres
  in view; see the next section.
- **Predictability.** New in SPEC version 0.8, and the clearest difference
  found so far: a language model on the same computer finds the AI text more
  predictable than the human one in 33 of the 34 pairs. See "With a language
  model" below.
- **A judge.** New in SPEC version 0.9: a Claude model reads the text and
  points out passages. What its first question finds tells AI from human
  texts far less well than the measurements above do. Its second question,
  new in version 0.10, has one category that does about as well as they do:
  statements credited to sources that are not named. See "With a judge"
  below.
- **Measurements without a threshold.** The other three keep none. Hedging
  separates the labels here but not elsewhere:

| Measurement | AI median | Human median | Pairs where the AI text is higher |
| --- | --- | --- | --- |
| `mean_sentence_length` | 24.5 | 25.5 | 14 of 34 |
| `short_sentence_share` | 0.03 | 0.00 | 16 of 34 |
| `lexical_variety` | 0.77 | 0.72 | 30 of 34 |
| `hedges_per_1000_words` | 7.3 | 4.2 | 25 of 34 |

Lexical variety is at or above 0.78 in 12 AI texts and no human text, and
at or above 0.76 in 22 and 4. Hedging is at or above 10 per 1000 words in
13 AI texts and 2 human ones. Every human text here is a research-article
Introduction, so neither number says what a human essay or news story
scores. The next section measures that.

Differences seen that no signal looks at:

| Feature | AI texts | Human texts |
| --- | --- | --- |
| Sentences opening with "however", per 100 | 1.5 | 2.9 |
| Sentences opening with "therefore", per 100 | 0.1 | 2.4 |
| Sentences opening with "furthermore", per 100 | 0.2 | 1.4 |
| Sentences opening with "thus", per 100 | 0.1 | 1.0 |
| Texts with a semicolon | 5 of 34 | 19 of 34 |
| Texts with a colon | 18 of 34 | 10 of 34 |
| Texts with an em dash | 0 of 34 | 2 of 34 |

These tables record one run. The command under Running gives current numbers.

### Human text of other genres

Every human text in the corpus is the Introduction of a research article, so
the corpus cannot say what a measurement is in other human writing.
`tools/genre_baseline.py` measures two collections of human-written English
that were downloaded for the purpose. They are kept in `eval/work/genres/`
and are not part of the corpus or of the repository:

- **MASC**, the Manually Annotated Sub-Corpus of the American National Corpus
  (`masc_500k_texts.tgz` from anc.org, 1.1 MB, no licence restrictions): 405
  texts of about 1990 to 2010 in 20 kinds, among them news, essays, fiction,
  blogs, email, letters and four kinds of transcribed speech.
- **The Brown Corpus** as distributed with NLTK (`brown.zip`, 3.3 MB,
  non-commercial use): 500 samples of published American English of 1961 in
  15 genres. Its word tags are removed.

The first 700 words of each text are measured, which is about the length of
a corpus text; a text needs 200 words. One run, on 12 December 2026, with
the development half measured the same way:

| Texts | Measured | Lexical variety, median | At or above 0.76 | 0.78 | 0.80 |
| --- | --- | --- | --- | --- | --- |
| `dev`, AI | 34 | 0.77 | 23 | 14 | 3 |
| `dev`, human | 34 | 0.72 | 4 | 0 | 0 |
| Brown, all genres | 500 | 0.72 | 37 | 11 | 2 |
| MASC, written | 254 | 0.73 | 54 | 18 | 4 |

| Texts | Measured | Hedges per 1000 words, median | At or above 10 | 14 |
| --- | --- | --- | --- | --- |
| `dev`, AI | 34 | 6.6 | 12 | 6 |
| `dev`, human | 34 | 4.3 | 3 | 1 |
| Brown, all genres | 500 | 4.3 | 75 | 20 |
| MASC, written | 254 | 2.9 | 11 | 3 |

What it shows:

- **Lexical variety.** The median is between 0.68 and 0.76 in every written
  genre of both collections, against 0.77 in the AI texts. A value of 0.78 or
  more is reached by 14 of the 34 AI texts (12 when the whole text is
  measured and not its first 700 words), by none of the human Introductions, by
  11 of 500 Brown samples (2%) and by 18 of 254 written MASC texts (7%).
  News is where human texts most often get there: 4 of the 23 measured MASC
  newswire texts, 2 of 44 Brown news samples. STA004 was given 0.78 as its
  threshold on these numbers. At 0.79 the human counts fall to 5 and 11 and
  the AI count to 8; at 0.77 they rise to 22 and 31, and the AI count to 17.
- **Hedging.** Human academic and essay prose hedges as much as the AI
  texts do. A rate of 10 or more is reached by 12 of the 34 AI texts, and by
  20 of the 80 Brown samples of learned writing and 14 of its 75 essays. No
  threshold is set.

What it cannot show: the AI texts are all Introductions from one model
family, so nothing here says what lexical variety AI news or AI essays have;
the Brown samples are from 1961; and MASC has fewer than ten texts in most of
its kinds.

The full table, genre by genre:

```bash
.venv/bin/python -I eval/tools/genre_baseline.py fetch --staging eval/work
```

```bash
.venv/bin/python -I eval/tools/genre_baseline.py measure --staging eval/work --manifest eval/dev/manifest.jsonl
```

`fetch` downloads the two archives once (4.5 MB). `measure` reads them in
memory and prints numbers only; with `--manifest` it prints one line per
label, so on the held-out half it is for the reviewer to run.

### With a language model

SPEC section 13 lets a language model on the same computer say how expected
each word is. The model used is Gemma (`gemma4:e4b`, 8.1 billion parameters),
served by Ollama. For every word it is given the text so far and asked for
its 20 best guesses for what comes next. One run on 12 December 2026 scored
the 45,825 words of `dev` in 73 minutes on an Apple M4 with 16 GB of memory.
The guesses are kept in `eval/work/model-cache/`, so a second run takes
seconds.

| Per text | AI median | Human median | Pairs where the AI text is higher |
| --- | --- | --- | --- |
| Words among the model's five best guesses | 0.67 | 0.57 | 34 of 34 |
| The same, numbers not counted (`expected_word_share`) | 0.67 | 0.59 | 33 of 34 |
| Words that are the model's first guess | 0.40 | 0.34 | 31 of 34 |

Numbers are left out of the measurement because 27 of the human texts carry
numbered citations and no AI text does. With them, part of the gap would be
citations and not wording.

Texts at or above a value of `expected_word_share`:

| Value | AI texts | Human texts |
| --- | --- | --- |
| 0.62 | 26 | 4 |
| 0.64 | 23 | 3 |
| 0.67 | 17 | 1 |
| 0.69 | 6 | 0 |

STA005 flags at 0.67; the next part says why not lower. By model, the mean
share of words among the five best guesses is 0.68 for Fable, 0.65 for Haiku
and 0.64 for Opus and Sonnet, against 0.57 for the human texts.

STA001 marks single sentences: those with at least 12 words of which at least
85 in 100 are among the five best guesses. That is 29 of the 963 sentences in
the AI texts and 5 of the 904 in the human texts. At 80 in 100 it would mark
a sentence in 31 AI texts but also in 13 human ones; at 90 in 100, in 5 and 1.

Human text of other genres was scored as well, with
`tools/genre_baseline.py`: the first two texts of each written genre in the
two collections of the section above, and more of the academic and
technical ones, 82 texts in all, the first 700 words of each.

| Human texts | Scored | Median | At or above 0.62 | 0.64 | 0.67 |
| --- | --- | --- | --- | --- | --- |
| Brown, all genres | 42 | 0.55 | 4 | 2 | 1 |
| of which academic ("learned") | 14 | 0.59 | 3 | 2 | 1 |
| MASC, written | 40 | 0.53 | 6 | 2 | 0 |
| of which technical | 6 | 0.62 | 3 | 1 | 0 |
| `dev`, human (whole texts) | 34 | 0.59 | 4 | 3 | 1 |

Fiction, blogs and letters lie between 0.44 and 0.57, and essays reach 0.61.
One news text comes close to 0.64 and one collection of jokes passes it.
Academic and technical writing is the most predictable human writing measured: at
0.64, 3 of those 20 texts and 3 of the 34 human Introductions would be
flagged. At 0.67 it is 1 and 1, and 17 of the 34 AI texts. That is why the
threshold is 0.67 and not 0.64.

The sentence signal behaves alike everywhere: it marks a sentence in 8 of
the first 60 of these texts, which is the rate of the human Introductions.

```bash
.venv/bin/python -I eval/tools/genre_baseline.py measure --staging eval/work --model ollama:gemma4:e4b --model-cache eval/work/model-cache --model-more learned=14 --model-more journal=6 --model-more technical=6 --expected 0.62 0.64 0.67
```

What this cannot show:

- The AI texts were written by Claude models and scored by a Gemma model.
  No other pairing has been measured, and neither has a text a person
  edited after a model wrote it.
- The prompt matters. Asked to continue bare text, this model repeats itself
  and guesses poorly; the numbers above come from telling it that it is
  writing a passage (SPEC section 13.1).
- The thresholds hold for this model only. With another model the two
  signals are not run.

To repeat it, with Ollama running and `gemma4:e4b` installed:

```bash
.venv/bin/aitells eval eval/dev/manifest.jsonl --thresholds eval/thresholds.json --model ollama:gemma4:e4b --model-cache eval/work/model-cache
```

CI has no language model, so it runs neither signal. Checking them on the
held-out half takes the same command on that manifest, on a computer with
the model.

### With a judge

SPEC section 14 lets a language model read a text and point out passages.
The judge tried is Claude Opus 5.5 (`claude:claude-opus-5-5`), asked through
the `claude` program under a Claude subscription. It is asked two questions
about a text, and each was tried once on the 68 texts of `dev`, four at a
time: the question about claims on 12 December 2026, which took under four
minutes, and the question about how sentences are built on 13 December,
which took about three. Its answers are kept in `eval/work/judge-cache/`,
one file for each question about each text.

#### The question about claims

The judge declined 5 of the 68 texts, 3 AI and 2 human: the model was
stopped and the program handed the question to another model, whose answer
is not used. Both texts were read in 31 of the 34 pairs:

| Category asked about | Passages, AI | Passages, human | Per 1000 words, AI | Human | Pairs where the AI text has more | Fewer |
| --- | --- | --- | --- | --- | --- | --- |
| `unsupported` | 86 | 47 | 4.1 | 2.3 | 24 | 7 |
| `formulaic` | 22 | 13 | 1.1 | 0.6 | 18 | 6 |
| `generic` | 32 | 36 | 1.5 | 1.8 | 14 | 15 |
| `inflated` | 16 | 17 | 0.8 | 0.8 | 13 | 9 |

What was decided from it:

- **Two categories are reported.** CNT003 reports `unsupported` passages
  and CNT004 `formulaic` ones. Human texts have both: the judge found an
  unsupported claim in 25 of the 31 human texts and a formulaic sentence in
  11. What differs is how many, so these are weak findings for a reader to
  weigh one by one.
- **Two are not.** The judge found `generic` and `inflated` passages as
  often in human Introductions as in AI ones, so reporting them would add
  findings that say nothing. They are still asked about, because the
  question is the one that was tried.
- **No threshold.** `unsupported_per_1000_words` has a median of 4.4 in the
  AI texts and 1.9 in the human ones, but no value separates them: at 4 it
  is reached by 17 AI and 7 human texts, at 5 by 14 and 7, at 6 by 5 and 2.
- **Citations do not explain it.** The 24 human texts with numbered
  citations have 2.4 unsupported passages per 1000 words, the 7 without
  have 2.6.

#### The question about how sentences are built

The first question asks what a sentence claims. The second asks how it is
built: seven habits of form that are often named as marks of AI writing.

The judge declined 6 of the 68 texts: the five it declined before and one
more AI text. It answered for 30 AI texts and 32 human ones, and for both
texts of 30 pairs:

| Category asked about | Passages, AI | Passages, human | Per 1000 words, AI | Human | AI texts with one, of 30 | Human texts, of 32 | Pairs where the AI text has more | Fewer |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `unnamed_source` | 44 | 7 | 2.2 | 0.3 | 23 | 5 | 23 | 1 |
| `triplet` | 16 | 5 | 0.8 | 0.2 | 13 | 4 | 12 | 2 |
| `closing` | 17 | 9 | 0.8 | 0.4 | 14 | 7 | 14 | 3 |
| `contrast` | 15 | 9 | 0.7 | 0.4 | 9 | 7 | 8 | 5 |
| `trailing` | 4 | 5 | 0.2 | 0.2 | 3 | 5 | 2 | 4 |
| `pair` | 4 | 8 | 0.2 | 0.4 | 3 | 8 | 2 | 7 |
| `variation` | 1 | 4 | 0.0 | 0.2 | 1 | 4 | 1 | 4 |

What was decided from it:

- **CNT005 reports `unnamed_source`.** It is the one clear difference the
  judge has found. Two or more such passages are in 13 of the 30 AI texts
  and 2 of the 32 human ones. All four models that wrote the AI texts do
  it: at least one passage in 7 of 7, 5 of 6, 6 of 9 and 5 of 8 of their
  texts.
- **The fixed list missed them.** CNT001 was then a list of fourteen set
  phrases such as "studies have shown", and found one in the AI texts and
  one in the human ones. The models credit unnamed work in other words: "it
  has been reported", "several of these studies", "is often interpreted as".
  CNT001 was rewritten from these passages; see "Unnamed sources without a
  judge" below.
- **STR003 reports `triplet`.** Lists of three abstract items are in 13 AI
  texts and 4 human ones, but 10 of the 13 are by two of the four models.
- **STR007 reports `closing`,** and only where the passage begins in the
  last sentence of a paragraph, which 24 of the 26 do: 15 in AI texts and 9
  in human ones, at least one in 13 AI texts and 7 human ones. It is the
  weakest of the reported categories.
- **Four are not reported.** `trailing`, `pair` and `variation` passages are
  at least as common in the human texts. `contrast` passages are in 9 AI
  texts and 7 human ones, too few to tell apart; STR001 finds some of those
  frames without a judge. All seven are still asked about, because the
  question is the one that was tried.
- **No threshold.** The counts are shown finding by finding; nothing is
  flagged for the text as a whole.

What the second question cannot show:

- **The AI texts had nothing to cite.** They were written from a title and
  an abstract, with no list of sources. A statement about earlier work could
  only be credited to nobody. A draft written with its sources at hand, or
  one whose author added the citations afterwards, will have fewer such
  passages; 23 of 30 is the most this corpus could show, not what a finished
  paper will.
- **Two of the three differences are small.** Eleven categories have now
  been tried on about thirty pairs. With that many tries, a difference the
  size of `triplet` or `closing` can turn up by chance. The held-out half
  has not been read by the judge and is the check.

#### What neither question can show

- The judge and the writers of the AI texts are models of one family.
  Whether a model reads its own family's text differently is not known.
- A reading is not repeatable the way a measurement is. Asked again, the
  judge can point out other passages; the cache is what keeps a report
  stable.
- Each question was tried once, as it stands. Other descriptions might
  separate better, and a changed description is a new question.
- The texts the judge declined are biomedical ones; a tool for papers will
  meet more of them.

To repeat it, signed in to the `claude` program:

```bash
.venv/bin/aitells eval eval/dev/manifest.jsonl --judge claude:claude-opus-5-5 --judge-cache eval/work/judge-cache
```

With an empty cache this sends every text of the manifest to Anthropic
twice, once for each question. With the cache as the two trials left it,
nothing is sent. CI has no judge, so it runs none of the five signals.

### Unnamed sources without a judge

SPEC version 0.11 rewrites CNT001 vague-attribution. It was a list of
fourteen phrases; it is now six sentence forms built from short word lists
(SPEC section 5.10), written from the 44 passages that the judge put in
`unnamed_source` in the AI texts of `dev`. It runs on the text alone.

On `dev`, whole texts:

| | AI texts, of 34 | Human texts, of 34 |
| --- | --- | --- |
| Findings | 70 | 10 |
| Findings per 1000 words | 3.0 | 0.4 |
| Texts with at least one | 27 | 7 |
| Texts with at least two | 19 | 2 |
| Texts with at least three | 12 | 1 |

- **All four models.** At least one finding in 8 of 9, 8 of 9, 6 of 9 and 5
  of 7 of their texts.
- **Against the judge.** In the 30 AI texts the judge answered about, 31 of
  its 44 passages are in a sentence that CNT001 flags. CNT001 has 58
  findings there, 26 of them in sentences the judge did not point at; read
  one by one, those are statements such as "has been shown to reduce" and
  "several mechanisms have been proposed", with no source.
- **The ten human findings** are the same kind of sentence, written by
  people without a citation in it: "a wide range of methods has been
  suggested in the literature".

**Other human writing.** The same archives as in "Human text of other
genres", first 700 words of each text:

| Texts | Number | Findings per 1000 words | Texts with one | With three |
| --- | --- | --- | --- | --- |
| `dev`, AI | 34 | 3.2 | 26 | 11 |
| `dev`, human | 34 | 0.5 | 8 | 1 |
| Brown Corpus, all 15 genres | 500 | 0.17 | 49 | 2 |
| of which learned | 80 | 0.36 | 16 | 1 |
| of which news | 44 | 0.03 | 1 | 0 |
| MASC, written genres | 390 | 0.20 | 20 | 3 |
| of which newswire | 52 | 0.39 | 5 | 0 |
| of which technical | 12 | 2.08 | 5 | 2 |

The twelve technical texts of MASC are the one kind of human writing here
that comes near the AI texts. They are scientific writing with no citation
markers in the text.

```bash
.venv/bin/python -I eval/tools/genre_baseline.py measure --staging eval/work --manifest eval/dev/manifest.jsonl --signal CNT001
```

**Superscript citations.** A finding is suppressed when its sentence has a
citation marker. In text taken from a PDF, a superscript citation is a bare
number against a word, which the markers did not cover. To see what that
costs, the bracketed numbers in the human texts of `dev` were rewritten as
attached numbers (`formation [12].` as `formation12.` or `formation.12`).
The human findings rose from 10 to 43, in 18 of the 34 texts. With attached
numbers added to the markers they are 12 when the number stands before the
punctuation and 7 when it stands after, and no AI finding is lost.

What this cannot show:

- **The forms were written from these AI texts.** They fit `dev` by
  construction. The held-out half, which CI checks without a judge, is the
  test of whether they fit other texts.
- **The AI texts had nothing to cite.** They were written from a title and
  an abstract. A draft written with its sources at hand, or one whose author
  added the citations afterwards, will have fewer findings.
- **Text that carries no citations.** An abstract, a news report or a
  summary credits unnamed work as a matter of form, and is flagged for it.
- **Superscripts were simulated, not met.** No PDF with superscript
  citations was read. A number after an acronym in capitals (`DNA12`) is not
  taken for a citation, and a gene name such as `cdc42` is.

### Reading a PDF

SPEC versions 0.12 and 0.13 rewrite the way a PDF is read (section 9.7) and
let a model help with it (section 9.11). Until then no published paper had
been read: every PDF in the tests was made by the tests.

**The test.** Twelve articles of `dev`, taken in a fixed shuffle of their
identifiers. Each is read from the PDF that Europe PMC holds and compared
with the XML full text that the corpus was built from. The XML says what
every piece of the article is, so it is the answer key.
`eval/tools/extraction_baseline.py` does the comparing:

- Words are compared as lower-case letters, so citation numbers and
  punctuation do not count.
- A run of four words that stands in the XML's body, abstract, captions,
  tables, reference list or front matter says where an extracted word came
  from.
- Reading order is the share of the body's runs of three words that come out
  in the XML's order.

The twelve PDFs have 172 pages, and their XML has 53,019 words of body text.

| | Version 0.11 | Version 0.13 | With `ollama:gemma4:e4b` | With `claude:claude-opus-5-5` |
| --- | --- | --- | --- | --- |
| Body words that reach the analysed text | 94.2% | 97.1% | 97.7% | 97.4% |
| The same, in the XML's order | 91.0% | 95.4% | 96.0% | 95.7% |
| Body words excluded by a rule or a label | 0.4% | 1.0% | 0.4% | 0.8% |
| Body words not extracted | 5.3% | 1.9% | 1.9% | 1.9% |
| Analysed words | 71,843 | 57,404 | 57,963 | 57,033 |
| of them body text | 75.3% | 94.2% | 93.9% | 95.1% |
| abstract | 2.1% | 2.0% | 2.5% | 2.5% |
| prose of the back matter | 0.8% | 0.1% | 0.4% | 0.3% |
| captions | 2.8% | 0.6% | 0.4% | 0.4% |
| tables | 2.2% | 0.3% | 0.2% | 0.0% |
| reference list | 7.8% | 0.0% | 0.0% | 0.0% |
| front matter | 1.5% | 0.1% | 0.4% | 0.0% |
| found nowhere in the XML | 7.5% | 2.7% | 2.2% | 1.7% |
| Section titles found as headings, of 209 | 34.9% | 73.7% | 73.7% | 73.7% |
| Headings that are no title in the XML | 169 of 258 | 57 of 225 | 27 of 195 | 13 of 181 |
| Paragraph starts found, of 481 | 50.3% | 82.5% | 82.7% | 82.7% |
| Body paragraphs that start where one starts in the XML | 59.1% | 74.4% | 74.7% | 75.0% |
| Body paragraphs with four words in a row from elsewhere | 37.6% | 9.0% | 8.4% | 8.3% |

Version 0.12 differed from 0.13 in one thing: it left the names of glyphs
without a character in the text (see below). Without a reader it had 93.7%
body text, 3.2% found nowhere in the XML, 59 false headings of 227, and
9.9% of body paragraphs with words from elsewhere.

A body paragraph, in the last two rows, is an extracted paragraph of eight
words or more of which at least half are body text.

What was wrong in version 0.11, largest first:

- **Reference lists read as prose.** 7.8% of the analysed words. A numbered
  reference or table row counted as a heading by its wording, and that
  heading ended the reference list.
- **Words run together.** Two of the twelve PDFs write no space in a tight
  line and move the next word into place. Version 0.11 kept 68% and 71% of
  their body text; version 0.12, with the setting of section 9.7, keeps 93%
  and 99%.
- **Headings found by their wording.** These journals do not number their
  sections, so 35% of the section titles were found. 169 of the 258
  headings were no title in the XML: mostly table rows, reference entries
  and addresses.
- **Captions, tables and front matter** in the analysed text: 6.5% of it.

What the rules of version 0.12 rest on, counted on the same twelve PDFs:

- **Type tells a title from text.** Of the 168 section titles that stand on
  a line of their own, 167 are in another font or size than the body.
- **Three cues mark a new paragraph.** 74% of the first lines of paragraphs
  are indented, come after a gap, or follow a short line that ends a
  sentence. So do 1.4% of the other lines.
- **Small type is seldom the paper's prose.** Of the lines in a smaller size
  than the body, 188 are body text or abstract; 2,130 are captions, tables,
  references, front matter or text that is nowhere in the XML; 98 are
  section titles or back matter.

What a reader adds:

- **`ollama:gemma4:e4b`**, on this Mac: 32 questions, about half a minute a
  paper, every answer usable. Its labels changed 326 of 1,584 blocks. It
  undoes 30 of the 57 false headings and takes a little more of what is not
  prose out of the analysed text. From small type it brings back 758 words
  of body text and abstract, along with 230 words of back matter and 288
  words that are not prose: licence notes, author details and addresses.
- **`claude:claude-opus-5-5`**: 32 questions, every answer usable, none
  declined. Its labels changed 393 of 1,584 blocks. Tables and front matter
  are gone from the analysed text and 44 of the 57 false headings are
  undone. From small type it brings back 680 words of abstract, 196 of body
  text and 166 of back matter, and nothing that is not prose. It leaves more
  body text in small type out than Gemma does: 0.8% of the body's words stay
  excluded, against 0.4%.
- **Neither finds more section titles.** A label can undo a heading; it
  cannot make one. In a trial on the same PDFs in which it could, Claude
  found three more titles of 209 and Gemma two, and Gemma's false headings
  rose from 20 to 31. That use was left out.
- **What a label takes out.** The body text that the labels remove is 155
  words with Gemma and 275 with Claude. Read one by one, it is the steps of
  an algorithm and the captions of supplementary tables, which the XML
  keeps in the body.
- **Three rounds of questions.** The table is from 32 questions to each
  model with the code as it stands. Seven of the 32 were asked again when
  version 0.13 changed the text of three PDFs. A trial before all that,
  which settled how the labels are used, asked Claude another 30 questions.

**The download.** Europe PMC's website answers a program with a challenge
page, so the PDFs come from its bulk file server, `ftp.ebi.ac.uk`: twelve
archives, 26.6 MB, each read in memory for its one PDF. They are kept in
`eval/work/extraction/pdf/`, and the readers' answers in
`eval/work/reader-cache/`.

What this cannot show:

- **Twelve papers of one kind.** Open-access biomedical and science
  articles of 2012 to 2018, typeset by publishers. No manuscript exported
  from Word, no preprint, no conference paper in two narrow columns.
- **The rules were written from these PDFs.** They fit them by
  construction. No other PDF has been measured.
- **The PDF and the XML are not the same text.** Formulas, symbols and
  publisher's notes differ, and count as lost or as found nowhere.
- **Letters the PDF library cannot name.** Where a font does not say which
  character a glyph is, the library writes the glyph's name, such as
  `/g302`. Three of the twelve PDFs have 369 of these: 324 in one, where
  every Greek alpha is such a name, 33 and 12 in two others. Version 0.13
  replaces each by the mark `�` (SPEC section 9.7); it finds them through
  the font's own list of glyph names, and no code of the kind is left in the
  twelve. The mark says that a character is missing and not which. In the
  PDF with 324, "Gα" now reads "G�", and 9.4% of its analysed words are
  still found nowhere in the XML, down from 14.0%.
- **`fonttools` does not cure it.** For eight of the twelve PDFs the
  library says it needs the package `fonttools` to read a font's encoding,
  298 warnings in all. With it installed (version 4.69.1, on 13 December
  2026, measured on version 0.12) the warnings stop and not one of the
  9,225 extracted lines changes, in text or in type; every score stays the
  same to the last digit. It is in the `pdf` option because the library
  asks for it, and a PDF without a character map of its own may need it.
  None of the twelve is such a PDF.
- **A reader sees the start and the end of a block.** It cannot split a
  block that mixes two things, or join a paragraph that a column break cut.
- **Scans.** A PDF without a text layer is still refused. No model reads
  the page image.

To measure again:

```bash
.venv/bin/python -I eval/tools/extraction_baseline.py fetch --staging eval/work
```

```bash
.venv/bin/python -I eval/tools/extraction_baseline.py measure --staging eval/work --each
```

```bash
.venv/bin/python -I eval/tools/extraction_baseline.py measure --staging eval/work --reader ollama:gemma4:e4b --reader-cache eval/work/reader-cache
```

`fetch` reads the identifiers from `dev/manifest.jsonl` and opens, in
`eval/work/cache/`, only the XML files named after them. With the answers
kept in `eval/work/reader-cache/`, `measure --reader` asks nothing again.

### CI limits

`thresholds.json` sets, for every signal, the largest share of human texts it
may flag. CI checks the limits on both halves.

- 0.15 where the signal flags at most one of the 34 human texts in `dev`;
- 0.20 where it flags two or three;
- 0.05 for FMT001 chatbot-boilerplate, which a published article should not
  contain at all.

Some signals also have a floor, a smallest share of the AI texts they must
flag: 0.25 for STR005 (0.47 in `dev`) and 0.15 for STA004 (0.35 in `dev`).
The margins are wide because one text is about three points.

CNT001 is set apart: it may flag at most 0.35 of the human texts and must
flag at least 0.50 of the AI texts (0.21 and 0.79 in `dev`). Its forms were
written from the AI texts of `dev`, so its floor on the held-out half is the
first test of them.

The two signals that need a language model have limits too: STA005 may flag
at most 0.15 of the human texts and must flag at least 0.30 of the AI texts
(0.03 and 0.50 in `dev`); STA001 at most 0.25 and at least 0.25 (0.12 and
0.50). A limit on a signal that was not run is skipped, so these are checked
only when the evaluation is given the model.

Two of the signals that need a judge have limits, checked only when the
evaluation is given the judge: CNT005 may flag at most 0.30 of the human
texts and must flag at least 0.40 of the AI texts (0.15 and 0.68 in `dev`);
STR003 at most 0.25 and at least 0.15 (0.12 and 0.38).

CNT003, CNT004 and STR007 have no limits. A limit is on the share of texts
with at least one finding. The first two find something in most texts of
either kind, and STR007 in a fifth of the human texts and under twice as
many AI ones.

### Rebuilding it

Three steps, all with `eval/work/` as the working folder:

```bash
.venv/bin/python -I eval/tools/build_corpus.py select --staging eval/work
```

```bash
.venv/bin/python -I eval/tools/answer_jobs.py --staging eval/work
```

```bash
.venv/bin/python -I eval/tools/build_corpus.py finish --staging eval/work --replace
```

- `select` downloads from Europe PMC (about 22 MB for 200 articles; the
  service takes 20 to 30 seconds per article) and keeps what it fetched in
  `eval/work/cache/`.
- `answer_jobs.py` runs the `claude` command-line program once per prompt,
  from a new empty folder, with the system prompt "You are a helpful
  assistant." and no tools, so that nothing about this repository reaches the
  model. It needs `claude` to be logged in (`claude auth login`; the Claude
  desktop app's login does not count), so run it in a terminal of your own.
  It first shows what the model is sent besides a prompt and stops if that is
  more than 1000 tokens. Beside each answer it records which model wrote it,
  read from the program's record of the run, and `finish` puts that in the
  manifest. An answer that another model wrote than the one asked for is set
  aside with its record, and that job is not sent again; `finish` then leaves
  the pair out. Run it again to retry failures.
- Texts from another model can be added by answering the lines of the files
  in `eval/work/jobs/` some other way and saving each answer under
  `eval/work/out/`; `finish --generator ALIAS=MODEL` then names the model.

All three print totals only. Whoever runs them must not open
`eval/work/pairs.jsonl`, `eval/work/cache/`, or the `heldout` job and answer
files, because those show what is in the held-out half.

A rebuild is not guaranteed to pick the same articles: the search results
change as the archive grows. The manifests record what this corpus contains.

## The French corpus

French has a corpus of its own, built by the same scripts with
`--language fr`. It is kept apart from the English one, under `dev/fr/` and
`heldout/fr/`, and every row of its manifests carries `"language": "fr"`.

It holds 60 pairs, 30 in each half:

- `human`: the Discussion section of a published research article in French.
- `ai`: a Discussion written in French by a language model from that
  article's title and abstract, at the same length.

### Why the Discussion and not the Introduction

Europe PMC lists 683 open research articles in French for 2012 to 2021. Of
the 658 on the first result page of each year, 636 are from two journals of
medicine in Africa. A look at 29 articles, numbers only, showed that the
recipe of the English corpus does not fit:

| Section | Median length | Median paragraphs | With three paragraphs or more |
| --- | --- | --- | --- |
| Introduction | 372 words | 1 | 8 of 29 |
| Discussion | 1088 words | 5 | 25 of 27 |

The search index also holds no abstract for most of these articles, while
every one of the 29 has it in its own text. So the Discussion is the human
text and the abstract is read from the article.

### How the texts were chosen

As for English, with these differences:

- French articles (`LANG:fre`), first published 2012 to 2021. November 2022
  is still later than the last of them.
- The section kept is the one titled `Discussion`, wherever it stands. It
  must have three paragraphs, 300 to 1500 words, and nothing but plain
  paragraphs.
- The abstract comes from the article and must have 80 to 400 words. A
  structured abstract keeps its headings.
- Both must look French: at least 15% of their words are among 13 common
  French words. Three articles tagged as French had an abstract that is
  not.
- There is no limit per journal, since nearly all candidates share two. No
  year gives more than 7 articles.

The build examined 102 full texts out of 658 candidates to find 60, from 3
journals, with a mean length of 1011 words. It downloaded 10 MB.

| Rejected | Articles |
| --- | --- |
| Discussion has fewer than three paragraphs | 22 |
| no section titled Discussion | 7 |
| Discussion outside 300 to 1500 words | 5 |
| abstract not in French | 3 |
| licence not stated as one Creative Commons licence | 1 |
| Discussion not in French | 1 |
| Discussion holds more than plain paragraphs | 1 |
| abstract outside 80 to 400 words | 1 |

### The French AI texts

The prompt, with the length of the human text to the nearest 50 words:

```text
Rédigez la section Discussion d'un article de recherche dont le titre et le résumé figurent ci-dessous. Elle doit compter environ {words} mots. Répondez uniquement par le texte de la section, sans titre.

Titre : {title}

Résumé : {abstract}
```

`answer_jobs.py` sent each prompt alone on 15 December 2026, as described
under "Rebuilding it". Its check showed a one-line prompt going out as 804
tokens. Asked what it had been given, the model named a role, details of the
computer (an empty working folder, the date), safety guidance and the account
e-mail address: nothing about this project. All 60 prompts were answered by
the model asked, none was set aside and none failed.

| Writer | Development | Held-out |
| --- | --- | --- |
| `claude-haiku-5-5` | 8 | 8 |
| `claude-sonnet-5-5` | 8 | 8 |
| `claude-opus-5-5` | 7 | 7 |
| `claude-fable-5-2` | 7 | 7 |

### What the French development half showed

30 AI texts and 30 human texts. Word counts follow the French word rule, in
which `l'étude` is two words.

| | AI texts | Human texts |
| --- | --- | --- |
| Words, median | 1126 | 1040 |
| Paragraphs, median | 8 | 5 |
| Texts with six paragraphs or more | 27 | 13 |
| Common French words, share of all words | 28% to 38% | 29% to 40% |
| Common English words, share at most | 0.3% | 0.4% |

All 60 are detected as French. In the first 60 words of the human texts the
share of common French words is 22% at least.

| Signal | AI texts flagged | Human texts flagged | Findings |
| --- | --- | --- | --- |
| CNT001 vague-attribution | 29 | 12 | 113 and 13 |
| STR005 uniform-paragraph-length | 18 | 3 | |
| STA004 high-lexical-variety, at 0.75 | 13 | 1 | |
| FMT002 markdown-residue | 7 | 0 | 40 and 0 |
| LEX002 stock-phrases | 3 | 0 | 3 and 0 |
| STR001 negative-parallelism | 2 | 2 | 2 and 2 |
| LEX001 stock-vocabulary | 0 | 1 | 0 and 1 |
| FMT001 chatbot-boilerplate | 0 | 0 | |

- At least one of STR005, STA004 and FMT002 fires on all 30 AI texts and on 4
  of the 30 human ones.
- The Markdown in the AI texts is real: 16 bold spans, 19 in single
  asterisks such as `*Taenia solium*`, 5 bullet lines. The prompt asked for
  the text of a section.
- Both findings of STR001 in the human texts are `non seulement … mais
  aussi` or `mais également`, used as a plain way to add a second thing.

| Measurement | AI, mean | Human, mean | AI text higher, of pairs measured |
| --- | --- | --- | --- |
| Mean sentence length | 27.2 | 29.7 | 11 of 30 |
| Sentence length variation | 0.41 | 0.44 | 11 of 30 |
| Short sentences | 0.040 | 0.006 | 28 of 30 |
| Paragraph length variation | 0.29 | 0.44 | 3 of 13 |
| Lexical variety | 0.745 | 0.703 | 29 of 30 |
| Hedging words per 1000 words | 5.1 | 3.7 | 19 of 30 |
| Em dashes per 1000 words | 0.04 | 0.00 | 1 of 30 |

### What was decided from it

- **Lexical variety, STA004: 0.75 in French.** The measurement runs lower in
  French: no text of the 60 reaches the English 0.78. At or above 0.74 are 21
  AI texts and 2 human ones; at 0.75, 13 and 1; at 0.76, 4 and 0.
- **Paragraph length, STR005: 0.30, as in English.** Below 0.28 are 14 AI
  texts and 1 human one, below 0.30, 18 and 3, of the 27 and 13 that have six
  paragraphs. A difference of two human texts is no ground for a French
  number.
- **Not set for French: STR002, STR006, FMT003.** No AI text has a sentence
  length variation below 0.30 and one human text has. An even run of six
  sentences is in no AI text and one human text. No text has three em dashes.
- **CNT001: French forms.** A first set of forms modelled on the English ones
  found one in 18 AI texts and 8 human ones. Reading how the AI texts speak
  of work they do not name gave the present set: `la littérature`, `de
  nombreux travaux`, `rapporté dans d'autres`, `bien documenté` and so on.
  One form was dropped because the human texts use it as often: `a été` with
  a participle such as `rapporté` (4 AI texts, 3 human ones). 29 of the 30
  human texts cite by bracketed numbers, which is what suppresses the
  finding in them.
- **LEX001, LEX002, FMT001: French lists, not measured.** They were written
  from what is said of chatbot French and find next to nothing here, as the
  English lists find next to nothing in the English corpus.

### What was seen and not turned into a signal

- **Short sentences.** The share of sentences of seven words or fewer is
  higher in the AI text in 28 of 30 pairs; 3% or more of the sentences are
  short in 19 AI texts and 2 human ones. The human texts here have almost no
  short sentence at all. In most other kinds of writing people use many, so a
  signal on this would flag ordinary prose. It stays a measurement.
- **Words of a careful register.** `enfin` is in 28 AI texts and no human
  one; `malgré ces limites` in 17 and none; `la généralisation des résultats`
  in 13 and none; `en revanche`, `il convient`, `met en évidence`, `est
  cohérent avec` in 9 or 10 and none. Much of this is that every AI text adds
  a paragraph on the limits of the study and a conclusion, which few of these
  articles have, and that the models write a more formal French than these
  authors. A careful human writer uses the same words. Without French human
  text of other kinds there is no telling the two apart, so none of these is
  on a list.

### What the French corpus cannot tell you

- **One field, three journals.** The human texts are Discussions of clinical
  and public-health studies, most from one journal of medicine in Africa.
  Nothing here says how the signals behave on French from other fields, other
  countries or other kinds of text.
- **No other French human writing was measured.** The English thresholds were
  checked against 754 human texts of other genres. The French ones were not
  checked against any.
- **One family of models, with nothing to cite.** As in the English corpus,
  the AI texts are by Claude models that were given a title and an abstract.
  A Discussion compares results with published work, so this weighs even more
  on CNT001 here than in the English Introductions.
- **Not comparable with the English numbers.** The section, the length and
  the writers differ.
- **The language model was not measured.** Scoring the French texts with
  `gemma4:e4b` was started and stopped: it took about two minutes per block
  of 800 words on this computer, which is some four hours for the
  development half. STA001 and STA005 are therefore not set for French.
- **The judge was not tried on French**, and no French PDF was read.

### French CI limits

`thresholds.fr.json`, checked on both French halves:

| Signal | Human texts, at most | AI texts, at least | In `dev/fr` |
| --- | --- | --- | --- |
| CNT001 | 0.55 | 0.70 | 0.40 and 0.97 |
| STR005 | 0.25 | 0.30 | 0.10 and 0.60 |
| STA004 | 0.15 | 0.20 | 0.03 and 0.43 |
| FMT002 | 0.15 | | 0.00 |
| LEX002 | 0.15 | | 0.00 |
| STR001 | 0.20 | | 0.07 |
| LEX001 | 0.20 | | 0.03 |
| FMT001 | 0.05 | | 0.00 |

One text is more than three points. The CNT001 forms and the STA004
threshold were set on `dev/fr`, so the held-out half is their first test.

### Rebuilding the French corpus

The same three steps, with `--language fr` and a working folder of its own:

```bash
.venv/bin/python -I eval/tools/build_corpus.py --language fr select --staging eval/work/fr --pairs 60 --max-fetches 120 --max-megabytes 15
```

```bash
.venv/bin/python -I eval/tools/answer_jobs.py --staging eval/work/fr
```

```bash
.venv/bin/python -I eval/tools/build_corpus.py --language fr finish --staging eval/work/fr --replace
```

What holds for `eval/work/` holds for `eval/work/fr/`: do not open its
`pairs.jsonl`, its `cache/` or its `heldout` job and answer files. On the day
of the build the Europe PMC service took up to a minute per request and
answered some with a server error; `select` keeps what it has fetched, so it
can simply be run again.

## Adding a text by hand

1. Save it as UTF-8 plain text under `texts/` in `dev/` or `heldout/`.
2. Add a line to that folder's `manifest.jsonl`:

   ```json
   {"path": "texts/darwin-origin-ch1.txt", "label": "human", "source": "Darwin 1859, public domain"}
   ```

3. Assign texts to `dev` or `heldout` at random, roughly half each, before
   anyone looks at how the tool scores them.

## What counts as a known origin

- `human`: published before November 2022, or written by someone who can vouch
  for it. Record where it came from in `source`. Prefer public-domain or
  openly licensed texts; do not commit text you have no right to store.
- `ai`: generated for this corpus. Record the model and the prompt in
  `source`. Do not edit the output.

Match the two labels by genre and length. A corpus of human novels against AI
abstracts measures genre, not origin. Include human texts by non-native
English writers: they are where detectors most often go wrong.

## Running

```bash
.venv/bin/aitells eval eval/dev/manifest.jsonl --thresholds eval/thresholds.json
```

Besides the per-signal rates, the output lists the mean of every measurement
(SPEC section 12) for each label. That table is how a threshold gets chosen:
a measurement earns a signal only when its `ai` and `human` means are clearly
apart on `dev/`, and the threshold is then checked once on `heldout/`.

The held-out half is run by the reviewer or by CI, and only aggregate numbers
are shared. See the held-out rule in [AGENTS.md](../AGENTS.md).
