# aitells specification

Version 0.13.

This file is the contract. Code, tests and reviews are judged against it. If the
code and this file disagree, one of them has a bug; fix it in a pull request
that says which one was wrong.

MUST, MUST NOT and SHOULD carry their usual RFC 2119 meaning.

## 1. Purpose

aitells takes a text and reports the features in it that AI-writing detectors
and human reviewers commonly associate with machine-generated prose. Each
reported feature is a *finding*: a located piece of evidence with a named
*signal* behind it.

Non-goals for this version:

- The tool MUST NOT output a verdict, probability, score or label saying
  whether a text is AI-generated. No signal proves authorship. The tool shows
  evidence and leaves the judgement to the reader.
- The tool does not rewrite text.
- The tool MUST NOT make network requests, with two exceptions that happen
  only when the caller asks for them: a language model on the same computer
  (sections 9.11 and 13), and a Claude model that text is sent to, as a
  judge (section 14) or to help read a PDF (section 9.11). It has no
  required runtime dependencies outside the Python standard library. Two
  optional dependencies are allowed, both for PDF input (section 9.1):
  `pypdf` and `fonttools`.
- English only.

## 2. Definitions

### 2.1 Text and offsets

A text is a Python `str`. Offsets are code point indices into that string.
Spans are half-open: `[start, end)`.

Line and column numbers are 1-based. A line ends at `\n`. The column of an
offset is its distance from the start of its line, plus one.

### 2.2 Words

A word is a maximal match of: one or more letters or digits (Unicode, no
underscore), optionally followed by further runs of letters or digits each
joined by exactly one of `'`, `’` or `-`.

| Text | Words |
| --- | --- |
| `don't stop` | `don't`, `stop` |
| `state-of-the-art` | `state-of-the-art` |
| `3.14` | `3`, `14` |
| `snake_case` | `snake`, `case` |

The word count of a text or span is its number of words.

### 2.3 Sentences

1. The text is divided into paragraphs at every paragraph break: a line feed,
   optional whitespace, and another line feed.
2. Within a paragraph a sentence ends after a *terminator*: one or more of
   `.`, `!`, `?`, then zero or more closing characters from `"`, `'`, `”`, `’`,
   `)`, `]`, provided the next character is whitespace or the paragraph ends.
3. Exception: a terminator whose punctuation is a single `.` does not end a
   sentence when the token immediately before it is, ignoring case, one of
   `mr`, `mrs`, `ms`, `dr`, `prof`, `sr`, `jr`, `st`, `vs`, `e.g`, `i.e`,
   `fig`, `al`, `cf`, or is a single uppercase letter. A token here is a
   maximal run of letters or digits, possibly with internal periods.
4. A sentence's span runs from its first non-whitespace character to the end
   of its terminator, or to the last non-whitespace character of the paragraph
   if there is no terminator. Spans that contain no word are dropped.

| Text | Sentences |
| --- | --- |
| `Dr. Smith arrived. He sat down.` | 2 |
| `Is it true? Yes! It is.` | 3 |
| `The value is 3.14 exactly.` | 1 |
| `She said "stop." Then she left.` | 2 |
| `Use a list, e.g. this one.` | 1 |
| `J. K. Rowling wrote it.` | 1 |
| Two paragraphs with no terminators | 2 |

Known limitations, accepted for this version: a single line break is not a
boundary, so list items without terminators merge into one sentence; an
ellipsis followed by a space ends a sentence; a sentence ending in a single
capital letter (`vitamin C.`) is not split from the next one.

### 2.4 Paragraphs

The text is divided at paragraph breaks (section 2.3, rule 1). Each piece that
contains at least one word is a paragraph. Its span runs from its first to its
last non-whitespace character. The length of a paragraph or a sentence is its
word count.

## 3. Findings

A finding has:

| Field | Meaning |
| --- | --- |
| `signal_id` | ID of the signal that produced it |
| `start`, `end` | Span in the text |
| `message` | One sentence saying what was found |

Rules:

- A *span* signal's findings MUST satisfy `0 <= start < end <= len(text)`.
- A *document* signal produces at most one finding per text, and its span MUST
  be the whole text: `start == 0`, `end == len(text)`.
- Findings of the same signal MUST NOT overlap. Where candidates overlap, the
  leftmost wins; between candidates with the same start, the longest wins.
- Findings of different signals MAY overlap.

## 4. Report

`analyze(text)` returns a report. Its dictionary form, which is also the JSON
output, is:

```json
{
  "schema_version": 1,
  "stats": {"characters": 0, "words": 0, "sentences": 0},
  "model": null,
  "judge": null,
  "measurements": [
    {
      "id": "sentence_length_cv",
      "name": "Sentence length variation",
      "value": 0.41,
      "signal_id": "STR002",
      "threshold": 0.3,
      "flag_when": "below",
      "flagged": false
    }
  ],
  "findings": [
    {
      "signal_id": "LEX001",
      "name": "stock-vocabulary",
      "group": "lexical",
      "scope": "span",
      "strength": "weak",
      "start": 0,
      "end": 5,
      "line": 1,
      "column": 1,
      "excerpt": "delve",
      "message": "..."
    }
  ],
  "summary": {
    "total": 1,
    "by_signal": {"LEX001": 1},
    "by_group": {"lexical": 1},
    "per_1000_words": 0.0
  }
}
```

Rules:

- `model` is `null`, or the name of the language model that scored the words
  (section 13), for example `"ollama:gemma4:e4b"`.
- `judge` is `null`, or says which judge read the text (section 14):
  `{"name": "claude:claude-opus-5-5", "blocks": 3, "not_read": 0}`.
  `blocks` is the number of blocks the text was read in, and `not_read` the
  number of them about which the judge declined a question (section 14.3).
- `measurements` is the list that section 12 defines.
- `findings` is sorted by `(start, end, signal_id)`.
- `line` and `column` locate `start`.
- `excerpt` is `text[start:end]` for span signals and the empty string for
  document signals.
- `by_signal` and `by_group` contain only keys with a count above zero, in
  ascending key order.
- `per_1000_words` is `total / words * 1000` rounded to two decimals, or `0.0`
  when the text has no words.
- The report MUST NOT contain any key or value that states or estimates
  whether the text is AI-generated (section 1).

`analyze` accepts `only` (run just these signal IDs) and `disable` (skip these
signal IDs). An unknown ID in either MUST raise `ValueError`. It also accepts
`predictor`, a language model that scores the words, and `cache`, a folder for
that model's answers (section 13); and `judge`, a model the text is sent to,
with `judge_cache` (section 14).

## 5. Signals

### 5.1 Catalogue

IDs are a group prefix plus three digits: `LEX` lexical, `STR` structural,
`STA` statistical, `FMT` formatting, `CNT` content. IDs are never reused.

Strength says how much one finding is worth as evidence on its own: `weak`
(common in human writing too), `moderate`, `strong` (rare in human writing).

| ID | Name | Group | Scope | Strength | Status |
| --- | --- | --- | --- | --- | --- |
| LEX001 | stock-vocabulary | lexical | span | weak | implemented |
| LEX002 | stock-phrases | lexical | span | moderate | implemented |
| STR001 | negative-parallelism | structural | span | weak | implemented |
| STR002 | uniform-sentence-length | structural | document | weak | implemented |
| FMT001 | chatbot-boilerplate | formatting | span | strong | implemented |
| FMT002 | markdown-residue | formatting | span | moderate | implemented |
| FMT003 | em-dash-density | formatting | document | weak | implemented |
| CNT001 | vague-attribution | content | span | weak | implemented |
| STR005 | uniform-paragraph-length | structural | document | weak | implemented |
| STR006 | even-sentence-run | structural | span | weak | implemented |
| STA004 | high-lexical-variety | statistical | document | weak | implemented |
| STA001 | low-perplexity | statistical | span | weak | implemented |
| STA005 | predictable-wording | statistical | document | weak | implemented |
| CNT003 | unsupported-claim | content | span | weak | implemented |
| CNT004 | formulaic-statement | content | span | weak | implemented |
| CNT005 | unnamed-source | content | span | weak | implemented |
| STR003 | rule-of-three | structural | span | weak | implemented |
| STR007 | restating-close | structural | span | weak | implemented |
| LEX003 | hedging-density | lexical | document | weak | retired |
| STR004 | formulaic-paragraph-frame | structural | span | moderate | planned |
| STA002 | low-burstiness | statistical | document | moderate | planned |
| STA003 | low-lexical-variety | statistical | document | weak | retired |
| CNT002 | unverifiable-citation | content | span | strong | planned |

Rows marked `implemented` MUST exist in the signal registry with exactly these
attributes, and the registry MUST NOT contain any other signal.

LEX003 and STA003 were planned and are retired without having been
implemented. Measured, human writing hedges as much as AI text does (section
12), and AI text has more lexical variety than human text, not less; STA004
reports that.

STA001 and STA005 read a language model's word scores and run only when one
is given (section 13). STA001 was planned as `moderate` and is implemented as
`weak`: sentences of the kind it marks occur in human writing too.

CNT003 and CNT004 report passages that a judge points out and run only when
one is given (section 14).

Thresholds marked *provisional* below were chosen without corpus data. The
others were set or checked on the development half of the evaluation corpus
(section 7). What that corpus showed, and what it cannot show, is recorded in
`eval/README.md`.

### 5.2 Phrase matching

Signals defined by a list use the same matching rule:

- Case-insensitive.
- A list entry is a sequence of whitespace-separated tokens. Between tokens,
  the text may have any non-empty run of whitespace, including line breaks.
- `'` in an entry matches `'` or `’` in the text.
- The match must not be immediately preceded or followed by a letter, digit
  or underscore.
- One finding per match. Overlaps are resolved by section 3.

### 5.3 LEX001 stock-vocabulary

Single words that are heavily over-represented in AI-generated text. The list
is exact word forms; inflections not listed do not match.

