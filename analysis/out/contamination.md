# Contamination / originality receipt - rexspec

Over 51 held-out instances:

| check | value | want |
|---|---|---|
| public/hidden pattern overlaps | 0 | 0 |
| hidden patterns leaked into SPEC.md | 0 | 0 |
| recurring patterns (seen in >1 instance) | 137 | - |
| ambiguous recurring (>1 correct output) | 132 (96.4%) | high |
| global majority-vote answer key reward | 10.3% | low (~baseline) |
| distinct sampled dialects | 51/51 (100.0%) | ~100% |

A memorized (pattern -> output) table does not transfer: the correct output depends on the instance's procedurally sampled dialect and corpus.
