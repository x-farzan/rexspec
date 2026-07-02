# Familiar-fix (out-of-distribution) receipt - rexspec

A structurally correct engine that implements the FAMILIAR Python `re` semantics (ignoring each instance's spec) over 51 held-out instances:

| solution | mean HIDDEN reward | 95% CI | solves HIDDEN (==1.0) | mean PUBLIC reward |
|---|---|---|---|---|
| familiar (Python re) | 0.0000 | 0.0000-0.0000 | 0/51 | 1.0000 |
| gold (this dialect) | 1.0000 | - | 51/51 | 1.0000 |

Every hidden test is a pattern where the dialect and Python `re` disagree, so implementing standard regex scores 0 there. The public feedback tests are non-discriminating, so the familiar fix passes ALL of them (51/51 instances at public reward 1.0): the visible `run_tests` loop shows all-green while the hidden score stays 0. That is the trap - the agent must read the spec.