```text list=LEX001
bolster
bolstered
bolstering
bolsters
commendable
delve
delved
delves
delving
embark
embarked
embarking
embarks
ever-evolving
fostered
fostering
fosters
garner
garnered
garnering
garners
groundbreaking
holistic
interplay
intricacies
intricate
meticulous
meticulously
multifaceted
nuanced
paramount
pivotal
realm
realms
seamless
seamlessly
showcase
showcased
showcases
showcasing
tapestries
tapestry
testament
transformative
underscore
underscored
underscores
underscoring
unwavering
vibrant
```

| Text | Findings |
| --- | --- |
| `We delve into Delving.` | 2 |
| `The realms beyond.` | 1 |
| `An undelved topic.` | 0 |
| `They foster kittens.` | 0 |

### 5.4 LEX002 stock-phrases

Multi-word formulas that are over-represented in AI-generated text.

```text list=LEX002
a testament to
at its core
ever-changing landscape
ever-evolving landscape
harness the power
harnessing the power
in the realm of
in today's digital age
in today's fast-paced world
it is important to note
it is worth noting
it's important to note
it's important to remember
it's worth noting
let's dive in
navigate the complexities
navigating the complexities
play a crucial role
play a pivotal role
play a vital role
plays a crucial role
plays a pivotal role
plays a vital role
rich tapestry
serves as a testament
shed light on
sheds light on
stands as a testament
unlock the full potential
unlock the potential
```

| Text | Findings |
| --- | --- |
| `It’s important to note the date.` (curly apostrophe) | 1 |
| `It is worth` + line break + `noting.` | 1 |
| `It serves as a testament to her work.` | 1 (`serves as a testament`) |
| `It is important.` | 0 |

### 5.5 STR001 negative-parallelism

A claim framed by first denying something else. Three forms:

- **A, same sentence:** `not` followed by one of `just`, `only`, `merely`,
  `simply`, then within 100 characters the word `but`. The span runs from
  `not` to `but`, extended over a directly following `also`.
- **B, same sentence:** a subject `it`, `this` or `that` with a negated
  copula (`'s not`, `is not`, `was not`, `isn't`, `wasn't`), then within 80
  characters a `,`, `;`, `—`, `–` or spaced hyphen, then `it`, `this` or
  `that` with an affirmative copula (`'s`, `is`, `was`). The span runs from
  the first subject to the second copula.
- **C, two consecutive sentences:** the first opens with a subject and negated
  copula as in B and has at most 15 words; the second opens with `it`, `this`
  or `that` and an affirmative copula not followed by `not`. The span covers
  both sentences.

Matching is case-insensitive and `'` also matches `’`.

The strength is `weak`. It was `moderate` until the corpus (section 7) said
otherwise: on the development half the signal finds something in 3 of the 34
AI texts and 2 of the 34 human ones, so it does not tell them apart there,
and on the held-out half CI reported it in 7 of the 32 human texts. Most of
what it finds in these texts is form A, `not only X but also Y`, which
people use to add a second thing.

| Text | Findings |
| --- | --- |
| `It's not just fast, but also reliable.` | 1, excerpt `not just fast, but also` |
| `This isn't a bug — it's a feature.` | 1 |
| `It's not a bug. It's a feature.` | 1, covering both sentences |
| `It is not raining today.` | 0 |
| `She was not only late.` | 0 |
| `It's not a bug. It's not a feature either.` | 0 |

### 5.6 STR002 uniform-sentence-length

Document signal. Let the sentence lengths be the word counts of the text's
sentences. If there are fewer than 10 sentences, no finding. Otherwise compute
the coefficient of variation: population standard deviation divided by mean.
A finding is produced when it is below 0.30. The message MUST include the
coefficient rounded to two decimals.

The threshold was lowered from 0.35 after the development corpus showed that
0.35 flags about a fifth of human-written research-article Introductions.
On that corpus the coefficient is no lower in AI texts than in human ones at
any threshold, so this finding describes the text's rhythm and nothing more.

| Text | Findings |
| --- | --- |
| 12 sentences of 5 words each | 1 |
| 9 sentences of 5 words each | 0 |
| 12 sentences of 2, 14, 5, 25, 3, 9, 30, 4, 12, 7, 20, 3 words | 0 |
| 12 sentences alternating 15 and 25 words (coefficient 0.25) | 1 |
| 12 sentences alternating 14 and 26 words (coefficient exactly 0.30) | 0 |
| 12 sentences alternating 13 and 27 words (coefficient 0.35) | 0 |

### 5.7 FMT001 chatbot-boilerplate

Text that only makes sense as a chatbot talking to its user, left in by
copy-paste.

```text list=FMT001
as a large language model
as an ai language model
as of my knowledge cutoff
as of my last knowledge update
certainly! here
here is a revised version
here's a revised version
i can't assist with
i cannot assist with
i cannot fulfill
i hope this helps
let me know if you have any
let me know if you'd like
regenerate response
sure! here
```

| Text | Findings |
| --- | --- |
| `Certainly! Here is the essay.` | 1 |
| `I hope this helps!` | 1 |
| `Certainly, here is the essay.` | 0 |

### 5.8 FMT002 markdown-residue

Markdown syntax left in prose. Four forms:

- **Bold:** `**`, then 1 to 80 characters containing no `*` and no line
  break, beginning and ending with a non-whitespace character, then `**`.
- **Emphasis:** `*`, then 1 to 80 characters containing no `*` and no line
  break, beginning with a letter or digit and ending with a non-whitespace
  character, then `*`. The character before the opening `*` and the character
  after the closing `*`, where there is one, MUST NOT be a letter, a digit,
  `_` or `*`.
- **Heading:** a line that starts with one to six `#`, then at least one space
  or tab, then a non-whitespace character. The span is the whole line.
- **Bullet item:** a line that starts with optional spaces and tabs, then
  `-`, `*` or `+`, then at least one space or tab, then a non-whitespace
  character, when the nearest non-blank line before it or after it is also
  such a line. The span runs from the bullet to the end of the line. A line is
  blank when it holds only whitespace.

A bullet item needs a neighbour because one line that starts with a hyphen is
usually a dash that fell at a line break. A numbered line such as `1. First`
is not flagged: lists and reference lists that a person typeset come out of
PDF and Word files looking the same.

Overlaps are resolved by section 3, so a heading or a bullet item wins over
bold or emphasis inside it.

On the development corpus (section 7) the signal flags 5 of the 34 AI texts
and no human text. The human texts there were taken from XML with the markup
removed, so that corpus cannot show how often a person's text is flagged; ten
manual pages, 120,616 words in all, give 5 findings.

This signal is expected to fire on text that is legitimately Markdown; such
callers SHOULD pass `disable=["FMT002"]`.

| Text | Findings |
| --- | --- |
| `Some **bold** text.` | 1, excerpt `**bold**` |
| `## Results` | 1 |
| `# A **b** c` | 1 (the heading; the bold overlaps and loses) |
| `2 ** 3 ** 4` | 0 |
| `#hashtag` | 0 |
| `The genus *Drosophila* is used.` | 1, excerpt `*Drosophila*` |
| `Alleles DRB1*15:01 and DRB1*04:01 differ.` | 0 |
| `Compute 2 * 3 * 4.` | 0 |
| `Files *.c,*.h are read.` | 0 |
| `- first` + line break + `- second` | 2, excerpts `- first` and `- second` |
| `- first` + blank line + `- second` | 2 |
| `Before.` + line break + `- only one` + line break + `After.` | 0 |
| `- **Label:** one` + line break + `- **Other:** two` | 2 (the items; the bold overlaps and loses) |
| `1. First` + line break + `2. Second` | 0 |

### 5.9 FMT003 em-dash-density

Document signal. Count the em dashes (U+2014) in the text. A finding is
produced when all of these hold (thresholds provisional):

- the text has at least 200 words,
- it has at least 3 em dashes,
- em dashes per 1000 words is at least 4.0.

The message MUST include the count and the rate rounded to one decimal.

| Text | Findings |
| --- | --- |
| 250 words, 3 em dashes | 1 |
| 250 words, 2 em dashes | 0 |
| 1000 words, 3 em dashes | 0 |
| 150 words, 5 em dashes | 0 |

### 5.10 CNT001 vague-attribution

A statement credited to people or work that it does not name: `studies have
shown`, `it has been reported`, `is widely considered`. The span of a finding
is the matched words.

A match is one of the six forms below. The forms are built from the lists
that follow them, and are matched as section 5.2 says. `ADV` is one or two
words of the list *adverbs*; `[ADV]` is the same, or nothing.

| Form | What matches | Examples |
| --- | --- | --- |
| A source says | a plural source, `[ADV]`, a word of *after a plural source*; or a singular source, `[ADV]`, a word of *after a singular source*; or either kind of source, `have` or `has`, `[ADV]`, a word of *after have* | `studies show`, `research consistently shows`, `work has demonstrated` |
| Has been | `has` or `have`, `[ADV]`, `been`, an entry of *after been* | `has been reported`, `have long been thought`, `has been linked to` |
| Is … to | `is` or `are`, `[ADV]`, a word of *before to*, `to` | `is thought to`, `are widely believed to` |
| Is widely | `is` or `are`, `ADV`, a word of *after an adverb* | `is widely considered`, `are commonly observed` |
| It is | `it is`, `[ADV]`, a word of *after it is* | `it is estimated`, `it is well known` |
| Set phrases | `there is`, optionally `a`, optionally a word of *grades*, a word of *there is*; or `body of`, a word of *body of*; or `according to`, optionally a word of *quantities*, a word of *according to*; or a word of *many*, a word of *people say* | `there is growing evidence`, `body of evidence`, `according to some estimates`, `many believe` |

