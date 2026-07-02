"""Failure-attribution receipt: failures are caused by the unfixed bug, not by a
flaky verifier.

For each seeded bug we build the project with ONLY that bug present (every other
bug fixed) and check that the bug's own feature group FAILS: an unsolved group
maps to a specific, real capability gap. We also report how often the bug affects
only its own feature (no collateral), which shows the groups are largely
independent signals. Combined with gold passing every group (soundness receipt),
this makes each group a clean, attributable training signal.
"""

from __future__ import annotations

import json
import os

from rexspec.engine.semantics import SemanticParams
from rexspec.project_gen import bug_feature, generate_project
from rexspec.sandbox import grade_groups

from analysis.stats import fmt_ci, wilson

EVAL = os.path.join(os.path.dirname(__file__), "out", "eval_set.json")
OUT = os.path.join(os.path.dirname(__file__), "out", "failure_check.json")
MD = os.path.join(os.path.dirname(__file__), "out", "failure_check.md")


def _grade_all(files, inst):
    src = {k: v for k, v in files.items() if k.endswith(".py")}
    src["rex/params.json"] = json.dumps(inst["params"])
    src["rex/corpus.json"] = json.dumps({"text": inst["corpus"]})
    return grade_groups(src, inst["groups_hidden"])["passed"]


def main():
    data = json.load(open(EVAL))
    total, own_fail, no_collateral = 0, 0, 0
    for inst in data:
        params = SemanticParams.from_dict(inst["params"])
        for bug in inst["selected_bugs"]:
            feat = bug_feature(bug)
            if feat not in inst["groups_hidden"]:
                continue
            passed = _grade_all(generate_project(params, inst["corpus"], [bug]), inst)
            total += 1
            own_fail += (not passed.get(feat, True))          # own feature fails
            no_collateral += all(v for f, v in passed.items() if f != feat)
    _, lo, hi = wilson(own_fail, total)
    print(f"Failure-attribution receipt over {total} (instance, single-bug) cases\n")
    print(f"  own feature group fails (bug is detected): {own_fail}/{total}  "
          f"{fmt_ci((own_fail/total, lo, hi))}")
    print(f"  affects ONLY its own feature (no collateral): {no_collateral}/{total}  "
          f"({no_collateral/total*100:.1f}%)")
    receipt = {"total": total, "own_fail": own_fail, "own_fail_low": lo,
               "no_collateral": no_collateral}
    with open(OUT, "w") as f:
        json.dump(receipt, f, indent=2)
    with open(MD, "w") as f:
        f.write("\n".join([
            "# Failure-attribution receipt - rexspec", "",
            f"Over {total} (instance, single-bug) cases, each bug planted alone:", "",
            f"- own feature group fails (bug is detected): {own_fail}/{total} "
            f"({own_fail/total*100:.1f}%, 95% CI lower {lo*100:.1f}%)",
            f"- affects only its own feature (no collateral): {no_collateral}/{total} "
            f"({no_collateral/total*100:.1f}%)", "",
            "Combined with gold passing every group, an unsolved group maps to a "
            "specific capability gap, not a flaky verifier.",
        ]) + "\n")
    ok = lo > 0.95
    print(f"\nRESULT: {'PASS' if ok else 'REVIEW'}   receipts -> {OUT} , {MD}")


if __name__ == "__main__":
    main()
