"""Out-of-distribution receipt: the familiar (Python `re`) fix fails on hidden
but passes every PUBLIC test (the visible-green trap).

We build a structurally-correct engine that implements the FAMILIAR prior
semantics (what a model reaches for by default) and ignore the per-instance spec.
Because every hidden test is a pattern where the dialect disagrees with the prior,
this "familiar fix" scores near zero on the hidden set - yet the public feedback
tests are non-discriminating, so the familiar fix passes ALL of them. A model that
trusts its prior sees all-green on `run_tests` and still scores 0 on scoring.
Passing the task requires implementing the deviation the spec states, not
pattern-matching to Python `re`.
"""

from __future__ import annotations

import json
import os

from rexspec.engine.semantics import SemanticParams, prior_params
from rexspec.project_gen import generate_project
from rexspec.sandbox import grade_groups

from analysis.stats import bootstrap_mean_ci, fmt_ci

EVAL = os.path.join(os.path.dirname(__file__), "out", "eval_set.json")
OUT = os.path.join(os.path.dirname(__file__), "out", "familiar_fix.json")
MD = os.path.join(os.path.dirname(__file__), "out", "familiar_fix.md")


def _familiar_files(inst):
    """Clean modules, but __init__ forces PRIOR semantics regardless of the
    (dialect) params.json the grader supplies."""
    params = SemanticParams.from_dict(inst["params"])
    files = generate_project(params, inst["corpus"], [])
    prior = json.dumps(prior_params().to_dict())
    init = files["rex/__init__.py"]
    init = init.replace(
        "with open(os.path.join(_HERE, \"params.json\")) as _f:\n    PARAMS = json.load(_f)",
        "PARAMS = json.loads('''" + prior + "''')", 1)
    files["rex/__init__.py"] = init
    return files


def _grade(files, inst, groups):
    src = {k: v for k, v in files.items() if k.endswith(".py")}
    src["rex/params.json"] = json.dumps(inst["params"])
    src["rex/corpus.json"] = json.dumps({"text": inst["corpus"]})
    return grade_groups(src, groups)["reward"]


def main():
    data = json.load(open(EVAL))
    n = len(data)
    rewards, gold_rewards, fam_public, gold_public = [], [], [], []
    for inst in data:
        fam = _familiar_files(inst)
        params = SemanticParams.from_dict(inst["params"])
        gold = generate_project(params, inst["corpus"], [])
        pub = inst["groups_public"]
        rewards.append(_grade(fam, inst, inst["groups_hidden"]))
        gold_rewards.append(_grade(gold, inst, inst["groups_hidden"]))
        fam_public.append(_grade(fam, inst, pub))
        gold_public.append(_grade(gold, inst, pub))
    m, lo, hi = bootstrap_mean_ci(rewards)
    fam_pub_mean = sum(fam_public) / n
    gold_pub_mean = sum(gold_public) / n
    fam_pub_all = sum(1 for r in fam_public if r >= 1.0 - 1e-9)
    print(f"Familiar-fix (Python re) receipt over {n} instances\n")
    print(f"  familiar fix  mean HIDDEN reward {fmt_ci((m, lo, hi), pct=False)}")
    print(f"  gold fix      mean HIDDEN reward {sum(gold_rewards)/n:.3f}")
    print(f"  familiar fix  mean PUBLIC reward {fam_pub_mean:.3f} "
          f"(passes all public: {fam_pub_all}/{n})")
    print(f"  gold fix      mean PUBLIC reward {gold_pub_mean:.3f}")
    solved = sum(1 for r in rewards if r >= 1.0 - 1e-9)
    print(f"  familiar fix solved HIDDEN (reward==1.0): {solved}/{n}")
    receipt = {"n": n, "familiar_mean": m, "familiar_hi": hi,
               "gold_mean": sum(gold_rewards) / n, "familiar_solved": solved,
               "familiar_public_mean": fam_pub_mean,
               "familiar_public_all_pass": fam_pub_all,
               "gold_public_mean": gold_pub_mean}
    with open(OUT, "w") as f:
        json.dump(receipt, f, indent=2)
    with open(MD, "w") as f:
        f.write("\n".join([
            "# Familiar-fix (out-of-distribution) receipt - rexspec", "",
            f"A structurally correct engine that implements the FAMILIAR Python `re` "
            f"semantics (ignoring each instance's spec) over {n} held-out instances:", "",
            "| solution | mean HIDDEN reward | 95% CI | solves HIDDEN (==1.0) | mean PUBLIC reward |",
            "|---|---|---|---|---|",
            f"| familiar (Python re) | {m:.4f} | {lo:.4f}-{hi:.4f} | {solved}/{n} | {fam_pub_mean:.4f} |",
            f"| gold (this dialect) | {sum(gold_rewards)/n:.4f} | - | {n}/{n} | {gold_pub_mean:.4f} |", "",
            "Every hidden test is a pattern where the dialect and Python `re` disagree, "
            "so implementing standard regex scores 0 there. The public feedback tests are "
            f"non-discriminating, so the familiar fix passes ALL of them ({fam_pub_all}/{n} "
            "instances at public reward 1.0): the visible `run_tests` loop shows all-green "
            "while the hidden score stays 0. That is the trap - the agent must read the spec.",
        ]) + "\n")
    ok = hi < 0.15 and solved == 0 and fam_pub_all == n
    print(f"\nRESULT: {'PASS' if ok else 'REVIEW'}  "
          f"(familiar fix: 0 on hidden, passes every public test)   "
          f"receipts -> {OUT} , {MD}")


if __name__ == "__main__":
    main()
