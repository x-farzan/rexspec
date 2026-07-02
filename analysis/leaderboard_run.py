"""Run a panel of models over a slice of the held-out eval set and record
rollouts. Resumable: existing (model, example, rollout) rows in the output file
are skipped, so an interrupted run can be re-invoked.

Auth uses the standard OpenAI-compatible env vars:
  OPENAI_API_KEY   (required)
  OPENAI_BASE_URL  (optional; e.g. an OpenRouter / provider gateway)

Example:
  OPENAI_API_KEY=sk-... python -m analysis.leaderboard_run \\
      --models gpt-4o-mini gpt-4o --n 4 -k 1
"""

from __future__ import annotations

import argparse
import json
import os

from analysis.agent import run_rollout

EVAL = os.path.join(os.path.dirname(__file__), "out", "eval_set.json")
OUT = os.path.join(os.path.dirname(__file__), "out", "rollouts.jsonl")


def _slice(data, n_per_diff):
    out, seen = [], {"easy": 0, "medium": 0, "hard": 0}
    for inst in data:
        d = inst["difficulty"]
        if seen[d] < n_per_diff:
            out.append(inst)
            seen[d] += 1
    return out


def _done(path):
    done = set()
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                try:
                    r = json.loads(line)
                    done.add((r["model"], r["example_id"], r["rollout"]))
                except Exception:
                    pass
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--n", type=int, default=4, help="instances per difficulty")
    ap.add_argument("-k", "--rollouts", type=int, default=1)
    ap.add_argument("--max-turns", type=int, default=40)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--plan", action="store_true",
                    help="print the rollout budget and exit (no API calls)")
    args = ap.parse_args()

    data = _slice(json.load(open(EVAL)), args.n)
    done = _done(OUT)
    if args.plan:
        total = len(args.models) * len(data) * args.rollouts
        remaining = total - sum(
            1 for m in args.models for inst in data for k in range(args.rollouts)
            if (m, inst["example_id"], k) in done)
        print("=== leaderboard run plan (dry run) ===")
        print(f"models      : {', '.join(args.models)}")
        print(f"tasks       : {len(data)} ({args.n}/difficulty)")
        print(f"rollouts    : {args.rollouts} each, up to {args.max_turns} turns")
        print(f"TOTAL       : {len(args.models)} x {len(data)} x {args.rollouts} = {total}")
        print(f"already done: {total - remaining}   REMAINING: {remaining}")
        print("review token/cost budget before running without --plan.")
        return

    from openai import OpenAI
    client = OpenAI(base_url=os.environ.get("OPENAI_BASE_URL") or None)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    total = len(args.models) * len(data) * args.rollouts
    step = 0
    with open(OUT, "a") as out:
        for model in args.models:
            for inst in data:
                for k in range(args.rollouts):
                    step += 1
                    key = (model, inst["example_id"], k)
                    if key in done:
                        continue
                    tag = f"[{step}/{total}] {model} {inst['example_id']} r{k}"
                    try:
                        r = run_rollout(inst, client, model,
                                        max_turns=args.max_turns,
                                        temperature=args.temperature)
                    except Exception as e:
                        print(f"{tag}  ERROR {type(e).__name__}: {e}")
                        continue
                    r["rollout"] = k
                    out.write(json.dumps(r) + "\n")
                    out.flush()
                    print(f"{tag}  reward={r['reward']:.3f} solved={r['solved']} "
                          f"edits={r['n_edits']} calls={r['n_tool_calls']}"
                          + (f" ERR={r['error']}" if r["error"] else ""))
    print(f"\nrollouts -> {OUT}")


if __name__ == "__main__":
    main()
