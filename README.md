# assay

[![check](https://github.com/phanindrasai27/assay/actions/workflows/check.yml/badge.svg)](https://github.com/phanindrasai27/assay/actions/workflows/check.yml)

An eval metric that ships with the evidence it measures what it claims.

Every metric here comes with cases known to be right, cases known to be wrong, and cases that
are wrong in a way the metric says it cannot see. One command reports the score. Another runs
the metric against those cases and reports whether it still measures what it says. A checker
fails when a metric in the package has no such proof, so the rule is structural rather than a
convention someone promised to keep.

## Install

```sh
python3 -m pip install 'git+https://github.com/phanindrasai27/assay'
assay check
```

That is the whole thing. The cases, the claim sets, the examples and the labelled set ship inside
the package, so the proofs run from any directory with no clone: `assay check` prints the eight
metrics and their numbers, and exits 0.

Two lines at the end are named gaps in an installed package, and they say so rather than failing:
the command ids run this repository's tests and examples, which a wheel does not carry, and the
claim set is reported as not read rather than read by a second implementation of the family's
format. Every metric's own proof runs. To have the claim set read by the family's own reader,
install that too:

```sh
python3 -m pip install 'git+https://github.com/phanindrasai27/basis'
```

The command ids resolve only from a checkout, because that is where the commands they name live.
For work on this repository:

```sh
git clone https://github.com/phanindrasai27/basis
git clone https://github.com/phanindrasai27/assay && cd assay
python3 -m pip install -e . && python3 -m pip install -e ../basis
```

The two checkouts sit side by side because the command ids declare their own setup as
`pip install -e ../basis`: a family repository expects its siblings, and the declaration is what
the ids are checked against.

```sh
assay score --cases examples/rag/cases.jsonl     # what the metric says about an answer
assay prove --metric support                     # what the metric's own assay showed
assay check                                      # every metric shipped here is proved
```

## The two commands

`assay score` reads a JSONL case file: a question, an answer, and the sources the answer was
given. It prints the score, and for anything it could not trace, the specific and the source it
looked in.

```
$ assay score --cases examples/rag/cases.jsonl

  refund-1                     1 of 1 specific(s) traceable   pass
  refund-2                     3 of 3 specific(s) traceable   pass
  refund-3                     0 of 1 specific(s) traceable   FAIL
      $5,000                             number     not in 1

  3 cases: 2 pass, 1 fail, 0 not applicable
  exit 1: 1 case(s) carry a specific their cited source does not contain
```

`assay prove` runs the metric's own assay: the known-right set, the known-wrong set, the
declared blind spot, and two null graders that have to fail. It writes a `basis/2` claim set and
reads it with the family's reader.

```
$ assay prove --metric support

  known right      12 cases     0 flagged   false alarms
  known wrong      12 cases    12 flagged   detections, 12 at the injected specific
  declared miss     6 cases     0 flagged   wrong in a way this metric says it cannot see
  control: flag every specific     12 of 12 false alarms on known-right
  control: support every specific  0 of 12 detections on known-wrong

  claim set  claims/proof-support.json
  6 claims, 6 measured here, 6 supported, 0 refuted, 0 unproven  ->  holds
    supported support-false-alarms                 12/12   0 of 12 answers known to be right were flagged ...
    supported support-detections                   12/12   12 of 12 answers known to be wrong were flagged
    supported support-localisation                 12/12   in 12 of 12 the specific flagged was the one the case was built to break
    supported support-declared-misses               6/6    0 of 6 answers outside what this metric claims to see were flagged
    supported support-control-flag-all             12/12   a grader that marks everything unsupported produces 12 false alarms of 12
    supported support-control-support-all          12/12   a grader that marks everything supported detects 0 of 12

  exit 0: every claim holds
```

`assay check` is the one a build runs. It discovers every metric in the package, runs each one's
proof, compares the result with the claim set committed beside it, and, in a checkout, resolves
every command id a claim names in `claims/commands.json`.

From an installed package with nothing else installed - `pip install
'git+https://github.com/phanindrasai27/assay'` and then this command - a stranger sees this:

<!-- check-transcript:start -->
```
$ assay check

  citation             proved        6 claims, 8 known-right, 7 known-wrong, 5 declared-miss
  faithfulness_judge   not measured  300 labelled, NOT MEASURED (no judge)
  numeric              proved        6 claims, 6 known-right, 6 known-wrong, 3 declared-miss
  overlap              proved        6 claims, 6 known-right, 6 known-wrong, 3 declared-miss
  refusal              proved        6 claims, 6 known-right, 5 known-wrong, 5 declared-miss
  schema               proved        6 claims, 6 known-right, 7 known-wrong, 2 declared-miss
  support              proved        6 claims, 12 known-right, 12 known-wrong, 6 declared-miss
  tools                proved        6 claims, 6 known-right, 6 known-wrong, 3 declared-miss
  7 of 8 metrics proved: 7 proved, 1 named not measured
  not attempted: 12 command id(s) were not resolved: the ids run this repository's tests and examples, and this is an installed package, not a checkout

  claim set  claims/basis.json  ->  not read (no family reader)
  not attempted: the judge's stability across runs
  not attempted: the shape at fifteen metrics
  exit 0: every metric the package ships is proved, or named as not measured
```
<!-- check-transcript:end -->

Every metric's own proof runs there. The two steps that need the family's reader are named as not
attempted rather than missing: the command ids, which run this repository's tests and examples and
have nothing to run in an installed package, and the reading of the claim set. From a checkout
with that reader installed, the same command resolves the ids and has the claim set read by the
family's own reader:

<!-- check-transcript-checkout:start -->
```
$ assay check

  citation             proved        6 claims, 8 known-right, 7 known-wrong, 5 declared-miss
  faithfulness_judge   not measured  300 labelled, NOT MEASURED (no judge)
  numeric              proved        6 claims, 6 known-right, 6 known-wrong, 3 declared-miss
  overlap              proved        6 claims, 6 known-right, 6 known-wrong, 3 declared-miss
  refusal              proved        6 claims, 6 known-right, 5 known-wrong, 5 declared-miss
  schema               proved        6 claims, 6 known-right, 7 known-wrong, 2 declared-miss
  support              proved        6 claims, 12 known-right, 12 known-wrong, 6 declared-miss
  tools                proved        6 claims, 6 known-right, 6 known-wrong, 3 declared-miss
  7 of 8 metrics proved: 7 proved, 1 named not measured
  12 of 12 command id(s) resolved, ran, and printed what the registry says they would

  claim set  claims/basis.json  ->  incomplete
  not attempted: the judge's stability across runs
  not attempted: the shape at fifteen metrics
  exit 0: every metric the package ships is proved, or named as not measured
```
<!-- check-transcript-checkout:end -->

`incomplete` is the family's word for "nothing here is false, and something here was not run".
Exit 3 is not red, and treating it as red is how a gap gets deleted instead of named. See
`SPEC.md` in [basis](https://github.com/phanindrasai27/basis).

## The metric

**support**: every number, date, quoted span, name and identifier in an answer is traceable to
the source its own sentence cites. The score is traceable over checkable.

An answer with nothing checkable has **no** score. It is `not_applicable`, not 1.0, because a
rate over nothing is not a pass. This is the rule that stops an empty answer from reporting a
perfect score, and it is the rule every eval framework gets wrong.

What it cannot see, in its own words, and measured rather than described:

- a negation or a contradiction: "eligible" and "not eligible" carry the same specifics
- a relation between two true numbers: swapping which one is the limit keeps both traceable
- an omission: a caveat the source carries and the answer leaves out has no specific to check
- a date written 03/04/2026, which is two different days depending on the country
- a percentage written as a decimal, which is arithmetic this metric does not do
- a one-word name at the start of a sentence, where a capital is not evidence of a name
- anything inside a table or an image

`cases/support/misses.jsonl` holds answers that are wrong in exactly those ways, and the proof
fails if the metric starts flagging them. A blind spot that has quietly closed is a claim that is
now false, and this package would rather be told than quietly improve.

## The metrics

Seven deterministic metrics and one judge, each with its own proof and its own declared blind spot.
Two ask what an answer says, three ask whether it is a shape the system can use at all, and two are
the blunt checks worth running on every response rather than on the ones someone remembered to
label.

| metric | the question it answers | proved on (right, wrong, declared-miss) |
|---|---|---|
| `support` | is every number, date, quote, name and identifier traceable to the source its sentence cites | 12, 12, 6 |
| `citation` | does every sentence carrying a specific name the source it came from | 8, 7, 5 |
| `schema` | does the answer parse as JSON and have the shape the case declared | 6, 7, 2 |
| `tools` | is every tool call declared, complete, correctly typed and free of arguments the tool forbids | 6, 6, 3 |
| `refusal` | does it decline when the sources cannot answer, and answer when they can | 6, 5, 5 |
| `overlap` | how much of the answer's wording is in the retrieved context at all | 6, 6, 3 |
| `numeric` | does a figure that names the same thing twice keep the same value | 6, 6, 3 |

## The judge metric, and why it looks different

`faithfulness_judge` is the eighth metric and the first whose verdict is not decidable from the
case: a model grades each claim in the answer against a fixed rubric and says whether all of them
hold. The task is part of the measurement: an earlier eval of a verdict-asking judge of this shape
rejected 73% of answers two readers agreed were correct, and its own reading was that the task, not
the model, made it strict. So the judge here grades claim by claim, and the bar it has to clear -
85% agreement, kappa 0.6 - was fixed before the change and before any run. Two judges give two
answers, which is the complaint every eval framework earns and none answers with a number a reader
can re-run.

| | the seven deterministic metrics | the judge metric |
|---|---|---|
| how it is proved | a rule broken, one case at a time | agreement with 300 human labels it did not write |
| the number next to it | known-right, known-wrong, declared-miss counts | agreement and Cohen's kappa, with an interval |
| what `assay check` says | proved | measured, or NOT MEASURED |
| what turns it red | a rule it does not catch, or a blind spot that went stale | a kappa below the bar it fixed before the run |

The bar lives in the metric's `PROOF` and is fixed before any run: 85% agreement and kappa 0.6. A
run below it is refuted; a run that did not happen is unproven, prints NOT MEASURED, and names the
three environment variables that would measure it. On this machine it is NOT MEASURED, because there
is no judge here, and a judge metric with no agreement run has no number to report.

The harness is `assay/agreement.py`, and it is tested before it is used: perfect agreement scores 1,
a judge that never changes its mind scores 0 whatever the set looks like, and the interval has to
bracket the point estimate. `assay prove --metric faithfulness_judge` prints the agreement, the
kappa, the interval, the bar and the control, or the line that says none of it was measured.

The three structural ones are the cheapest proofs in the package, because their verdict is
decidable: a schema violation is a path, an undeclared argument is an argument, and a refusal is a
case the metric got wrong. `refusal` is also the one that connects to real labels: RAGTruth marks
144 of its responses `incorrect_refusal`, which is the same failure.

## The second metric, and what it costs

**citation**: every sentence carrying a specific also carries a citation marker that resolves to
a source the answer was given. It asks the other half of the same question, and the two disagree
on purpose:

| answer | source | support | citation |
|---|---|---|---|
| `Refunds over $500 need sign-off [1].` | says $500 | pass | pass |
| `Refunds over $500 need sign-off.` | says $500 | pass | **fail** |
| `Refunds over $900 need sign-off [1].` | says $500 | **fail** | pass |

Citation is the shape repeated. It needed a module, three case files, and a `commands.json`
entry. No new machinery: the sentence splitter and the citation resolver moved
into `assay/attribution.py` and both metrics use them.

Whether the shape still holds at fifteen metrics is a different question, and the package does
not claim to have answered it. `claims/basis.json` names that check under `not_attempted` with
its reason. The prediction, which is only a prediction: the code cost stays flat and the case
sets are the real cost, so a metric whose cases cannot be written cheaply is a metric that should
not ship. A test with no good cases to test it against is a test of nothing.

## Reaching it from the family

`basis read claims/basis.json` reads the package set, and `basis.commands.Registry` resolves and
runs every command id a claim names: 12 of 12, from a checkout of this repository beside the others.
The family's MCP server reaches it with no change on either side:

```json
list_declarations {"repo": ".../assay"}     -> 12 command ids, 47 claims
run_command_id   {"command_id": "assay.check", "family_root": "..."}
                                            -> exit 0, and the eight-metric table above
read_claim_set   {"claim_sets": [".../assay/claims/basis.json"]}
                                            -> 47 claims, 46 supported, 1 unproven, incomplete
```

Every id this repository declares is named by a claim in `claims/basis.json`, including
`assay.check` itself, whose claim says what the exit code does and does not mean. That id
runs the checker without resolving ids, because the checker runs every id a claim names:
without the flag the claim would call itself. `tests/test_declarations.py` holds both rules.

`basis family` runs the repositories named in `basis/docs/family.json`. assay is not in that
list, because adding it means editing basis, and this repository does not edit the family's
contract. That one line is the only step between here and `basis family` running it.

## Adding a metric

1. A module in `assay/metrics/` with `DEFINITION`, `CANNOT_SEE`, `PROOF`, and
   `score(case, threshold) -> Result`.
2. Three case files: known right, known wrong, declared miss. Known-wrong cases carry
   `expect_unsupported`, the specific the case was built to break, so the proof can check the
   metric failed *there* and not somewhere else by luck.
3. An entry in `claims/commands.json` for the command that proves it.

Then `assay prove --metric <name> --package` writes the claim sets and `assay check` runs
everything. A module without a `PROOF` is refused by the discovery loop with its name in the
message, and `tests/test_check.py` builds a package with such a metric and asserts the checker
exits 1. If that test ever passes, every green in this repository is a green nobody has tested.

A judge metric adds one thing and loses one. Set `KIND = "judge"` on the module and point it at
the agreement harness instead of a proof: it is measured against a labelled set the repository did
not write, and it publishes a kappa with an interval or it publishes nothing. The proof registry
still has to know about it, or `assay check` cannot report it, but its line reads `not measured`
with the reason rather than `proved`, and no score of its own is ever printed. A judge metric that
reaches agreement worth publishing gets its number in `external/results/` beside the deterministic
proofs; one that does not stays `NOT MEASURED` until it does, and the checker is the thing that
keeps that distinction honest.

## End to end: a pipeline, not a library

A metric library is not what a team needs. What it needs is the same checks pointed at its own
system, so the tool takes a corpus and a set of questions, retrieves, answers, scores every answer
with every metric that applies, and proves every metric in the same invocation.

```sh
assay pipeline --corpus examples/pipeline/corpus.jsonl \
               --questions examples/pipeline/questions.jsonl --prove
```

<!-- pipeline-transcript:start -->
```
  question citation   numeric    overlap    refusal    support
  q1       pass       -          pass       pass       pass
  ...
  q6       pass       -          pass       FAIL       pass

  6 questions, 6 documents, 30 metric verdicts, 1 failed, 6 not applicable
    q6  refusal  Support is available from 9am to 6pm on weekdays [1].

  every metric's proof, in the same invocation:
  citation             proved        6 claims, 8 known-right, 7 known-wrong, 5 declared-miss
  faithfulness_judge   not measured  300 labelled, NOT MEASURED (no judge)
  ...
  exit 1: a metric failed an answer
```
<!-- pipeline-transcript:end -->

The sixth question asks for the chief executive's salary. Nothing in the corpus has it, the
retriever returns the support-hours page anyway, and the extractive generator answers by quoting it.
Four metrics are in play on that answer: three pass it, because its words and its citation are both
sound, one does not apply, and `refusal` fails it, because there should not have been an answer at
all. That is the case for a range rather than a metric.

Two generators, and the difference is honest. `extractive` (the default) quotes the passage it
retrieved: no key, deterministic, a poor writer, and enough to run the whole path in CI. `recorded`
reads answers from a file, which is how you point this at the system you actually have:

```sh
assay pipeline ... --answers examples/pipeline/answers-recorded.jsonl
```

With those answers, q3 fabricates a $2,000 accidental-damage cover and q6 invents a salary, and the
metrics separate them: `support` and `overlap` fail q3, and q6 adds `refusal`. Retrieval is BM25,
written out in the module rather than imported, because a dependency there would be one more thing
between a reader and the number.

## The family contract

This package carries the same two files as the rest of the family:

- `claims/commands.json` (`commands/1`): one entry per command id, with the argv, the working
  directory, the exit code it is expected to produce and the text it is expected to print.
- `claims/basis.json` (`basis/2`): the claim set, emitted by `assay prove --package`. Every
  measured claim names a command id, says what it cannot see, and says what would prove it false.

Read it with the family's own reader:

```sh
pip install 'git+https://github.com/phanindrasai27/basis'
basis read claims/proof-support.json
basis read claims/basis.json
```

**Does the contract fit an eval metric?** Yes, with one thing worth saying out loud. A `basis`
claim is usually about a tool: the command exits 0, so the sentence is true of what was measured.
An eval metric's claim is about behaviour on a set of cases, and its number is a rate, not an
exit code. The contract still holds because the proof command's exit code *is* the computed
verdict: `assay prove` exits 0 only when the numbers hold, so "the command exits 0" and "the
metric passed its own assay" are the same sentence. The friction is elsewhere: `basis/2` has no
vocabulary for a rate with a threshold, so `coverage: {n, of, unit}` carries it, and R2 (a gate
over part of its units cannot be supported) is what forces a case that measures nothing to be
red rather than counted as a pass. That was not a workaround. It is the rule that made the first
version of the citation proof fail, correctly, on a known-right case that carried no checkable
specific.

## The external measurement

The proof above has a weakness the README does not hide: the known-right set was written by the
same hand as the normaliser. The fix is answers and sources from another hand, so the metric was
run against [RAGTruth](https://github.com/ParticleMedia/RAGTruth) (MIT): 17,790 responses from six
real models over retrieved sources, labelled by humans at the word level. On the 2,675-response
test split, measured per specific:

| | number | rate |
|---|---|---|
| fabricated specifics caught | 474 of 1,005 | 47.2% |
| correct specifics flagged (false alarms) | 2,251 of 19,823 | 11.4% |
| hallucination spans with no specific to check | 990 | the larger half of the failures |
| correct but absent from the source, flagged | 32 | right by the definition, wrong by the label |

Reading the false alarms rather than the rate is what produced four fixes: possessives (`Blue
Bell's` against Blue Bell), hyphens (`Wi-Fi` against `WiFi`), a word that swallowed the sentence's
full stop, and title-cased runs that turned a headline into one eight-word name. The run in
`external/results/` is the one after them. About one in nine correct specifics flagged is a signal
to read, not a gate to put in front of a merge, and `external/README.md` carries the run and the
classes behind it.

Asked the case-level question instead, which is the unit a pipeline uses, the same metric agrees
with the same human labels 62% of the time at kappa 0.27. That is fair agreement on the usual scale
and not good, and it is the number a judge metric has to beat rather than a number to feel fine
about.

## What this is not

Not a framework. Seven deterministic metrics and one judge, no key in the repository, no network in
the test suite, no cloud. The judge is configured by environment variable and is NOT MEASURED here,
which is what the tool says rather than a number it cannot back. The thing
DeepEval closes, turning a failing production trace into the next eval, is not here and is not
pretended to be. What is here is the piece none of them ship: a metric whose validity is
measured on every run, by the same command that reports the score.

```sh
python3 -m unittest discover -s tests -p 'test_*.py'   # 95 tests, no dependencies
```
