"""Calibrated model panel for the rexspec HUD taskset.

Drives a multi-model panel on HUD and produces the full report. It does NOT run
rollouts by itself unless you pass `run --go`; the default `plan` only prints the
runbook and exact rollout budget before any large paid run. This is the HUD-native
counterpart to `leaderboard_run.py` / `leaderboard_report.py` (which score models
through a plain OpenAI-compatible client instead).

Subcommands
-----------
  plan                 print the runbook (commands + rollout budget). DEFAULT.
  run  [--go]          execute `hud eval` per model with rate limiting.
  report --results F   aggregate a results JSON into the full report.

Results JSON schema (one object):
  {"model": {"gpt-5.5": [
      {"task_id": "hard-5000001", "difficulty": "hard",
       "features": ["quant_greedy", "dot_newline", ...],
       "rewards": [r1, r2, r3]}, ...], ...}}
pass@1 uses the FIRST rollout per task; best@k uses the max over the group; a task
is "solved" at reward == 1.0 (strict all-groups solve).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time

from analysis.stats import bootstrap_mean_ci, wilson

HERE = os.path.dirname(__file__)
OUT_DIR = os.path.join(HERE, "out")
ROOT = os.path.dirname(HERE)
TASKSET = "rexspec-eval"
SOLVE = 1.0 - 1e-9  # strict all-groups solve

# A frontier panel plus one cheap baseline; override with --models.
DEFAULT_MODELS = ["claude-opus-4-8", "claude-sonnet-4-6", "gpt-5.5", "claude-haiku-4-5"]


def _eval_set():
    p = os.path.join(ROOT, "eval_set.json")
    return json.load(open(p))["instances"] if os.path.exists(p) else []


def _ids(n_per_diff):
    """The first n_per_diff eval ids per difficulty (a calibration subset)."""
    rows, seen = [], {}
    for r in _eval_set():
        d = r["difficulty"]
        if seen.get(d, 0) < n_per_diff:
            rows.append(f"{d}-{r['seed']:05d}")
            seen[d] = seen.get(d, 0) + 1
    return rows


def cmd_plan(args):
    subset = _ids(args.calib_per_diff)
    n_tasks = len(_eval_set()) if args.all else len(subset)
    g, models = args.group_size, args.models
    print("=== rexspec - calibrated panel runbook ===\n")
    print(f"taskset    : {TASKSET}  (sync first: `hud sync tasks {TASKSET} tasks.py`)")
    print(f"models     : {', '.join(models)}")
    print(f"tasks      : {'all' if args.all else f'calibration subset ({n_tasks})'}")
    print(f"group_size : {g}  (for strict best@{g})")
    print(f"max_steps  : {args.max_steps}  (generous; bottleneck is correctness, not steps)")
    print(f"rate limit : 1 model at a time, {args.cooldown}s cooldown\n")
    total = len(models) * n_tasks * g
    print(f"TOTAL ROLLOUTS = {len(models)} x {n_tasks} x {g} = {total}")
    print("  -> review token/cost budget before launching.\n")
    print("Commands (after cost approval, or `panel.py run --go`):")
    suffix = "" if args.all else " --task-ids " + ",".join(subset)
    for m in models:
        print(f"  hud eval {TASKSET} {m} --remote --group-size {g} "
              f"--max-steps {args.max_steps}{' --all' if args.all else suffix} -y")
    print("\nThen: panel.py report --results <results.json>")


def cmd_run(args):
    if not args.go:
        print("DRY RUN - pass --go to actually launch rollouts. Showing plan:\n")
        return cmd_plan(args)
    subset = None if args.all else _ids(args.calib_per_diff)
    os.makedirs(OUT_DIR, exist_ok=True)
    jobs = {}
    for m in args.models:
        cmd = ["hud", "eval", TASKSET, m, "--remote", "--group-size",
               str(args.group_size), "--max-steps", str(args.max_steps), "-y"]
        cmd += ["--all"] if args.all else ["--task-ids", ",".join(subset)]
        print(f"\n>>> {' '.join(cmd)}")
        r = subprocess.run(cmd, capture_output=True, text=True)
        print(r.stdout[-2000:])
        print(r.stderr[-500:])
        jobs[m] = {"cmd": " ".join(cmd), "stdout_tail": r.stdout[-2000:]}
        with open(os.path.join(OUT_DIR, "panel_jobs.json"), "w") as f:
            json.dump(jobs, f, indent=2)
        if m != args.models[-1]:
            print(f"...cooldown {args.cooldown}s (rate limit)")
            time.sleep(args.cooldown)
    print("\njobs -> analysis/out/panel_jobs.json. Fetch per-task rewards into a "
          "results JSON, then: panel.py report --results <file>.")


def cmd_report(args):
    data = json.load(open(args.results))["model"]
    lines = ["# rexspec - calibrated panel report", "",
             "| model | n | mean reward (95% CI) | pass@1 (95% CI) | best@3 (95% CI) | "
             "best@5 (95% CI) |", "|---|---|---|---|---|---|"]
    per_model = {}
    for model, rows in data.items():
        pass1 = [1.0 if t["rewards"][0] >= SOLVE else 0.0 for t in rows]
        best3 = [1.0 if max(t["rewards"][:3]) >= SOLVE else 0.0 for t in rows]
        best5 = [1.0 if max(t["rewards"][:5]) >= SOLVE else 0.0 for t in rows]
        allrw = [r for t in rows for r in t["rewards"]]
        m_mean, m_lo, m_hi = bootstrap_mean_ci(allrw) if allrw else (0, 0, 0)
        _, p_lo, p_hi = wilson(int(sum(pass1)), len(pass1))
        _, b3_lo, b3_hi = wilson(int(sum(best3)), len(best3))
        _, b5_lo, b5_hi = wilson(int(sum(best5)), len(best5))
        lines.append(
            f"| {model} | {len(rows)} | {m_mean:.3f} ({m_lo:.2f}-{m_hi:.2f}) | "
            f"{sum(pass1)/len(pass1):.3f} ({p_lo:.2f}-{p_hi:.2f}) | "
            f"{sum(best3)/len(best3):.3f} ({b3_lo:.2f}-{b3_hi:.2f}) | "
            f"{sum(best5)/len(best5):.3f} ({b5_lo:.2f}-{b5_hi:.2f}) |")
        per_model[model] = rows

    lines += ["", "## Per-difficulty mean reward", "",
              "| model | easy | medium | hard |", "|---|---|---|---|"]
    for model, rows in per_model.items():
        cell = {}
        for d in ("easy", "medium", "hard"):
            rw = [r for t in rows if t.get("difficulty") == d for r in t["rewards"]]
            cell[d] = f"{sum(rw)/len(rw):.3f}" if rw else "-"
        lines.append(f"| {model} | {cell['easy']} | {cell['medium']} | {cell['hard']} |")

    lines += ["", "## Per-feature failure breakdown (unsolved tasks touching each feature)",
              "", "| model | top failing features |", "|---|---|"]
    for model, rows in per_model.items():
        fails = {}
        for t in rows:
            if sum(t["rewards"]) / len(t["rewards"]) < SOLVE:
                for f in t.get("features", []):
                    fails[f] = fails.get(f, 0) + 1
        top = sorted(fails.items(), key=lambda kv: -kv[1])[:5]
        lines.append(f"| {model} | " + ", ".join(f"{f} ({c})" for f, c in top) + " |")

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "panel_report.md")
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nwrote {out}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    for name in ("plan", "run"):
        p = sub.add_parser(name)
        p.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
        p.add_argument("--group-size", type=int, default=3)
        p.add_argument("--max-steps", type=int, default=50)
        p.add_argument("--all", action="store_true", help="all tasks (default: calibration subset)")
        p.add_argument("--calib-per-diff", type=int, default=5)
        p.add_argument("--cooldown", type=int, default=60)
        if name == "run":
            p.add_argument("--go", action="store_true", help="actually launch rollouts")
    pr = sub.add_parser("report")
    pr.add_argument("--results", required=True)
    args = ap.parse_args()
    if args.cmd == "run":
        cmd_run(args)
    elif args.cmd == "report":
        cmd_report(args)
    else:
        cmd_plan(args if args.cmd == "plan" else ap.parse_args(["plan"]))


if __name__ == "__main__":
    main()
