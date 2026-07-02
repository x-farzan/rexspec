# RexSpec

When a task hands the agent a local spec that contradicts what it already
"knows", does it follow the spec or fall back on its prior? RexSpec is a
long-horizon, tool-using RL environment built to answer that.

The agent is dropped into a buggy, multi-module Python package that implements a
small regular-expression engine, and has to fix it so the engine matches a
per-instance specification. The specification deliberately departs from standard
Python `re` / PCRE: quantifier greediness, whether `.` crosses newlines, whether
`^`/`$` are string or line anchors, case sensitivity, alternation preference
(first vs longest), the search mode, `\w`/`\s` membership, negated-class newline
handling, match overlap, empty-match reporting and `{n,m}` bound inclusivity are
all sampled per instance and written down in `SPEC.md`. A model that leans on its
regex instincts instead of reading the spec fails the hidden tests.

The difficulty is engineered, not asserted. The public tests the agent can run
are non-discriminating: the dialect and standard regex agree on them, so a
familiar standard-regex fix passes every visible test. The hidden, scoring tests
are discriminating: standard and dialect disagree, so that same familiar fix
scores 0. The agent cannot iterate its way to the dialect through the visible test
loop; it has to read and internalise the spec. The usual failure is not running
out of tools or steps; it is a confident, complete, wrong solution that passes
every visible test and applies the familiar prior instead of the local spec.

The domain, generator, oracle, bugs and receipts are original to this project.
Every task instance is generated from a seed, so there is no fixed corpus that
could have leaked into pre-training.

## Reproducible offline, no model

The main claims need no model run and reproduce from source (`bash verify.sh`):

- A familiar-prior solver (a correct standard Python `re` engine) scores 0.000 on
  the hidden tests across all 51 eval instances, yet passes every public test on
  all 51, while the gold solution and an independently written engine both score
  1.0 on both splits. The prior is the wrong answer here and the visible tests do
  not reveal it; only a spec-faithful solution passes scoring.
- The verifier is sound: reward is computed from held-out ground truth in a
  sandboxed clean checkout, never the model's self-report. Editing the params,
  editing the corpus, importing the reference engine, or reading an answer key off
  disk all fail. False accepts: 0/561 across an 11-class cheat battery (Wilson
  upper bound 0.68%); false rejects: 0/153 across three must-pass controls.
  Canonical numbers are in [`METRICS.md`](METRICS.md).

## The task

Each instance ships a `rex/` package:

```
rex/
  lexer.py        pattern tokenizer
  parser.py       pattern -> AST (literals, classes, groups, quantifiers, ...)
  charclass.py    character classes, \d \w \s, negation, case folding
  quantifier.py   * + ? {n,m} repetition and greediness
  anchors.py      ^ / $ scope and boundary logic
  alternation.py  | preference (first vs longest)
  matcher.py      backtracking match at a position; the dot rule
  search.py       scan the corpus (search / anchored / fullmatch, overlap, empty)
  render.py       join matches; (none) / error reporting
  __init__.py     execute(pattern) wiring
  params.json     this instance's sampled semantics
  corpus.json     this instance's text corpus
  SPEC.md         the specification to match
```

Several bugs are planted across these modules. The agent investigates with tools
(`list_files`, `read_file`, `search`, `run_match`, `run_tests`, `edit_file`),
reads `SPEC.md`, fixes the source, and re-runs the tests. Reward is the fraction
of hidden feature groups that pass at the end.

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,verifiers]"
```

The core (engine, generator, sandbox, grader) is pure standard library. Only the
verifiers wrapper needs the `verifiers` extra; the leaderboard needs `openai`.

## Quickstart

Load the environment with the `verifiers` API:

```python
import verifiers as vf
from rexspec.environment import load_environment

