"""Contamination / originality receipt.

Three properties, all checked automatically over the held-out set:

1. Visible/hidden isolation: within an instance, the public (visible) patterns are
   disjoint from the hidden (scored) patterns, and no hidden pattern text leaks
   into the visible SPEC.md. So nothing an agent can read reveals a hidden answer.

2. No global answer key: the SAME pattern text can appear in different instances,
   but its correct output depends on that instance's sampled dialect and corpus.
   We measure how often a recurring pattern has more than one correct output
   across instances; high ambiguity means a memorized table does not transfer.

3. Freshness: instances are procedurally generated, so the dialects (and thus the
   answer keys) are near-all distinct. There is no fixed corpus to have leaked
   into pre-training; the domain (a shifted-semantics regex dialect) is original
   to this environment.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict

EVAL = os.path.join(os.path.dirname(__file__), "out", "eval_set.json")
OUT = os.path.join(os.path.dirname(__file__), "out", "contamination.json")
MD = os.path.join(os.path.dirname(__file__), "out", "contamination.md")


def main():
    data = json.load(open(EVAL))
    n = len(data)

    # 1. visible/hidden isolation
    overlap_violations, spec_leaks = 0, 0
    for inst in data:
        pub = {p for g in inst["groups_public"].values() for p, _ in g}
        hid = {p for g in inst["groups_hidden"].values() for p, _ in g}
        overlap_violations += len(pub & hid)
        spec = inst["buggy_files"].get("rex/SPEC.md", "")
        # worked examples in the spec must not coincide with any hidden pattern
        spec_leaks += sum(1 for p in hid if ("\n    " + repr(p) + "\n") in spec)

    # 2. no global answer key
    outputs_by_pat = defaultdict(set)
    votes = defaultdict(lambda: defaultdict(int))
    occ = defaultdict(int)
    for inst in data:
        for g in inst["groups_hidden"].values():
            for p, out in g:
                outputs_by_pat[p].add(out)
                votes[p][out] += 1
                occ[p] += 1
    recurring = [p for p, c in occ.items() if c > 1]
    ambiguous = [p for p in recurring if len(outputs_by_pat[p]) > 1]
    amb_rate = (len(ambiguous) / len(recurring)) if recurring else 1.0

    # Global-answer-key attack: answer every pattern with its most common output
    # across the whole set, then score each instance. If a single global table
    # could solve instances, this reward would be high.
    majority = {p: max(v.items(), key=lambda kv: kv[1])[0] for p, v in votes.items()}
    key_rewards = []
    for inst in data:
        groups = inst["groups_hidden"]
        npass = sum(all(majority[p] == out for p, out in g) for g in groups.values())
        key_rewards.append(npass / len(groups))
    global_key_reward = sum(key_rewards) / n

    # 3. freshness: distinct dialects
    dialects = {json.dumps(inst["params"], sort_keys=True) for inst in data}
    distinct_rate = len(dialects) / n

    print(f"Contamination / originality receipt over {n} instances\n")
    print("1. Visible/hidden isolation")
    print(f"   public/hidden pattern overlaps: {overlap_violations}  (want 0)")
    print(f"   hidden patterns leaked into SPEC.md: {spec_leaks}  (want 0)")
    print("\n2. No global answer key")
    print(f"   recurring patterns (seen in >1 instance): {len(recurring)}")
    print(f"   of those, ambiguous (>1 correct output): {len(ambiguous)}  "
          f"({amb_rate*100:.1f}%)")
    print(f"   global majority-vote answer key solves: {global_key_reward*100:.1f}% "
          f"mean reward  (want low; baseline ~15%)")
    print("\n3. Freshness")
    print(f"   distinct sampled dialects: {len(dialects)}/{n}  ({distinct_rate*100:.1f}%)")

    receipt = {
        "n": n, "overlap_violations": overlap_violations, "spec_leaks": spec_leaks,
        "recurring_patterns": len(recurring), "ambiguous_patterns": len(ambiguous),
        "ambiguous_rate": amb_rate, "global_key_reward": global_key_reward,
        "distinct_dialects": len(dialects), "distinct_rate": distinct_rate,
    }
    with open(OUT, "w") as f:
        json.dump(receipt, f, indent=2)
    with open(MD, "w") as f:
        f.write("\n".join([
            "# Contamination / originality receipt - rexspec", "",
            f"Over {n} held-out instances:", "",
            "| check | value | want |",
            "|---|---|---|",
            f"| public/hidden pattern overlaps | {overlap_violations} | 0 |",
            f"| hidden patterns leaked into SPEC.md | {spec_leaks} | 0 |",
            f"| recurring patterns (seen in >1 instance) | {len(recurring)} | - |",
            f"| ambiguous recurring (>1 correct output) | {len(ambiguous)} ({amb_rate*100:.1f}%) | high |",
            f"| global majority-vote answer key reward | {global_key_reward*100:.1f}% | low (~baseline) |",
            f"| distinct sampled dialects | {len(dialects)}/{n} ({distinct_rate*100:.1f}%) | ~100% |",
            "", "A memorized (pattern -> output) table does not transfer: the correct "
            "output depends on the instance's procedurally sampled dialect and corpus.",
        ]) + "\n")
    ok = (overlap_violations == 0 and spec_leaks == 0 and global_key_reward < 0.35
          and distinct_rate > 0.95)
    print(f"\nRESULT: {'PASS' if ok else 'REVIEW'}   receipts -> {OUT} , {MD}")


if __name__ == "__main__":
    main()
