"""Capability ladder: reward is dense and monotonic, not all-or-nothing.

For each instance we fix the seeded bugs one at a time and record the reward. A
good training signal rises smoothly from the buggy baseline to 1.0 as more bugs
are fixed (partial credit for partial progress), and never drops when a real bug
is fixed (no reward for breaking things). We report the averaged curve and the
fraction of instances whose curve is monotonic non-decreasing.
"""

from __future__ import annotations

import json
import os

from rexspec.engine.semantics import SemanticParams
from rexspec.project_gen import generate_project
from rexspec.sandbox import grade_groups

from analysis.stats import bootstrap_mean_ci, fmt_ci

EVAL = os.path.join(os.path.dirname(__file__), "out", "eval_set.json")
OUT = os.path.join(os.path.dirname(__file__), "out", "ladder.json")
MD = os.path.join(os.path.dirname(__file__), "out", "ladder.md")
BUCKETS = (0.0, 0.25, 0.5, 0.75, 1.0)


def _grade(files, inst):
    src = {k: v for k, v in files.items() if k.endswith(".py")}
    src["rex/params.json"] = json.dumps(inst["params"])
    src["rex/corpus.json"] = json.dumps({"text": inst["corpus"]})
    return grade_groups(src, inst["groups_hidden"])["reward"]


def _curve(inst):
    """Reward after fixing j of n bugs (j = 0..n)."""
    params = SemanticParams.from_dict(inst["params"])
    bugs = inst["selected_bugs"]
    n = len(bugs)
    out = []
    for j in range(n + 1):
        remaining = bugs[j:]     # first j fixed
        out.append(_grade(generate_project(params, inst["corpus"], remaining), inst))
    return out


def main():
    data = json.load(open(EVAL))
    n = len(data)
    monotone = 0
    bucket_vals = {b: [] for b in BUCKETS}
    base_vals, top_vals = [], []
    for inst in data:
        c = _curve(inst)
        nb = len(c) - 1
        if all(c[i + 1] >= c[i] - 1e-9 for i in range(nb)):
            monotone += 1
        base_vals.append(c[0])
        top_vals.append(c[-1])
        for b in BUCKETS:
            j = round(b * nb)
            bucket_vals[b].append(c[j])
    print(f"Capability ladder over {n} instances (reward vs fraction of bugs fixed)\n")
    for b in BUCKETS:
        m, lo, hi = bootstrap_mean_ci(bucket_vals[b])
        bar = "#" * int(round(m * 40))
        print(f"  {int(b*100):3d}% fixed  {fmt_ci((m, lo, hi), pct=False):22s} {bar}")
    print(f"\n  monotonic non-decreasing curves: {monotone}/{n}")
    print(f"  mean baseline (0% fixed): {sum(base_vals)/n:.3f}   "
          f"mean full-fix (100%): {sum(top_vals)/n:.3f}")
    saturated = sum(1 for v in base_vals if v >= 1.0 - 1e-9)
    print(f"  baseline already-solved (saturation): {saturated}/{n}")
    receipt = {
        "n": n,
        "buckets": {str(b): sum(v) / len(v) for b, v in bucket_vals.items()},
        "monotone": monotone,
        "baseline_mean": sum(base_vals) / n,
        "fullfix_mean": sum(top_vals) / n,
        "saturated": saturated,
    }
    with open(OUT, "w") as f:
        json.dump(receipt, f, indent=2)
    md = [f"# Graded reward ladder - rexspec", "",
          f"{n} instances; {monotone}/{n} ladders rise monotonically as bugs are fixed; "
          f"{saturated}/{n} already solved at baseline.", "",
          "## Mean reward vs. fraction of bugs fixed", "",
          "| bugs fixed | " + " | ".join(f"{int(b*100)}%" for b in BUCKETS) + " |",
          "|---|" + "---|" * len(BUCKETS),
          "| mean reward | " + " | ".join(f"{sum(bucket_vals[b])/len(bucket_vals[b]):.4f}"
                                          for b in BUCKETS) + " |"]
    with open(MD, "w") as f:
        f.write("\n".join(md) + "\n")
    ok = monotone == n and saturated == 0 and receipt["fullfix_mean"] > 0.999
    print(f"\nRESULT: {'PASS' if ok else 'REVIEW'}   receipts -> {OUT} , {MD}")


if __name__ == "__main__":
    main()