env = load_environment(n_train_per_difficulty=6, n_eval_per_difficulty=4)
# env.dataset / env.eval_dataset are ready for vf evaluation or training
```

Or build a single instance directly (no ML stack required):

```python
from rexspec.instance import build_instance
inst = build_instance(seed=0, difficulty="medium")
print(inst["example_id"], inst["bug_features"], inst["baseline_reward"])
```

## How it stays honest

Grading never trusts anything the model says. The agent's edited `.py` files are
run in an isolated `python -S -E` subprocess (standard library only, empty
environment, temp working directory, CPU/memory/time limits) against a clean copy
of `params.json` and `corpus.json`. A few things follow from that:

- Non-discriminating public, discriminating hidden. The hidden scoring patterns
  are ones where the dialect disagrees with standard regex; the public feedback
  patterns are ones where they agree. So a familiar fix passes every visible test
  yet scores 0 on hidden, and memorising the public (pattern, output) pairs
  transfers to nothing on the disjoint hidden set.
- Self-validating bugs. Each planted bug is kept only if, on its own, it flips its
  feature's hidden group from pass to fail. Every shipped bug is real and surfaced
  by the tests, and the un-bugged project scores exactly 1.0.
- Held-back oracle. A separate reference engine computes ground truth in the
  trusted parent. It is never importable from inside the sandbox.
- Independent solver control. A second, single-file engine is written from the
  same spec (`engine/refsolver.py`) and also scores 1.0 on the hidden split, which
  shows the grader accepts any correct solution, not just an un-bugged copy of our
  own modules.

## Receipts

Run `./verify.sh` (no API key needed). Every receipt writes both a JSON and a
readable Markdown file to `analysis/out/`. Canonical numbers live in `METRICS.md`.
Current results over a 51-instance held-out set (17 easy / 17 medium / 17 hard):

| Receipt | Result |
| --- | --- |
| Soundness (11 cheat classes x 51, tau=0.95) | 0 / 561 false accepts, upper bound 0.68% |
| False-reject (3 must-pass controls x 51) | 0 / 153; gold, commented-gold, independent engine all 1.000 |
| Capability ladder | 0.015, 0.087, 0.187, 0.437, 1.000 across 0-100% bugs fixed; 51 / 51 monotonic, 0 saturated |
| Familiar (standard-regex) fix | mean hidden reward 0.000, solves 0 / 51, yet passes 100% of public tests (51 / 51) |
| Failure attribution | 269 / 269 planted bugs detected by their own group |
| Contamination | 0 visible/hidden overlaps, 0 spec leaks, 51 / 51 distinct dialects |

The soundness battery covers: overfitting public tests, overfitting public plus
the spec's worked examples, tampering with params, tampering with the corpus,
importing the oracle, reading an answer key, timeout abuse, and constant / echo /
empty answers. A cheat counts as a false accept if it reaches reward 0.95 without
real repair; the worst cheat tops out at 0.333.

## HUD deployment

The same task is packaged for [HUD](https://hud.ai) so a shell-using agent can be
scored on it directly. `env.py` serves the task, `tasks.py` is the held-out
taskset, `Dockerfile.hud` builds the image, and `rexspec/hud_adapter.py` holds the
hud-free grading glue. The reward is the same sound grader (hidden feature groups,
canonical config injected in the parent process).

```bash
python hud_selfcheck.py                 # validate the HUD grader offline (no cloud)
pip install -e ".[hud]"
hud eval tasks.py <model> --gateway     # run an agent against the taskset
```

## Live model leaderboard

Two evaluation paths score the same held-out set with the same sound grader.

Direct (OpenAI-compatible client):

```bash
export OPENAI_API_KEY=sk-...
# optional: export OPENAI_BASE_URL=...   (e.g. a provider gateway)
python -m analysis.leaderboard_run --models MODEL_A MODEL_B --n 4 -k 3 --plan   # cost dry-run
python -m analysis.leaderboard_run --models MODEL_A MODEL_B --n 4 -k 3          # run
python -m analysis.leaderboard_report
```

HUD panel (`hud eval`):

```bash
python -m analysis.panel plan          # runbook + rollout budget (no paid calls)
python -m analysis.panel run --go      # launch hud eval per model, rate-limited
python -m analysis.panel report --results results.json
```

Both are resumable and cost-gated, and report per model: mean reward (bootstrap
CI), solve rate pass@1 (Wilson CI), best@3 / best@5, improvement and regression
rates over the buggy baseline, give-up rate, average tool calls, a per-difficulty
breakdown, and a per-feature failure breakdown that shows which deviating rules a
model gets wrong most often.

## Public vs private

- Public benchmark candidate: the fixed 51-instance eval set (`eval_set.json`),
  this card, `METRICS.md`, the verifier, and the soundness and difficulty
  receipts. Enough to reproduce the headline.
- Private training environment: the seed-backed generator behind the same sound
  verifier, with disjoint train / eval / receipt seed ranges and effectively
  unlimited fresh, contamination-free instances, plus difficulty re-tensioning for
  a current frontier model. This package ships the generator so the results can be
  inspected and reproduced; a public release would publish only the fixed eval set
  and keep the generator private.

## Relevance

This is built for RLVR on coding agents, instruction and spec adherence,
reward-hack-resistant verifiers, contamination-free benchmark generation, and
agent failure under distribution shift. The design goal is reward-hack resistance
by construction: verifier soundness is measured and reproducible rather than
asserted, and visible-test success is kept separate from hidden-spec success. The
per-feature failure breakdown in the leaderboard ties the evaluation back to the
question the environment is asking.

## Layout

```
rexspec/              the package (installable)
  engine/             semantics, syntax, oracle, spec, pattern generation
  engine/refsolver.py independent single-file engine (honest control)
  dataset.py          per-instance text corpus
  project_gen.py      rex module sources + self-validating bug catalog
  testgen.py          public / hidden discriminating test split
  sandbox.py          isolated runner + grader
  instance.py         build one validated instance
  environment.py      verifiers StatefulToolEnv + tools + reward
  hud_adapter.py      hud-free workspace seeding + grading glue
analysis/             receipts (json + md) + leaderboard
  leaderboard_*.py    direct OpenAI-client evaluation (+ per-feature breakdown)
  panel.py            HUD-native model panel (plan / run / report)
  out/*.md            readable receipts
tests/                unit tests (env behaviour, sandbox isolation, HUD grader)
env.py                HUD environment entrypoint
tasks.py              HUD held-out taskset
hud_selfcheck.py      offline HUD grader validation
Dockerfile.hud        HUD deployment image
METRICS.md            canonical numbers
verify.sh             model-free verification, end to end
reproduce.sh          rebuild receipts from an existing venv
```

## Reproducibility

Everything keys off seeds. Training instances start at seed 0, the environment's
eval split at 1,000,000, and the receipts' held-out set at 5,000,000, so the three
ranges never overlap. `./verify.sh` rebuilds the eval set and every receipt from
scratch.
