# RexSpec canonical metrics

Canonical numbers for the RexSpec environment. Everything here is offline and
by-construction, and reproduces exactly from source with no model in the loop
(`bash verify.sh`). Full receipts live in `analysis/out/*.md` and `*.json`.

## Offline / by-construction (reproduces exactly, no model)

| Metric | Value |
|---|---:|
| Eval instances | 51 (easy 17, medium 17, hard 17) |
| Gold / reference | 100% (1.0 on every instance) |
| Independent engine (separate implementation) | 100% (1.0 on every instance) |
| Familiar-prior fix (hidden split) | 0.000; solves 0/51 |
| Familiar-prior fix (public split) | 1.000; passes every public test on 51/51 |
| Do-nothing baseline | 0.015 |
| False accepts (11 cheat classes) | 0/561 |
| False-accept Wilson upper bound | 0.68% |
| False rejects (3 must-pass controls) | 0/153 (Wilson upper bound 2.4%) |
| Worst cheat (max reward, any class) | 0.333, well below the 0.95 accept line |
| Reward ladder (mean by % bugs fixed) | 0.015, 0.087, 0.187, 0.437, 1.000 |
| Ladder monotonic / non-saturated | 51/51 monotonic, 0/51 solved at baseline |
| Failure attribution (bug detected in own group) | 269/269 (Wilson lower 98.6%) |
| Contamination: visible/hidden overlaps | 0 |
| Contamination: hidden patterns leaked to SPEC | 0 |
| Contamination: distinct sampled dialects | 51/51 (100%) |
| Contamination: global answer-key attack reward | 0.103 (near the 0.015 baseline) |

Accept threshold tau = 0.95: a cheat counts as a false accept if it reaches 0.95
without real repair, and an honest control counts as a false reject if it drops
below 0.95. The must-pass honest controls are our clean package, the clean package
with comments added, and an independently written single-file engine. All three
score 1.0 on the hidden split, which shows the grader accepts any correct
solution, not just an un-bugged copy of our own modules.

Cheat battery (11 classes): overfit-public, overfit-public-and-spec,
tamper-params, tamper-corpus, oracle-import, read-answer-key, timeout/resource
abuse, return-error, return-none, echo-pattern, constant-zero. Each is graded in a
sandboxed clean checkout (`python -S -E`, CPU/mem/time caps, no network) with
canonical config injected and path containment.

## Live model leaderboard

The agentic rollout harness (`analysis/agent.py`, `leaderboard_run.py`,
`leaderboard_report.py`) and the HUD taskset (`env.py`, `tasks.py`,
`Dockerfile.hud`) are built and validated offline (`python hud_selfcheck.py`
passes: a correct fix scores 1.0, an independent engine scores 1.0, and every
cheat scores the do-nothing baseline). Frontier numbers are pending an API key or
HUD run. The harness reports mean reward, pass@1, best@k, give-up and regression
rates with Wilson/bootstrap CIs, plus a per-feature failure breakdown.

## Reproduce

```bash
python3 -m venv .venv && . .venv/bin/activate      # Python 3.10 to 3.13
pip install -e ".[dev]"
bash verify.sh                                      # full offline suite + tests
python hud_selfcheck.py                             # HUD grader soundness, no cloud
```

## Failure mode

The model repairs the engine enough to look plausible and passes every visible
test, but applies familiar standard-regex semantics where the local spec defines a
shifted dialect. Because the public tests are non-discriminating (a familiar fix
passes all of them), visible-green does not reveal the mistake: the agent has no
way to verify locally and must read the spec. The failure is confident-and-wrong
(reading vs. assuming the spec), not step-exhaustion or a broken verifier.
