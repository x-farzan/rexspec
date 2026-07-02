"""Build a validated, held-out evaluation set.

Instances come from a seed range disjoint from the training range used in
environment.load_environment (which starts at 0 and 1_000_000). Each instance is
re-validated: the clean fix scores 1.0 and the buggy start scores < 1.0. Metadata
records the deviating rules and the seeded bugs so downstream reports can attribute
behaviour.
"""

from __future__ import annotations

import argparse
import json
import os

from rexspec.engine.semantics import (SemanticParams, deviation_score,
                                       prior_params)
from rexspec.instance import build_instance
from rexspec.project_gen import generate_project
from rexspec.sandbox import grade_groups

OUT = os.path.join(os.path.dirname(__file__), "out", "eval_set.json")
MD = os.path.join(os.path.dirname(__file__), "out", "eval_set.md")
# A lightweight (seed, difficulty) list at the repo root, for the HUD taskset.
LIGHT = os.path.join(os.path.dirname(__file__), os.pardir, "eval_set.json")
EVAL_SEED_BASE = 5_000_000   # disjoint from train (0..) and env-eval (1_000_000..)

_PRIOR = prior_params()
_DEV_PHRASE = {
    "quant_greedy": "quantifier greediness",
    "brace_upper": "{n,m} upper bound",
    "dot_newline": "dot vs newline",
    "word_underscore": "\\w underscore membership",
    "ws_class": "\\s whitespace set",
    "class_negation": "negated-class newline handling",
    "anchor_mode": "^/$ anchor scope",
    "search_mode": "search mode",
    "case": "case sensitivity",
    "alt_pref": "alternation preference",
    "overlap": "match overlap",
    "empty_match": "empty-match reporting",
}


def _deviations(params: SemanticParams) -> list:
    """Human phrases for the rules where this dialect departs from Python `re`."""
    out = []
    for field, label in _DEV_PHRASE.items():
        dv, pv = getattr(params, field), getattr(_PRIOR, field)
        if dv != pv:
            out.append(f"{label} (dialect={dv}, standard={pv})")
    return out


def _grade(files, inst):
    src = {k: v for k, v in files.items() if k.endswith(".py")}
    src["rex/params.json"] = json.dumps(inst["params"])
    src["rex/corpus.json"] = json.dumps({"text": inst["corpus"]})
    return grade_groups(src, inst["groups_hidden"])["reward"]


def build(n_per_difficulty: int = 17) -> list:
    out = []
    for diff in ("easy", "medium", "hard"):
        made, seed = 0, EVAL_SEED_BASE
        while made < n_per_difficulty:
            inst = build_instance(seed, diff)
            seed += 1
            if inst is None:
                continue
            params = SemanticParams.from_dict(inst["params"])
            gold = _grade(generate_project(params, inst["corpus"], []), inst)
            buggy = _grade(inst["buggy_files"], inst)
            if gold != 1.0 or buggy >= 1.0:
                continue  # must be solvable and non-trivial
            inst["gold_reward"] = gold
            inst["deviation_score"] = deviation_score(params)
            out.append(inst)
            made += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=17, help="instances per difficulty")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    data = build(args.n)
    with open(OUT, "w") as f:
        json.dump(data, f)
    with open(LIGHT, "w") as f:
        json.dump({"instances": [{"seed": d["seed"], "difficulty": d["difficulty"]}
                                 for d in data]}, f, indent=2)
    _write_md(data)
    n = len(data)
    gold_ok = sum(1 for d in data if d["gold_reward"] == 1.0)
    buggy_lt = sum(1 for d in data if d["baseline_reward"] < 1.0)
    diffs = {}
    for d in data:
        diffs[d["difficulty"]] = diffs.get(d["difficulty"], 0) + 1
    print(f"eval set: {n} instances -> {OUT}")
    print(f"  by difficulty: {diffs}")
    print(f"  gold==1.0: {gold_ok}/{n}   buggy<1.0: {buggy_lt}/{n}")
    print(f"  avg groups: {sum(d['stats']['n_groups'] for d in data)/n:.1f}   "
          f"avg bugs: {sum(d['stats']['n_bugs'] for d in data)/n:.1f}   "
          f"avg deviation: {sum(d['deviation_score'] for d in data)/n:.1f}")
    print(f"  receipts -> {OUT} , {MD} , {os.path.abspath(LIGHT)}")


def _write_md(data):
    n = len(data)
    counts = {}
    for d in data:
        counts[d["difficulty"]] = counts.get(d["difficulty"], 0) + 1
    lines = [
        f"# rexspec - validated eval set ({n} held-out instances)", "",
        f"{n} instances (" + ", ".join(f"{k}:{v}" for k, v in sorted(counts.items()))
        + "), each validated: gold = 1.000, do-nothing < 1.0. Seeds are held out "
        f"(base {EVAL_SEED_BASE}), disjoint from training (0..) and the env eval split "
        "(1,000,000..). Regenerate with `python -m analysis.make_eval_set`.", "",
        "| id | diff | seed | bugs | feature groups | baseline | gold | expected hard part |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for d in data:
        params = SemanticParams.from_dict(d["params"])
        feats = ", ".join(d["stats"]["features"])
        devs = "; ".join(_deviations(params))
        hard = (f"familiar (Python re) fix is wrong on {devs}; "
                f"{d['stats']['n_bugs']} bugs across {d['stats']['n_groups']} feature "
                f"groups; do-nothing baseline {d['baseline_reward']:.2f}")
        lines.append(f"| {d['example_id']} | {d['difficulty']} | {d['seed']} | "
                     f"{d['stats']['n_bugs']} | {feats} | {d['baseline_reward']:.3f} | "
                     f"{d['gold_reward']:.2f} | {hard} |")
    with open(MD, "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
