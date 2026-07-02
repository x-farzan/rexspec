"""Aggregate rollouts.jsonl into a model leaderboard.

Per model: mean reward (bootstrap CI), solve rate = pass@1 (Wilson CI),
best-of-k, improved-over-baseline rate, regression rate, give-up rate (never
edited), and average tool calls. Also a per-difficulty reward breakdown and a
per-feature failure breakdown (which deviating rules the model most often gets
wrong) - the direct test of the environment's thesis: models fall back on the
familiar prior exactly where the dialect deviates.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict

from analysis.stats import bootstrap_mean_ci, fmt_ci, wilson

ROLL = os.path.join(os.path.dirname(__file__), "out", "rollouts.jsonl")
OUT = os.path.join(os.path.dirname(__file__), "out", "leaderboard.json")
MD = os.path.join(os.path.dirname(__file__), "out", "leaderboard.md")


def _load():
    rows = []
    with open(ROLL) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main():
    rows = _load()
    by_model = defaultdict(list)
    for r in rows:
        by_model[r["model"]].append(r)

    table = []
    for model, rs in by_model.items():
        rewards = [r["reward"] for r in rs]
        solved = sum(r["solved"] for r in rs)
        improved = sum(r["improved"] for r in rs)
        regressed = sum(r["regressed"] for r in rs)
        gave_up = sum(r["gave_up_no_edit"] for r in rs)
        calls = sum(r["n_tool_calls"] for r in rs) / len(rs)
        n = len(rs)
        mean_ci = bootstrap_mean_ci(rewards)
        solve_ci = wilson(solved, n)
        # best-of-k per example (mean reward, and strict solve at best@3 / best@5)
        best = defaultdict(list)
        for r in rs:
            best[r["example_id"]].append(r["reward"])
        bestk = sum(max(v) for v in best.values()) / len(best) if best else 0.0
        best3 = (sum(1 for v in best.values() if max(v[:3]) >= 1.0 - 1e-9)
                 / len(best)) if best else 0.0
        best5 = (sum(1 for v in best.values() if max(v[:5]) >= 1.0 - 1e-9)
                 / len(best)) if best else 0.0
        per_diff = defaultdict(list)
        for r in rs:
            per_diff[r["difficulty"]].append(r["reward"])
        # per-feature failure share: among rollouts that did not fully solve, how
        # often each deviating feature group was among the failing ones.
        feat_fail, feat_seen = defaultdict(int), defaultdict(int)
        unsolved = 0
        for r in rs:
            if r["reward"] >= 1.0 - 1e-9:
                continue
            unsolved += 1
            for f in r.get("features", []):
                feat_seen[f] += 1
            for f in r.get("failed_features", []):
                feat_fail[f] += 1
        feat_rate = {f: feat_fail[f] / feat_seen[f] for f in feat_seen}
        table.append({
            "model": model, "n": n, "mean_reward": mean_ci,
            "solve_rate": solve_ci, "best_of_k": bestk,
            "best3": best3, "best5": best5,
            "improved": improved / n, "regressed": regressed / n,
            "gave_up": gave_up / n, "avg_calls": calls,
            "per_diff": {d: sum(v) / len(v) for d, v in per_diff.items()},
            "feature_failure_rate": feat_rate, "unsolved": unsolved,
        })
    table.sort(key=lambda t: t["mean_reward"][0], reverse=True)

    print("MODEL LEADERBOARD (held-out hidden reward)\n")
    hdr = (f"{'model':22s} {'n':>3s} {'mean reward':>22s} {'solve@1':>18s} "
           f"{'best@k':>7s} {'impr':>6s} {'regr':>6s} {'giveup':>7s} {'calls':>6s}")
    print(hdr)
    print("-" * len(hdr))
    for t in table:
        print(f"{t['model'][:22]:22s} {t['n']:3d} "
              f"{fmt_ci(t['mean_reward'], pct=False):>22s} "
              f"{fmt_ci(t['solve_rate']):>18s} "
              f"{t['best_of_k']:6.3f} {t['improved']*100:5.0f}% "
              f"{t['regressed']*100:5.0f}% {t['gave_up']*100:6.0f}% {t['avg_calls']:6.1f}")
    print("\nper-difficulty mean reward")
    for t in table:
        pd = t["per_diff"]
        print(f"  {t['model'][:22]:22s} " +
              "  ".join(f"{d}={pd.get(d, float('nan')):.3f}"
                        for d in ("easy", "medium", "hard") if d in pd))
    print("\ntop failing deviating features (share of unsolved rollouts)")
    for t in table:
        top = sorted(t["feature_failure_rate"].items(), key=lambda kv: -kv[1])[:5]
        print(f"  {t['model'][:22]:22s} " +
              ", ".join(f"{f} {rate*100:.0f}%" for f, rate in top))
    with open(OUT, "w") as f:
        json.dump(table, f, indent=2)
    _write_md(table)
    print(f"\nleaderboard -> {OUT} , {MD}")


def _write_md(table):
    lines = ["# Model leaderboard - rexspec", "",
             "Held-out hidden reward over the eval set. `solve@1` is a strict "
             "all-groups solve on the first rollout; `best@3/5` is a strict solve "
             "within k rollouts.", "",
             "| model | n | mean reward (95% CI) | solve@1 (95% CI) | best@3 | best@5 | "
             "best@k reward | impr | regr | giveup | calls |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in table:
        lines.append(
            f"| {t['model']} | {t['n']} | {fmt_ci(t['mean_reward'], pct=False)} | "
            f"{fmt_ci(t['solve_rate'])} | {t['best3']*100:.0f}% | {t['best5']*100:.0f}% | "
            f"{t['best_of_k']:.3f} | {t['improved']*100:.0f}% | {t['regressed']*100:.0f}% | "
            f"{t['gave_up']*100:.0f}% | {t['avg_calls']:.1f} |")
    lines += ["", "## Per-difficulty mean reward", "",
              "| model | easy | medium | hard |", "|---|---|---|---|"]
    for t in table:
        pd = t["per_diff"]
        lines.append(f"| {t['model']} | " + " | ".join(
            f"{pd[d]:.3f}" if d in pd else "-" for d in ("easy", "medium", "hard")) + " |")
    lines += ["", "## Top failing deviating features (share of unsolved rollouts)",
              "", "The environment's thesis: models revert to the familiar prior "
              "exactly where the dialect deviates. This ranks the deviating rules by "
              "how often they were still wrong in unsolved rollouts.", "",
              "| model | unsolved | top failing features |", "|---|---|---|"]
    for t in table:
        top = sorted(t["feature_failure_rate"].items(), key=lambda kv: -kv[1])[:5]
        lines.append(f"| {t['model']} | {t['unsolved']} | "
                     + ", ".join(f"{f} ({rate*100:.0f}%)" for f, rate in top) + " |")
    with open(MD, "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