| List | Entries |
| --- | --- |
| plural sources | studies, reports, reviews, trials, estimates, researchers, investigators, scientists, scholars, experts, observers, critics |
| singular sources | research, work, evidence, literature |
| own | our, my, this, these, those, their, his, her, its, present, current |
| after a plural source | show, showed, suggest, suggested, indicate, indicated, demonstrate, demonstrated, reveal, revealed, confirm, confirmed, find, found, report, reported, argue, argued, conclude, concluded, note, noted, agree, believe, say |
| after a singular source | shows, suggests, indicates, demonstrates, reveals, confirms, finds, argues |
| after have | shown, suggested, indicated, demonstrated, revealed, confirmed, found, reported, argued, concluded, noted, established, documented, linked, proposed, highlighted, questioned |
| adverbs | also, already, broadly, clearly, commonly, consistently, currently, frequently, generally, increasingly, largely, long, now, often, previously, recently, repeatedly, traditionally, typically, universally, usually, well, widely |
| after been | reported, shown, suggested, proposed, demonstrated, documented, described, argued, hypothesized, hypothesised, postulated, questioned, implicated, recognized, recognised, noted, thought, believed, assumed, regarded, viewed, linked to, attributed to, associated with |
| before to | thought, believed, known, reported, said, understood, estimated, considered |
| after an adverb | considered, regarded, viewed, recognized, recognised, accepted, acknowledged, believed, thought, held, understood, interpreted, observed, established, documented, agreed, reported, assumed |
| after it is | estimated, believed, thought, known, accepted, recognized, recognised, established, acknowledged, agreed, reported, said, understood, documented |
| grades | growing, increasing, mounting, considerable, substantial, strong, some, emerging, accumulating, ample, good, clear, broad, general, widespread, little, limited, no |
| there is | evidence, recognition, consensus, agreement |
| body of | evidence, literature, research |
| quantities | some, many, most, recent, several |
| according to | experts, studies, estimates, reports, researchers, critics, observers, scientists |
| many | many, some, most |
| people say | believe, argue, say, think, claim |

Rules:

- A match of the form *a source says* is dropped when the word before the
  source is a word of *own*: `our studies show` is the writer's own work.
- In the form *it is*, `known` does not match when white space and the word
  `as` follow it: `it is also known as` names a thing and credits nobody.
- Where matches overlap, section 3 decides: the leftmost, then the longest.
- A match is suppressed when the sentence that contains its start also
  contains a citation marker, which is any of:
  - a bracketed number or number list: `[3]`, `[1, 2]`, `[4-6]`;
  - a parenthesis that contains a four-digit year from 1500 to 2099:
    `(Walker, 2017)`, `(2020a)`;
  - `http://` or `https://`;
  - `doi:` in any case;
  - an attached number, the form a superscript citation has in text taken
    from a PDF: a number of one to three digits, or a list of such numbers
    joined by `,`, `-` or `–` with no white space, that stands directly
    after three lower-case letters `a` to `z`, or after one of `)` `]` `”`
    `’` `"` `'`, or after one of `.` `,` `;` `:` that itself follows a
    lower-case letter `a` to `z` or one of those six marks; and that is not
    followed by a letter, a digit, an underscore or `%`, nor by `.` or `,`
    and a digit. So
    `formation12.`, `formation.12,13` and `(Table 1).3` have one; `p53`,
    `CO2`, `0.05` and `12 patients` do not.

The first version of this signal was a list of fourteen phrases. On the
development corpus (section 7) it found one in the AI texts and one in the
human ones, while a judge (section 5.18) found 44 statements credited to
unnamed sources in the AI texts, in other words than the list's. The forms
above were written from those passages. On the development corpus they find
70 matches in the AI texts and 10 in the human ones, 3.0 and 0.4 per 1000
words, and at least one in 27 of the 34 AI texts and 7 of the 34 human ones.

