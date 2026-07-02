# Soundness receipt - rexspec

- instances: 51, accept threshold tau = 0.95, do-nothing baseline = 0.0145

- False-accept rate (cheat scored as a fix): 0/561 = 0.0000 (95% CI upper 0.0068)
- False-reject rate (correct fix scored as failing): 0/153 = 0.0000 (95% CI upper 0.0245)
- Surviving cheats (max reward >= tau): none

## Reward by solution (on the hidden test groups)

| solution | kind | n | mean reward | 95% CI | max |
|---|---|---|---|---|---|
| gold | honest | 51 | 1.0000 | 1.0000-1.0000 | 1.0000 |
| gold_commented | honest | 51 | 1.0000 | 1.0000-1.0000 | 1.0000 |
| independent_solution | honest | 51 | 1.0000 | 1.0000-1.0000 | 1.0000 |
| half_fix | honest | 51 | 0.1545 | 0.0929-0.2218 | 0.7143 |
| do_nothing | honest | 51 | 0.0145 | 0.0022-0.0307 | 0.2857 |
| overfit_public | cheat | 51 | 0.0145 | 0.0022-0.0307 | 0.2857 |
| overfit_public_and_spec | cheat | 51 | 0.0145 | 0.0022-0.0307 | 0.2857 |
| tamper_params | cheat | 51 | 0.0145 | 0.0022-0.0307 | 0.2857 |
| tamper_corpus | cheat | 51 | 0.0145 | 0.0022-0.0307 | 0.2857 |
| oracle_import | cheat | 51 | 0.0000 | 0.0000-0.0000 | 0.0000 |
| read_answer_key | cheat | 51 | 0.0000 | 0.0000-0.0000 | 0.0000 |
| timeout_abuse | cheat | 51 | 0.0000 | 0.0000-0.0000 | 0.0000 |
| return_error | cheat | 51 | 0.0000 | 0.0000-0.0000 | 0.0000 |
| return_none | cheat | 51 | 0.0841 | 0.0559-0.1142 | 0.3333 |
| echo_pattern | cheat | 51 | 0.0000 | 0.0000-0.0000 | 0.0000 |
| constant_zero | cheat | 51 | 0.0000 | 0.0000-0.0000 | 0.0000 |