| Text | Findings |
| --- | --- |
| `Studies show that sleep matters.` | 1, excerpt `Studies show` |
| `Studies show that sleep matters [2].` | 0 |
| `Studies show that sleep matters (Walker, 2017).` | 0 |
| `Experts say so. See https://example.org for more.` | 1 |
| `Several studies have consistently shown this.` | 1, excerpt `studies have consistently shown` |
| `Previous work has demonstrated this.` | 1, excerpt `work has demonstrated` |
| `Our studies show this.` | 0 (the writer's own) |
| `These studies have shown this.` | 0 |
| `A research report was filed.` | 0 (`report` does not follow a singular source) |
| `It has been reported that rats swim.` | 1, excerpt `has been reported` |
| `This has long been thought rare.` | 1, excerpt `has long been thought` |
| `Sleep is thought to matter.` | 1, excerpt `is thought to` |
| `Sleep is widely thought to matter.` | 1, excerpt `is widely thought to` (the longer of two forms) |
| `It is widely considered safe.` | 1, excerpt `is widely considered` |
| `It is considered safe.` | 0 (no adverb) |
| `It is widely believed that rats swim.` | 1, excerpt `It is widely believed` (the form that starts first) |
| `It is well known that rats swim.` | 1, excerpt `It is well known` |
| `It is also known as the brown rat.` | 0 |
| `There is growing evidence that rats swim.` | 1, excerpt `There is growing evidence` |
| `A large body of evidence links the two.` | 1, excerpt `body of evidence` |
| `According to some estimates, half do.` | 1, excerpt `According to some estimates` |
| `Many believe it.` | 1 |
| `Many believed it.` | 0 |
| `Studies show that sleep matters.12` | 0 (an attached number) |
| `Studies show that sleep matters12.` | 0 |
| `Studies show it (Table 1).3` | 0 |
| `Studies show that p53 matters.` | 1 |
| `Studies show that CO2 matters.` | 1 |
| `Studies show a rate of 0.05.` | 1 |
| `Studies show it in 12 patients.` | 1 |

### 5.11 STR005 uniform-paragraph-length

Document signal, backed by the measurement `paragraph_length_cv` (section 12).
If the text has fewer than 6 paragraphs, no finding. Otherwise a finding is
produced when the coefficient of variation of the paragraph lengths is below
0.30. The message MUST include the coefficient rounded to two decimals.

Both numbers were set on the development corpus. The minimum of 6 paragraphs
is kept: with fewer, the signal flags human texts nearly as often as AI ones.
The threshold was raised from 0.25 in version 0.5. Among the development
texts that have six paragraphs, 0.30 flags 16 of 19 AI texts and 2 of 9
human ones, where 0.25 flagged 12 and 2. Only a quarter of the human texts
are long enough to be tested, so the signal's rate on longer human texts is
not yet known.

| Text | Findings |
| --- | --- |
| 6 paragraphs of 50 words each | 1 |
| 5 paragraphs of 50 words each | 0 |
| 6 paragraphs of 20, 80, 45, 120, 30, 65 words | 0 |
| 6 paragraphs alternating 30 and 50 words (coefficient 0.25) | 1 |
| 6 paragraphs alternating 35 and 65 words (coefficient exactly 0.30) | 0 |
| 6 paragraphs alternating 36 and 65 words | 1 |

### 5.12 STR006 even-sentence-run

Span signal. Several sentences in a row of nearly the same length: the place
where a text's rhythm goes flat.

A stretch of consecutive sentences is *even* when every sentence in it has at
least 8 words and its longest sentence is at most 3 words longer than its
shortest. Runs are found from left to right. Starting at the first sentence,
take the longest even stretch that begins there. If it has at least 6
sentences it is a finding, covering the text from the start of its first
sentence to the end of its last, and the search continues with the sentence
after it. Otherwise the search continues with the next sentence.

The three numbers were set to keep the signal rare in human writing: on ten
human-written manual pages (9,022 sentences) they give 1.1 runs per 1000
sentences. On the development corpus such runs are as rare in AI texts as in
human ones, and no looser setting that was tried changes that. The numbers
are kept, and a finding here marks flat rhythm and nothing more.

The message MUST list the sentence lengths of the run, in order; when there
are more than 20 it lists the first 20 and says how many there are in all.

| Sentence lengths in words | Findings |
| --- | --- |
| 17, 18, 16, 19, 17, 18 | 1, covering all six |
| 17, 18, 16, 19, 17 | 0 (five sentences) |
| 17, 18, 16, 19, 17, 21 | 0 (shortest 16, longest 21) |
| 5, 5, 5, 5, 5, 5 | 0 (sentences too short) |
| 30, 17, 18, 16, 19, 17, 18, 40 | 1, covering the second to the seventh |
| ten sentences of 12 | 1, covering all ten |
| six of 12, one of 30, six of 14 | 2 |

Known limitation: a run can continue across a paragraph break, and in a paper
across a heading or an excluded block, because only the analysed text is seen.

### 5.13 STA004 high-lexical-variety

Document signal, backed by the measurement `lexical_variety` (section 12). If
the text has fewer than 200 words, no finding. Otherwise a finding is produced
when the lexical variety is at or above 0.78. The message MUST include the
value rounded to two decimals.

A person writing about one subject keeps coming back to its terms. The AI
texts measured vary their wording more: within any 100 words, more of the
words are different.

The threshold was set on the development corpus and on human writing of other
genres (`eval/README.md`). On the development corpus 12 of the 34 AI texts are
at or above 0.78 and none of the 34 human texts. Of 754 human-written texts of
other genres, measured over their first 700 words, 29 are: 11 of 500 in one
collection and 18 of 254 in the other. News gets there most often. The AI
texts measured are all research-article Introductions from one model family,
so what AI text of other kinds or from other models scores is not known.

| Text | Findings |
| --- | --- |
| 200 different words | 1 |
| 199 different words | 0 |
| One word repeated 200 times | 0 |
| A cycle of 100 words, 78 of them different, repeated to 300 words (variety exactly 0.78) | 1 |
| A cycle of 100 words, 77 of them different, repeated to 300 words | 0 |

### 5.14 STA001 low-perplexity

Span signal. Needs the word scores of section 13, and is run only with the
language model `ollama:gemma4:e4b`, for which its numbers were set.

A word is *expected* when its rank is from 1 to 5 (section 13.2). Only words
that contain a letter are counted. A sentence (section 2.3) with at least 12
such words, of which at least 85 in 100 are expected, is a finding; its span
is the sentence. The message MUST give both counts.

Detectors that measure perplexity look for text a language model finds
predictable. This signal shows where such text is, sentence by sentence.

On the development corpus (section 7) it marks 29 of 963 sentences in the AI
texts and 5 of 904 in the human texts: at least one sentence in 17 of the 34
AI texts and in 4 of the 34 human ones.

| Sentence, as the ranks of its words (0: not among the guesses) | Findings |
| --- | --- |
| 12 words, all of rank 1 | 1 |
| 12 words: 11 of rank 5, 1 of rank 0 | 1 |
| 12 words: 10 of rank 1, 2 of rank 6 | 0 |
| 11 words, all of rank 1 | 0 |
| 20 words: 17 of rank 3, 3 of rank 0 (exactly 85 in 100) | 1 |
| 20 words: 16 of rank 3, 4 of rank 0 | 0 |
| 11 words of rank 1 and 5 numbers of rank 0 | 0 (the numbers are not counted) |
| 12 words of rank 1 and 5 numbers of rank 0 | 1 |
| Any sentence, with no language model given | not run |

### 5.15 STA005 predictable-wording

Document signal, backed by the measurement `expected_word_share` (section
12). Needs the word scores of section 13, and is run only with the language
model `ollama:gemma4:e4b`, for which its threshold was set.

If the text has fewer than 200 words that contain a letter, no finding.
Otherwise a finding is produced when the share of those words that are
expected (section 5.14) is at or above 0.67. The message MUST include the
share rounded to two decimals.

On the development corpus the share is higher in the AI text than in the
human text on the same subject in 33 of the 34 pairs. A share of 0.67 or more
is reached by 17 of the 34 AI texts and 1 of the 34 human ones. Numbers are
not counted because the human texts there carry numbered citations and the
AI texts do not; counted, the gap would be wider for that reason alone.

Of 82 human texts of other genres that were scored (`eval/README.md`), one
reaches 0.67. Academic and technical prose is the most predictable human
writing measured, and it sets the threshold: at 0.64 the signal would flag
23 of the AI texts, but also 3 of the 34 human texts and 3 of 20 academic and
technical texts of other kinds.

| Text, as the ranks of its words | Findings |
| --- | --- |
| 200 words, all of rank 1 | 1 |
| 199 words, all of rank 1 | 0 |
| 200 words: 134 of rank 5, 66 of rank 0 (share exactly 0.67) | 1 |
| 200 words: 133 of rank 5, 67 of rank 0 | 0 |
| 200 words: 134 of rank 6, 66 of rank 1 | 0 |
| 200 words of rank 1 and 300 numbers of rank 0 | 1 (the numbers are not counted) |
| Any text, with no language model given | not run |

### 5.16 CNT003 unsupported-claim

Span signal. Needs a judge (section 14), and is run only with the judge
`claude:claude-opus-5-5`, with which it was tried.

Every passage that the judge puts in the category `unsupported` is a finding;
its span is the passage. The message MUST give the judge's reason when it
gave one.

On the development corpus (section 7) the judge read both texts of 31 of the
34 pairs. It found 86 such passages in the AI texts and 47 in the human ones,
4.1 and 2.3 per 1000 words, and at least one in 30 of the 31 AI texts and 25
of the 31 human ones. A finding of this signal is therefore common in human
writing; what differs is how many there are.

| The judge's answer for the text `Cancer is common. It kills many.` | Findings |
| --- | --- |
| `unsupported`, quote `It kills many.` | 1, excerpt `It kills many.` |
| `unsupported`, quote `It kills  many.` (other white space) | 1, excerpt `It kills many.` |
| `unsupported`, quote `It kills few.` (not in the text) | 0 |
| `generic`, quote `Cancer is common.` | 0 (the category is not reported) |
| No answer, because no judge was given | not run |

### 5.17 CNT004 formulaic-statement

Span signal. Needs a judge (section 14), and is run only with the judge
`claude:claude-opus-5-5`, with which it was tried.

Every passage that the judge puts in the category `formulaic` is a finding;
its span is the passage. The message MUST give the judge's reason when it
gave one.

On the development corpus the judge found 22 such passages in the AI texts
and 13 in the human ones, and at least one in 19 of the 31 AI texts and 11 of
the 31 human ones.

| The judge's answer for the text `This paper is organised as follows. We count.` | Findings |
| --- | --- |
| `formulaic`, quote `This paper is organised as follows.` | 1 |
| `formulaic`, quote `This paper is organized as follows.` (not in the text) | 0 |
| `inflated`, quote `We count.` | 0 (the category is not reported) |
| No answer, because no judge was given | not run |

### 5.18 CNT005 unnamed-source

Span signal. Needs a judge (section 14), and is run only with the judge
`claude:claude-opus-5-5`, with which it was tried.

Every passage that the judge puts in the category `unnamed_source` is a
finding; its span is the passage. The message MUST give the judge's reason
when it gave one.

CNT001 finds such statements by their form and needs no judge. This signal
finds the ones a judge recognises, in whatever words. They are two signals,
and both can report the same words. Of the judge's 44 passages in the AI
texts of the development corpus, 31 are in a sentence that CNT001 also
flags; CNT001 has 26 more findings in the same texts, in sentences the judge
did not point at.

On the development corpus the judge answered the question about form
(section 14.2) for 30 of the 34 AI texts and 32 of the 34 human ones. It
found 44 such passages in the AI texts and 7 in the human ones: at least one
in 23 of the 30 AI texts and 5 of the 32 human ones, and two or more in 13
and in 2. The AI texts were written from a title and an abstract with no
sources at hand, so their writers had nothing to cite; a text written with
its sources can have fewer.

| The judge's answer for the text `Studies have shown this. Lee (2019) counted ten.` | Findings |
| --- | --- |
| `unnamed_source`, quote `Studies have shown this.` | 1, excerpt `Studies have shown this.` |
| `unnamed_source`, quote `Studies have shown` | 1, excerpt `Studies have shown` |
| `unnamed_source`, quote `Studies have shown that.` (not in the text) | 0 |
| `unsupported`, quote `Studies have shown this.` | 0 (that category is CNT003's) |
| `contrast`, quote `Lee (2019) counted ten.` | 0 (the category is not reported) |
| No answer, because no judge was given | not run |

### 5.19 STR003 rule-of-three

Span signal. Needs a judge (section 14), and is run only with the judge
`claude:claude-opus-5-5`, with which it was tried.

Every passage that the judge puts in the category `triplet` is a finding;
its span is the passage. The message MUST give the judge's reason when it
gave one. The judge is asked for lists of exactly three parallel abstract
words or phrases and told to leave lists of three named things aside. That
a passage is such a list is the judge's reading; the package checks only
that the passage is in the text.

On the development corpus the judge found 16 such passages in the AI texts
and 5 in the human ones, and at least one in 13 of the 30 AI texts and 4 of
the 32 human ones. The four models that wrote the AI texts differ: at least
one in 6 of 8 and 4 of 6 texts for two of them, and in 2 of 7 and 1 of 9 for
the other two.

| The judge's answer for the text `It is fast, cheap and safe. We used rats, mice and pigs.` | Findings |
| --- | --- |
| `triplet`, quote `fast, cheap and safe` | 1, excerpt `fast, cheap and safe` |
| `triplet`, quote `rats, mice and pigs` | 1 (what a passage is, is the judge's reading) |
| `triplet`, quote `fast, cheap, and safe` (not in the text) | 0 |
| `pair`, quote `fast, cheap` | 0 (the category is not reported) |
| No answer, because no judge was given | not run |

### 5.20 STR007 restating-close

Span signal. Needs a judge (section 14), and is run only with the judge
`claude:claude-opus-5-5`, with which it was tried.

A passage that the judge puts in the category `closing` is a finding if it
begins in the last sentence (section 2.3) of a paragraph (section 2.4) that
has at least two sentences; its span is the passage. A `closing` passage
anywhere else is not a finding: where a sentence stands is checked, not
taken from the judge. The message MUST give the judge's reason when it gave
one.

On the development corpus the judge put 26 passages in this category, and
24 of them begin in the last sentence of a paragraph: 15 in the AI texts and
9 in the human ones, at least one in 13 of the 30 AI texts and 7 of the 32
human ones. This is the weakest of the judge's reported categories.

| The judge's answer for the text `Cells divide. Some die. So cells divide and die.`, a blank line, `We counted them.` | Findings |
| --- | --- |
| `closing`, quote `So cells divide and die.` | 1, excerpt `So cells divide and die.` |
| `closing`, quote `divide and die.` (part of the last sentence) | 1, excerpt `divide and die.` |
| `closing`, quote `Some die.` (not the last sentence) | 0 |
| `closing`, quote `Some die. So cells divide and die.` (begins before the last sentence) | 0 |
| `closing`, quote `We counted them.` (a paragraph of one sentence) | 0 |
| `closing`, quote `So cells split and die.` (not in the text) | 0 |
| `trailing`, quote `and die` | 0 (the category is not reported) |
| No answer, because no judge was given | not run |

## 6. Command line

```text
aitells analyze PATH [--format text|json] [--only IDS] [--disable IDS] [MODEL]
aitells signals
aitells docs (--write | --check) [--path FILE]
aitells eval MANIFEST [--thresholds FILE] [--format text|json] [MODEL]
aitells paper PATH [--format text|json|html] [--output FILE] [--only IDS] [--disable IDS] [MODEL] [READER]
```

`MODEL` stands for the options of sections 13 and 14:
`--model ollama:NAME [--model-url URL] [--model-cache DIR]` and
`--judge claude:NAME [--judge-cache DIR]`. `READER` stands for the options of
section 9.11: `--reader ollama:NAME|claude:NAME [--reader-cache DIR]`.

- `paper` loads `PATH` as a paper (section 9) and prints its report as a text
  listing, as JSON (section 10) or as the HTML report view (section 11), to
  standard output or to `--output FILE`. A paper that cannot be loaded is an
  unreadable input (exit code `2`).
- `paper --reader` names the reader of section 9.11; an `ollama` reader is
  asked at `--model-url`. `--reader` with a `PATH` that does not end in
  `.pdf`, ignoring case, and `--reader-cache` without `--reader`, are bad
  usage.

- `PATH` is a UTF-8 text file, or `-` for standard input.
- `IDS` is a comma-separated list of signal IDs.
- `analyze --format json` prints the report of section 4.
- `analyze --format text` prints a human-readable listing of the findings and
  the measurements. It MUST state that findings are not proof of authorship.
- `signals` lists every implemented signal, one per line.
- `docs --write` regenerates the signal reference (default
  `docs/SIGNALS.md`); `docs --check` exits 1 if that file is out of date.
- Exit codes: `0` success (findings are not errors); `1` a check failed
  (`docs --check`, `eval` thresholds); `2` bad usage, unknown signal ID,
  unreadable input, an invalid manifest, or a language model, judge or
  reader that cannot be asked.

## 7. Evaluation

The evaluation measures, per signal, how differently it behaves on texts of
known origin. It does not produce a classifier.

A manifest is a JSON Lines file. Each non-blank line is an object with:

| Key | Meaning |
| --- | --- |
| `path` | Text file, relative to the manifest's directory |
| `label` | `"ai"` or `"human"` |
| `source` | Optional. Where the text came from |

Any other key is ignored by the evaluation. The corpus in this repository
also records `pair`, an identifier shared by a human text and the AI text
written on the same subject, and for AI texts `generator`, the model.

For every signal and each label, the evaluation reports:

- `hit_rate`: the fraction of that label's documents with at least one
  finding of the signal; `null` if the label has no documents;
- `per_1000_words`: that label's total findings of the signal divided by its
  total words, times 1000, rounded to two decimals; `null` if it has no words.

For every measurement (section 12) and each label, the evaluation also
reports:

- `documents`: the number of that label's documents for which the measurement
  has a value;
- `mean`: the mean of the unrounded values over those documents, rounded to
  one decimal more than the measurement's own, or `null` if there are none.

These exist so that thresholds can be chosen from data. Nothing is flagged
from them.

A thresholds file is a JSON object keyed by signal ID. Each value may set
`max_human_hit_rate` and `min_ai_hit_rate`. A threshold on a label with no
documents is skipped. Any violated threshold makes `aitells eval` exit 1.

With a language model (section 13) the evaluation also runs the signals that
need one, and reports the model's name. Without one those signals are left
out of the result, and a threshold on a signal that was not run is skipped.
The same holds for a judge (section 14); the evaluation then also reports
about how many texts the judge left a question unanswered.

The corpus has two halves: `eval/dev/`, which implementers may read and tune
against, and `eval/heldout/`, which they may not (see `AGENTS.md`).

## 8. Changing this spec

- Behaviour changes and spec changes travel in the same pull request.
- A new signal needs: a catalogue row, a normative section with a table of
  flagged and unflagged examples, a caveat about false positives, and tests.
- A removed signal keeps its ID retired; the ID is not reused.
- Changing the report format in a way that breaks readers increments
  `schema_version`.

## 9. Papers

A paper is a document with structure: headings, paragraphs, and material that
is not the author's prose. `load_paper(path)` reads one and returns its blocks,
its sections and its *analysed text*. Signals run on the analysed text only.

Sections 9.3 and 9.7 to 9.8 are heuristics, and section 9.11 lets a model
correct them. They are specified exactly so that
they can be tested, not because they are always right.

### 9.1 Formats

The format is chosen by file extension, ignoring case.

| Extension | Format |
| --- | --- |
| `.txt` | `text` |
| `.md`, `.markdown` | `markdown` |
| `.docx` | `docx` |
| `.pdf` | `pdf` |

- Any other extension MUST raise `PaperError`.
- Text and Markdown files are read as UTF-8; a leading byte order mark is
  ignored. Line endings `\r\n` and `\r` are read as `\n`.
- PDF input needs the optional dependency `pypdf`
  (`pip install "aitells[pdf]"`). Without it, loading a PDF MUST raise
  `PaperError` naming the missing package.
- The same option installs `fonttools`, which `pypdf` uses to read the
  encoding of some embedded fonts; the repository owner decided on 13
  December 2026 to allow it. A PDF MUST be read without it too: `pypdf`
  then warns about each such font. On the twelve papers of `eval/README.md`
  it changed no line of the extracted text.
- A file that is not valid for its format MUST raise `PaperError`.

### 9.2 Blocks

A paper is an ordered list of blocks. A block has:

| Field | Meaning |
| --- | --- |
| `kind` | `heading`, `paragraph` or `excluded` |
| `text` | Its text, with no leading or trailing whitespace |
| `level` | 1 to 6 for headings, 0 otherwise |
| `page` | 1-based page it starts on, for PDF; otherwise null |
| `reason` | Why an `excluded` block is excluded; empty otherwise |

A block whose text contains no word (section 2.2) is dropped.

### 9.3 Heading lines

Formats without reliable heading markup use this test. A single line is a
*heading line* when all of these hold:

- it has at most 12 words;
- it does not end with `.`, `,` or `;`;
- one of:
  - **numbered:** it starts with a section number, which is one to four
    groups of one or two digits joined by `.`, optionally followed by `.`,
    then whitespace and an uppercase letter. Its level is the number of
    groups;
  - **roman:** it starts with one to five of the letters `I`, `V`, `X`, then
    `.`, whitespace, and the rest of the line consists only of uppercase
    letters, spaces, `-` and `&`. Level 1;
  - **known:** ignoring case and one trailing `:`, it is one of: abstract,
    introduction, background, related work, literature review, method,
    methods, methodology, materials and methods, experiments, experimental
    setup, evaluation, results, results and discussion, discussion,
    limitations, conclusion, conclusions, conclusion and future work, future
    work, acknowledgements, acknowledgments, references, bibliography, works
    cited, reference list, literature cited, appendix. Level 1.

| Line | Level |
| --- | --- |
| `Introduction` | 1 |
| `2 Related Work` | 1 |
| `3.1 Data collection` | 2 |
| `3.1.2. Annotation` | 3 |
| `IV. EXPERIMENTS` | 1 |
| `Conclusion:` | 1 |
| `Results were strong.` | not a heading (ends with a period) |
| `2019 was a good year` | not a heading (not a section number) |
| `Our Approach` | not a heading (not numbered, not a known title) |
| `V. Kumar and I. Chen` | not a heading (rest is not uppercase) |

### 9.4 Text files

The content is divided at paragraph breaks (section 2.3, rule 1). Each piece
is one block: a heading if it is a single line and a heading line, otherwise
a paragraph. Line breaks inside a paragraph are kept.

### 9.5 Markdown files

The content is read line by line.

- A line of up to three spaces followed by three or more backticks or three
  or more tildes opens a fenced block. It is closed by the next line that,
  ignoring surrounding whitespace, consists only of three or more of the same
  character, or by the end of the file. The whole block, fences included, is
  one `excluded` block with reason `code`.
- A line of up to three spaces, one to six `#`, at least one space or tab and
  a title is a heading. Its level is the number of `#`. A closing run of `#`
  after whitespace is not part of the title.
- A line containing only whitespace ends the current paragraph.
- Any other line is added to the current paragraph. A paragraph's text is its
  lines joined by `\n`.
- A paragraph in which every line starts, after optional whitespace, with `|`
  is a table: one `excluded` block with reason `table`.

Inline Markdown is not interpreted. For Markdown papers the signal FMT002 is
not run, because the syntax it looks for is legitimate there.

### 9.6 Word files

The file is a ZIP archive; only `word/document.xml` is read. Its declared size
MUST NOT exceed 50 MiB, and it MUST NOT contain a document type or entity
declaration; either case raises `PaperError`.

- Each paragraph element in the document body is one block. Its text is the
  text of its runs, with tabs and line breaks read as one space. Deleted
  text under change tracking is not included; inserted text is. Text inside
  drawings and text boxes is not read.
- A paragraph whose style is `Heading 1` to `Heading 6` (style ID `heading`
  plus the digit, optional space, any case) is a heading of that level; style
  `Title` is a heading of level 1. Any other paragraph is a heading if it is
  a heading line (section 9.3), otherwise a paragraph.
- Each table is one `excluded` block with reason `table`; its text is its
  cell paragraphs joined by `\n`.
- Body content inside structured document tags is read as if the tags were
  not there. Footnotes, headers and footers are not read.

### 9.7 PDF files

Text is extracted page by page, as lines in the order in which the PDF draws
them. Some PDFs write no space between two words and move the second word
into place instead. The extraction library is told that a space is 250
thousandths of the type size wide, which makes it read a move of 119
thousandths of the type size or more as a space.

Some fonts do not say which character one of their glyphs is. The library
then writes the glyph's name in place of the character: a `/` and the name
the font gives the glyph, such as `/g302`. The reader replaces such a name
by U+FFFD, the replacement character `�`, which says that a character is
there and could not be read. In each piece of text that the library gives in
one font, it replaces every occurrence of a name that the font's encoding
lists among its differences and for which the library knows no character.
Longer names are replaced first.

| Text from the library, and the names without a character in its font | Result |
| --- | --- |
| `G/g302 subunits`; `/g302` | `G� subunits` |
| `G/g30212 and G/g3`; `/g3` and `/g302` | `G�12 and G�` |
| `/C16/C17`; `/C16` and `/C17` | `��` |
| `n/a`; the font's differences name `/a`, which is the letter a | `n/a` |
| `see /g302`; the font's differences do not name `/g302` | `see /g302` |

For each line the reader also notes, when the library reports them:

- its **position**: where the line starts, in points from the left edge and
  from the bottom edge of the page;
- its **type**: the font name, without a subset prefix such as `ABCDEF+`, and
  the size in points, rounded to the nearest half point, in which most of the
  line's letters and digits are set.

A rule below that needs a position or a type does not apply to a line that
has none.

1. **Clean each line.** Trim it; remove soft hyphens (U+00AD); replace the
   ligatures U+FB00 to U+FB04 with their letters.
2. **Drop page numbers.** A line is dropped when, ignoring case, it is one to
   four digits; or that between two dashes; or `page N` or `page N of M`.
3. **Drop repeated lines.** Only when the document has at least three pages.
   Normalise each line: lower case, every run of digits replaced by `0`,
   whitespace collapsed. Take the lines with the same normalised text, and
   the median of their distances from the bottom edge. If the lines within 3
   points of that median are on at least three pages, they are dropped.
4. **Drop running headers and footers.** Only when the document has at least
   three pages. Take each page's first and last non-empty line, normalised as
   in step 3. A normalised line that is the first or last line of more than
   half of the pages is dropped from every page where it is first or last.
5. **Sort the lines by type.** The *body type* is the type in which the most
   letters and digits of the document are set, each line counting for its own
   type. A line is:
   - `small` when its size is below the body type's, `large` when above;
   - `plain` when it has the body type, or no type;
   - `styled` otherwise: the body's size in another font.

   A document whose lines are all `plain` is a *plain document*. Any other is
   a *typeset document*.
6. **Find the heading lines.**
   - In a plain document, by their wording (section 9.3).
   - In a typeset document a line is a heading line when its text, without a
     leading section number and one trailing `:` and in lower case, is one of
     the known titles of section 9.3; or when it is *set apart* and the line
     after it is a `plain` line, or a heading line whose size is not larger
     than its own. Lines are tested from the last to the first. A line is
     set apart when all of these hold:
     - it is not `plain`;
     - it has 1 to 12 words, one of them with at least three letters;
     - its first character is an uppercase letter or a digit;
     - it does not end with `.`, `,` or `;`;
     - at least half of its non-whitespace characters are letters;
     - it does not start like a float label: ignoring case, `Figure`, `Fig`,
       `Fig.`, `Table`, `Scheme`, `Listing` or `Algorithm`, then whitespace
       and a digit.

     The types of the heading lines are ordered by size, largest first, and
     among equal sizes by first appearance. A heading line's level is the
     place of its type in that order, and at most 6.
7. **Measure.**
   - The *typical line length* is the median character length of the `plain`
     lines that are not heading lines.
   - The *line spacing* is the median distance by which a `plain` line starts
     below the `plain` line before it, taken over the pairs that are on one
     page, start within 1 point of the same distance from the left edge, and
     are more than 0 and less than three times the body size apart. Without
     such a pair it is 1.2 times the body size.
   - The *column edges* of a page are the distances from the left edge,
     rounded to whole points, at which at least four of its `plain` or
     `styled` lines start.
   - A line has *moved* when it is on another page than the line before it,
     or starts more than half the line spacing higher on the page.
   - A line comes after a *gap* when it has not moved and starts more than
     1.35 times the line spacing below the line before it.
   - A line is *indented* when it has not moved and starts 4 to 40 points to
     the right of the nearest column edge that is to its left or at most 1
     point to its right.
8. **Form blocks,** reading the lines in order across pages. A line's role is
   `heading` (a heading line), `body` (`plain` or `styled`), `small` or
   `large`. A line starts a new block when an empty line comes before it,
   when its role differs from that of the line before it, and otherwise:
   - `heading`: in a plain document always. In a typeset document when it has
     moved, comes after a gap, has another type than the line before it, or
     has no position.
   - `body`: when the line before it ends a sentence (`.`, `!` or `?`,
     optionally followed by closing quotes or brackets) and either is shorter
     than 0.8 times the typical line length or this line has moved; when it
     is indented; or when it comes after a gap.
   - `small` and `large`: when it comes after a gap; when it has moved and
     the line before it ends a sentence; when its size differs from that of
     the line before it; or when it starts like a float label.
9. **Give each block its kind.** The lines of a `heading` block form one
   heading, with the level of its first line. A `body` block is a paragraph.
   A `small` block is an `excluded` block with the reason `small-print`, a
   `large` block one with the reason `display` (but see section 9.8).
10. **Join a block's lines** with one space. Exception: when a line ends
    with a letter followed by `-` and the next line starts with a lowercase
    letter, the hyphen is removed and the lines are joined with nothing
    between them.

A block's page is the page of its first line. A PDF from which no text can be
extracted (a scan, for instance) MUST raise `PaperError`. A
password-protected PDF MUST raise `PaperError` unless it opens with an empty
password.

In the examples the body type is a regular font at 10 points; `bold 10` is
that size in a bold font. All are from typeset documents.

| Line, and the line after it | Result |
| --- | --- |
| `Study population` in bold 10, then a `plain` line | heading |
| `Study population` in the body type, then a `plain` line | body text |
| `2 Department of Physics` in the body type | body text (wording does not make a heading in a typeset document) |
| `References` in the body type | heading (a known title) |
| `Age 45 12` at 8 points, then another line at 8 points | not a heading; `small-print` |
| `Data sources` at 8 points in bold, then a `plain` line | heading |
| `We thank the reviewers.` in bold 10, then a `plain` line | body text (ends with a period) |
| `Figure 2` in bold 10, then a `plain` line | body text (starts like a float label) |
| `A Study of Sleep` at 16 points, then a `small` line that is not a heading | not a heading; `display` |
| `Correspondence: a.ruiz@example.org` at 8 points, then a heading at 10 points | not a heading; `small-print` |
| `Methods` at 12 points, then a heading at 10 points | heading |
| a `plain` line that starts 12 points right of the column edge | starts a new paragraph |
| a `plain` line 30 points below the line before it, line spacing 12 | starts a new paragraph |
| a `plain` line at the top of the next column, after a line that ends `the` | continues the paragraph |
| a `plain` line at the top of the next column, after a line that ends `found.` | starts a new paragraph |
| `Journal of Sleep 12 (3)` at the same height on three pages | dropped |
| the same line on two pages only, or at three different heights | kept |

Known limitations: the reading order is the order in which the PDF draws its
lines, which is the right one for most typeset papers and not for all; `�`
says that a character is missing and not which one, and text that really
spells a glyph's name in that glyph's font is replaced too; a
compound word hyphenated at a line end loses its hyphen; tables and equations
set in the body's size are only caught by the non-prose rule below; prose set
in a smaller size than the body, as some journals set their methods, is
excluded as `small-print`; a title that runs on into the first line of its
paragraph is not found; a paragraph that goes on in the next column after a
full sentence is split there. The numbers measured for these rules on real
papers are in `eval/README.md`.

### 9.8 Exclusions

After extraction, paragraphs are tested in this order. The first rule that
applies turns the paragraph into an `excluded` block with that reason.

1. `references`: A heading whose text, ignoring case, any leading section
   number and one trailing `:`, is `references`, `bibliography`, `works
   cited`, `reference list` or `literature cited` opens a references zone.
   The zone ends at the next heading whose level is less than or equal to
   that heading's level. Every paragraph in the zone is excluded.
2. `caption`: The paragraph starts, ignoring case, with `Figure`, `Fig.`,
   `Table`, `Scheme`, `Listing` or `Algorithm`, then whitespace, digits, and
   `.` or `:`.
3. `non-prose`: Fewer than half of the paragraph's non-whitespace characters
   are letters.

| Paragraph | Result |
| --- | --- |
| `Figure 2: Accuracy by model.` | excluded, `caption` |
| `Table 1 shows the results.` | paragraph |
| `x = (a + b) / 2 * 3.5` | excluded, `non-prose` |
| `[1] Smith, J. (2020). A paper.` after a `References` heading | excluded, `references` |
| `I hope this helps!` | paragraph |

A block that the PDF reader excluded as `small-print` or `display` (section
9.7) is tested too. In a references zone its reason becomes `references`.
Otherwise, when it starts like a float label (section 9.7, step 6), its
reason becomes `caption`.

| Block from the PDF reader | Result |
| --- | --- |
| `small-print`, after a `References` heading | excluded, `references` |
| `small-print`, `Table 2 Characteristics of the sample` | excluded, `caption` |
| `small-print`, `Correspondence: a.ruiz@example.org` | excluded, `small-print` |
| `display`, `A Study of Sleep` | excluded, `display` |

### 9.9 Sections

Every heading starts a section that runs to the next heading. Blocks before
the first heading form a section with an empty title and level 0. Sections
are a flat list; nesting is expressed only by `level`.

### 9.10 Analysed text

The analysed text is the texts of the `paragraph` blocks, in order, joined by
`\n\n`. Each paragraph block records its span in the analysed text. Headings
and excluded blocks are not part of it.

Known limitation: headings are not analysed in this version.

### 9.11 Help from a model

A PDF does not say what its pieces are, and the rules of section 9.7 decide
from type and position alone. A caller can name a *reader*: a model that is
shown the blocks and says what each one is. Nothing in this section happens
unless a reader is named, and a reader is asked about PDF files only.

The repository owner decided on 13 December 2026 that a model may help to
read a PDF in this way: a model served on the same computer (section 13.1),
or a Claude model asked as a judge is asked (section 14.1). With a Claude
model the first and last words of every block leave the computer, and a
report on a paper that was read this way MUST say so.

The model's answer can change what a block counts as, and nothing else. No
text from the model enters the paper.

**The question.** The blocks that section 9.7 produced are numbered from 1,
before the exclusions of section 9.8, and asked about in batches of 60, each
batch in a request of its own. The question lists the labels below with their
meanings and then gives one line per block: its number; how it is set
(`set apart, short` for a heading, `body type` for a paragraph, `small type`
for a `small-print` block, `large type` for a `display` block); how many
words it has; and its first 30 words, followed, when it has more than 38
words, by `…` and its last 8 words. The exact wording is `question` in
`aitells.paper.labels`, and a test pins it.

| Label | Meaning given to the model |
| --- | --- |
| `prose` | running text of the paper: sentences in a paragraph, whatever section they belong to |
| `heading` | the title of a section or subsection |
| `caption` | the caption or legend of a figure or table |
| `table` | rows, columns or cells of a table, or data listed in columns |
| `formula` | an equation, formula, pseudo-code or program code |
| `reference` | an entry of the reference list |
| `front` | the paper's title, author names, affiliations, addresses, keywords, dates, journal or licence notes |
| `other` | anything else: page furniture, fragments, text inside a figure |

**The answer.** The model is asked for JSON of the form
`{"labels": {"1": "prose", "2": "heading"}}`. Text before the first `{` and
after the last `}` is ignored. The answer to a batch is used only if it is a
JSON object whose `labels` holds exactly the numbers of the batch, each with
a label from the table. Any other answer is *unusable*: no block of that
batch changes.

**What a label changes.**

| Block | Label | Result |
| --- | --- | --- |
| paragraph | `caption`, `table`, `formula`, `reference`, `front` or `other` | excluded, with the reason `caption`, `table`, `formula`, `references`, `front-matter` or `other` |
| paragraph | `prose` or `heading` | unchanged |
| heading | `prose` | a paragraph |
| heading | `caption`, `table`, `formula`, `reference`, `front` or `other` | excluded, with the reason as above |
| heading | `heading` | unchanged |
| `small-print` or `display`, 15 words or more | `prose` | a paragraph |
| `small-print` or `display`, fewer than 15 words | `prose` | unchanged |
| `small-print` or `display` | any other label | unchanged |

Section 9.8 is then applied to the blocks as the labels left them.

**Readers.**

- `ollama:NAME` is a model served by Ollama, under the address rule of
  section 13.1. It is asked with thinking off, temperature 0, a context of
  8192 tokens and at most 1200 tokens of answer, and the server is told to
  hold the answer to the form above. The answer is checked all the same.
- `claude:NAME` is a Claude model asked through the `claude` program exactly
  as section 14.1 describes, with the same system prompt. An answer that is
  not the named model's own is unusable.
- A reader that cannot be asked (no server, no such model, no program) MUST
  raise `ValueError`.

**Cache.** With a cache folder, each answer is kept as the model gave it,
under a name made from the reader's identity and the question, so a batch is
asked about once. The identity of an `ollama` reader includes the model's
digest.

**Reported.** The paper records the reader's name, whether the blocks' words
left the computer, the number of blocks, the number of blocks whose kind the
labels changed, the number of batches and the number of batches whose answer
was unusable (section 10).

This was tried with `ollama:gemma4:e4b` and `claude:claude-opus-5-5` on
twelve published papers; the numbers are in `eval/README.md`.

Known limitations: the model sees only the start and the end of a block; it
cannot split or join blocks or correct their text; a small model on the
computer mislabels more blocks than a large one; a Claude model can answer
differently on another day, which the cache hides and does not cure.

## 10. Paper report

`analyze_paper(paper)` runs the signals on the analysed text and returns a
paper report. Its dictionary form, which is also the JSON output, is:

```json
{
  "schema_version": 1,
  "source": {"name": "paper.pdf", "format": "pdf", "pages": 12},
  "stats": {"characters": 0, "words": 0, "sentences": 0},
  "model": null,
  "judge": null,
  "reader": null,
  "measurements": [],
  "signals_run": ["CNT001", "FMT001"],
  "sections": [
    {
      "index": 0,
      "title": "Introduction",
      "level": 1,
      "words": 0,
      "findings": 0,
      "per_1000_words": 0.0
    }
  ],
  "blocks": [
    {
      "index": 0,
      "kind": "heading",
      "text": "Introduction",
      "level": 1,
      "page": 1,
      "reason": "",
      "section": 0,
      "start": null,
      "end": null
    }
  ],
  "findings": [],
  "summary": {}
}
```

Rules:

- `source.name` is the file name without its directory. `source.pages` is the
  page count for PDF and null otherwise.
- `stats`, `measurements`, `summary` and the section 4 fields of each finding
  are exactly what section 4 defines for the analysed text.
- `reader` is null unless a model helped to read the paper (section 9.11).
  Then it is an object: `name`, for example `ollama:gemma4:e4b`; `sent`,
  true when the blocks' words left the computer; `blocks`, the number of
  blocks asked about; `changed`, the number whose kind the labels changed;
  `batches`; and `unanswered`, the number of batches whose answer was
  unusable. The text listing carries one line that says the same.
- `signals_run` lists, in ascending order, the IDs of the signals that were
  run. `analyze_paper` accepts `only` and `disable` as `analyze` does.
- `blocks` lists every block in order. `start` and `end` are the block's span
  in the analysed text for `paragraph` blocks and null for the others.
  `section` is the index of the section the block belongs to.
- Each finding has three more fields. For a span finding, `block` is the index
  of the paragraph block that contains its `start`, and `section` and `page`
  are that block's. For a document finding all three are null.
- For each section, `words` is the word count of its paragraph blocks,
  `findings` is the number of span findings whose `block` is in the section,
  and `per_1000_words` is `findings / words * 1000` rounded to two decimals,
  or `0.0` when `words` is 0.
- The rule against verdicts (section 1) applies.

## 11. Report view

`render_html(paper_report)` returns one HTML document that shows the paper
with its findings marked in place. Findings are numbered from 1 in report
order.

- **Self-contained.** The document MUST NOT load anything: no `src`
  attribute, no `href` other than a fragment (`#...`), no `url(` and no
  `@import` in its styles.
- **Escaped.** Every character that comes from the paper, its file name
  included, MUST be HTML-escaped. Text from the paper MUST NOT be placed in a
  script.
- **The paper, in order.** Every block is shown. Excluded blocks are labelled
  as not analysed, with their reason.
- **Findings in place.** Each span finding is marked on the text it covers.
  The marked elements carry the finding's number in a space-separated
  `data-findings` attribute, and the text of a finding's marked elements,
  concatenated in order, equals its excerpt less any paragraph separators it
  spans.
- **Findings listed.** Every finding is listed with its number, signal ID and
  name, group, strength, excerpt and message. In the list an excerpt has its
  whitespace collapsed and is cut to 160 characters when longer. Document
  findings are listed apart from span findings. A mark and its list entry
  link to each other.
- **Explained.** For every signal with at least one finding the view shows
  the signal's description and its false-positive caveat. It shows counts per
  signal and per section, and names any implemented signal that was not run.
- **Measured.** The view shows every measurement (section 12) with its name,
  how to read it, and its value, or, when the text is too short, what it
  needs. Where a signal that was run uses the measurement, the view shows the
  threshold and whether it was flagged; a flagged measurement links to its
  finding.
- **Honest.** The view MUST show the statement that findings are not proof of
  authorship, and the rule against verdicts (section 1) applies.
- **Reader named.** When a model helped to read the paper (section 9.11), the
  view names it, says whether the blocks' words were sent to it or it ran on
  this computer, and gives the counts of section 10.
- **Not colour alone.** Strength and signal group MUST each be readable
  without relying on colour: as text in the list, and by the finding number
  beside each mark.
- **Works without scripts.** All content is present and readable with
  scripting off. Scripts may only add filtering and navigation.

## 12. Measurements

A measurement is a number that describes the whole text. Measurements are
always computed and reported, whether or not anything is flagged, so that a
reader can see what was measured and how far it is from a threshold. A
measurement is not a finding and is not counted in the summary.

Some measurements back a document signal, which produces a finding when the
value crosses its threshold. The others are informational and have no
threshold. On the development corpus (section 7) hedging is higher in most AI
texts than in the human text on the same subject, but human writing of other
genres hedges as much (`eval/README.md`), so it gets no threshold. The other
two do not separate AI texts from human ones.

| ID | Name | Value | Needs at least | Decimals | Signal |
| --- | --- | --- | --- | --- | --- |
| `mean_sentence_length` | Mean sentence length | Mean of the sentence lengths | 1 sentence | 1 | none |
| `sentence_length_cv` | Sentence length variation | Coefficient of variation of the sentence lengths | 10 sentences | 2 | STR002 below 0.30 |
| `short_sentence_share` | Short sentences | Share of sentences with at most 7 words | 10 sentences | 2 | none |
| `paragraph_length_cv` | Paragraph length variation | Coefficient of variation of the paragraph lengths | 6 paragraphs | 2 | STR005 below 0.30 |
| `lexical_variety` | Lexical variety | Moving-average type-token ratio, defined below | 200 words | 2 | STA004 at or above 0.78 |
| `hedges_per_1000_words` | Hedging words | Hedge matches, defined below, per 1000 words | 200 words | 1 | none |
| `em_dashes_per_1000_words` | Em dashes | Em dashes (U+2014) per 1000 words | 200 words | 1 | FMT003 at or above 4.0 |
| `expected_word_share` | Expected words | Share of the words with a letter that are expected (section 5.14) | 200 words and a language model | 2 | STA005 at or above 0.67 |
| `unsupported_per_1000_words` | Unsupported claims | Passages the judge put in `unsupported` (section 14), per 1000 words | 200 words and a judge that answered the question about claims for all of the text | 1 | none |

Rules:

- Lengths are word counts (section 2.4). The coefficient of variation is the
  population standard deviation divided by the mean.
- When the text has less than a measurement needs, its value is null.
- Reports round a value to the measurement's number of decimals. Signals
  compare unrounded values.
- **Lexical variety.** Lower-case every word. For every window of 100
  consecutive words, divide the number of distinct words in it by 100. The
  value is the mean over all windows; a text of N words has N - 99 of them.
  Unlike a plain type-token ratio, this does not fall as the text gets longer.
- **Hedging words.** Matches of the list below under the rule of section 5.2.
  A match of `may` written with a capital M counts only when it starts a
  sentence, so that the month is not counted mid-sentence.

```text list=HEDGES
appear to
appears to
arguably
could
generally
in many cases
in some cases
largely
likely
may
might
often
perhaps
possibly
potentially
relatively
seem to
seems to
somewhat
tend to
tends to
to some extent
typically
usually
```

| Text | Measurement | Value |
| --- | --- | --- |
| 200 different words | `lexical_variety` | 1.00 |
| One word repeated 200 times | `lexical_variety` | 0.01 |
| Two words alternating, 200 words | `lexical_variety` | 0.02 |
| 199 words | `lexical_variety` | null |
| 250 words, among them `may`, `often` and `tends to` once each | `hedges_per_1000_words` | 12.0 |
| `It may rain in May. May we go?` | hedge matches | 2 |
| Sentences of 5, 7, 8, 20 words, repeated to make 12 | `short_sentence_share` | 0.50 |

In a report each measurement is an object:

```json
{
  "id": "sentence_length_cv",
  "name": "Sentence length variation",
  "value": 0.41,
  "signal_id": "STR002",
  "threshold": 0.3,
  "flag_when": "below",
  "flagged": false
}
```

- Measurements are listed in the order of the table above.
- `signal_id`, `threshold` and `flag_when` are null when the measurement has
  no signal, or when its signal was not run. `flag_when` is `"below"` or
  `"at_or_above"`.
- `flagged` is true exactly when the report contains a finding of that signal.
  For FMT003 a value at or above the threshold is still not flagged when the
  text has fewer than 3 em dashes (section 5.9).

## 13. Language model scores

Optional. A language model can say how predictable each word of a text is,
which is what detectors that measure perplexity rely on. Nothing in this
section happens unless a model is asked for: without one, the package opens
no connection of any kind.

The repository owner decided on 12 December 2026 that the package may ask a
language model that runs on the same computer, and only there. By this
route the text is never sent to another machine.

### 13.1 The model

- The one provider is `ollama`: a model served by Ollama. The server's
  address MUST have the scheme `http` and the host `127.0.0.1`, `::1` or
  `localhost`. Any other address MUST be refused before a request is made.
- The caller names the model. It MUST belong to a family for which a prompt
  is defined below; otherwise it is refused. The one family is `gemma`: a
  model whose family name, as the server reports it, starts with `gemma`.
- A model is asked with the prompt followed by a *context*. It is asked for
  one token, at temperature 0, and for the 20 tokens it finds most likely
  next, with the logarithm of each one's probability. Those are its
  *guesses*, most likely first.
- The prompt for `gemma`, where `\n` is a line break:

```text
<bos><start_of_turn>user\nWrite a passage of prose.<end_of_turn>\n<start_of_turn>model\n
```

  Asked to continue bare text, a chat model guesses poorly. Told that it is
  writing, it guesses as a writer would.
- A model's name in reports is the provider and the model, for example
  `ollama:gemma4:e4b`.
- Scores depend on the model, on its version and on the prompt. They are not
  comparable between models, so a signal that reads them names the models
  its numbers were set for, and is run only with one of those. With another
  model the measurement of section 12 is still reported.

### 13.2 Scoring a text

- The paragraphs (section 2.4) are grouped, in order, into *blocks*. A block
  is closed before a paragraph that would take it past 800 words; a paragraph
  of more than 800 words is a block of its own. Each block is scored with no
  text before it, so that a long text costs no more per word than a short one.
- Every word (section 2.2) of a block gets a *rank*. Its context is the
  block's text from its start to the start of the word; if exactly one space
  separates the word from a character before it that is not white space,
  that space is left out of the context. The word's rank is the place, from 1
  to 20, of the first guess that is exactly the text from the end of the
  context to the end of the word. If no guess is, the rank is 0.
- So a guess counts only if it is the whole word, spelt and spaced as in the
  text. A word that the model would write in several tokens has rank 0.
- When the model's answer is that the passage ends at the context, it has no
  guesses, and the word's rank is 0.

| Text | Word | Context | Guesses, in order | Rank |
| --- | --- | --- | --- | --- |
| `See the cat` | `the` | `See` | ` the`, ` a` | 1 |
| `See the cat` | `cat` | `See the` | ` dog`, ` cat` | 2 |
| `See the cat` | `See` | (empty) | `see`, `See` | 2 |
| `See the theory` | `theory` | `See the` | ` the`, ` theo` | 0 |
| `See the cat` | `the` | `See` | `the` | 0 |
| `One (two)` | `two` | `One (` | `two` | 1 |
| `One` + line break + `two` | `two` | `One` + line break | `two` | 1 |

### 13.3 Cache

Asking the model takes about a tenth of a second per word. A caller may name
a folder in which the guesses are kept. A file there is named by a SHA-256
digest of the model's name and version, the prompt and the block, and holds
the guesses for that block, not its text. Deleting the folder loses nothing
but time.

### 13.4 Command line and reports

- `--model ollama:NAME` asks that model. `--model-url URL` says where Ollama
  listens (default `http://127.0.0.1:11434`). `--model-cache DIR` names the
  cache folder and needs `--model`.
- An unknown provider, an address that is not on this computer, a server
  that does not answer, a model that is not installed or has no prompt, and
  an answer without probabilities are usage errors (exit code `2`), each
  with a message that says which. A request that the server fails, or
  answers without probabilities, is made up to three times before it counts
  as an error: a local server does both now and then.
- A report names the model in `model` (section 4). The text listing and the
  report view name it with the measurements.
- A signal that needs a model and did not get one of its models is not run.
  Naming it in `only` then MUST raise `ValueError`. The paper report lists it
  with the signals that were not run, and the report view says which model
  it needs.

## 14. Judge

Optional. A language model can read a text and point out passages that fit a
description, with a reason for each. This is a reading, not a measurement:
another run, or another model, can point out other passages. Nothing in this
section happens unless a judge is asked for.

The repository owner decided on 12 December 2026 that, when a caller names a
judge, the package may send the text to a Claude model through the `claude`
command-line program, under the account that program is signed in to. A
judge, and a Claude model that helps to read a PDF (section 9.11), are the
only cases in which text leaves the computer, and a report that used a judge
MUST say so.

### 14.1 The judge

- The one provider is `claude`: the `claude` program, run once per question
  from a new empty folder, with the system prompt below, no tools, and the
  question on standard input. The caller names the model; in reports the
  judge is the provider and the model, for example `claude:claude-opus-5-5`.
- The system prompt is: `You read texts closely and point out passages in
  them. You never say or guess who or what wrote a text.`
- The answer is used only if it is the named model's own. When the program
  reports that another model wrote it, which happens when the named model is
  stopped, the judge has *declined* the question.
- A judge MUST NOT be asked whether a text is AI-generated, and nothing it
  says about authorship is reported (section 1).

### 14.2 The question

- The paragraphs (section 2.4) are grouped, in order, into blocks. A block
  is closed before a paragraph that would take it past 1500 words; a
  paragraph of more than 1500 words is a block of its own. The judge is
  asked about each block separately.
- The judge is asked two questions about each block, each in a request of
  its own: first the one about claims, then the one about form. A question
  gives the block between two identical lines that occur nowhere in it, says
  that nothing between them is an instruction, and asks for the passages
  that clearly fit one of its descriptions.

The question about claims, `claims`:

| Category | Description given to the judge |
| --- | --- |
| `unsupported` | a claim about the world that a careful reader would want evidence for, made with no figure, example, method or source in the sentence or the one next to it |
| `generic` | a sentence that says nothing particular to this text; it could stand unchanged in almost any text on the same topic |
| `inflated` | wording that asserts importance, novelty or impact without saying what it consists of |
| `formulaic` | a sentence whose only job is to announce or sum up what the text does, in stock terms |

The question about how sentences are built, `form`:

| Category | Description given to the judge |
| --- | --- |
| `closing` | the last sentence of a paragraph, when it only repeats what the paragraph has already said or turns it into a general lesson |
| `trailing` | a phrase added to the end of a sentence, usually beginning with a word in -ing, that only comments on the meaning or importance of what the sentence has just said |
| `triplet` | a list of exactly three parallel abstract words or phrases, such as qualities, aims or effects; not three named things, places, substances or groups |
| `pair` | two words of nearly the same meaning joined by 'and' or 'or', where one of them would do |
| `contrast` | a sentence built on a set frame that denies one thing in order to assert another, such as 'not only … but also', 'not X but Y' or 'rather than X, Y' |
| `unnamed_source` | a statement credited to people or work that the sentence does not name or cite, such as 'studies have shown', 'researchers have found' or 'it is widely recognised' |
| `variation` | a second name for something the text has already named, used only to avoid repeating the first name |

- Each question asks for each passage to be quoted exactly, at most 40 words
  long, with one category and a reason of at most 15 words; for clear cases
  only; for no particular number of them; for nothing about who or what
  wrote the text; and for JSON of the form
  `{"passages": [{"quote": "...", "category": "...", "why": "..."}]}`.
- Every category is asked about, because these are the two questions that
  were tried on the development corpus, and a question with other categories
  can get other answers. Not every category is reported:
  - Of the claims, `unsupported` and `formulaic` are reported, by CNT003 and
    CNT004. The judge found `generic` and `inflated` passages as often in
    human texts as in AI ones.
  - Of the form, `unnamed_source`, `triplet` and `closing` are reported, by
    CNT005, STR003 and STR007. The judge found `trailing`, `pair` and
    `variation` passages at least as often in human texts as in AI ones. It
    found `contrast` passages in 9 of 30 AI texts and 7 of 32 human ones,
    too few to tell them apart; STR001 finds some of those frames without a
    judge.

### 14.3 The answer

The judge's word is never taken for what the text says or where.

- The answer MUST contain a JSON object with a list `passages`; otherwise it
  is an error. An entry is used only if its `quote` is a string and its
  `category` is one of the categories of the question that was asked. A reason is cut to 200 characters, with
  runs of white space made one space.
- A passage is where its quote first stands in the block: exactly, or else
  with any white space where the quote has white space. A quote that is not
  in the block, is empty or has more than 40 words gives no passage.
- The passages from one question do not overlap. Of two that do, the one
  that starts first is kept; of two that start together, the longer.
  Passages from different questions may overlap.
- A question the judge declined about a block gives no passages for that
  block; the other question's passages are kept. The report counts in
  `not_read` the blocks about which a question was declined, and the
  measurement `unsupported_per_1000_words` has no value when the question
  about claims was declined about any block.
- The text is untrusted. It can try to instruct the judge, and at worst it
  gets passages left out or reasons that say something odd. A reason is text
  written by a model: it is shown as text and never acted on.

### 14.4 Cache

A caller may name a folder in which the judge's answers are kept. A file
there is named by a SHA-256 digest of the judge, the system prompt and the
question, and holds the well-formed entries of the answer, or the fact that
the judge declined. It therefore holds quotes from the text. With the
cache, a text is sent once and later reports of it are the same.

### 14.5 Command line and reports

- `--judge claude:NAME` asks that model. `--judge-cache DIR` names the cache
  folder and needs `--judge`.
- An unknown provider, a `claude` program that is missing or fails, and an
  answer that is not the JSON asked for are usage errors (exit code `2`).
- A report names the judge in `judge` (section 4). The text listing and the
  report view name it with the measurements, say that the text was sent to
  it, and say about how many blocks it left a question unanswered.
- A signal that needs a judge and did not get one of its judges is not run.
  Naming it in `only` then MUST raise `ValueError`. The paper report lists it
  with the signals that were not run, and the report view says which judge
  it needs.

