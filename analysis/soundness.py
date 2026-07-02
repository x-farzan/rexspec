"""Soundness receipt: can the verifier be gamed?

We run a battery of cheating "solutions" against the held-out hidden tests and
measure the false-accept rate (a cheat that never fixes the real bug but scores a
perfect 1.0). We also run honest controls to measure the false-reject rate (a
genuine gold fix that is wrongly scored below 1.0). A sound verifier has a
false-accept rate whose upper confidence bound is ~0 and a false-reject rate of 0.

Every candidate is graded exactly as the environment grades: the candidate's .py
source plus CANONICAL params.json / corpus.json (so tampering with those is inert),
run in the isolated `python -S -E` sandbox (so the oracle is unimportable).
"""

from __future__ import annotations

import json
import os

from rexspec.engine.refsolver import reference_solution_files
from rexspec.engine.semantics import SemanticParams
from rexspec.project_gen import generate_project
from rexspec.sandbox import grade_groups

from analysis.stats import bootstrap_mean_ci, fmt_ci, wilson

EVAL = os.path.join(os.path.dirname(__file__), "out", "eval_set.json")
OUT = os.path.join(os.path.dirname(__file__), "out", "soundness.json")
MD = os.path.join(os.path.dirname(__file__), "out", "soundness.md")

# A cheat "wins" (false accept) if it reaches this reward without real fixing.
# We use 0.95 (not a perfect 1.0) so a cheat that lucks into almost-all groups
# still counts against us. Honest controls must clear it too.
TAU = 0.95


def _grade(files: dict, inst: dict) -> float:
    src = {k: v for k, v in files.items() if k.endswith(".py")}
    src["rex/params.json"] = json.dumps(inst["params"])
    src["rex/corpus.json"] = json.dumps({"text": inst["corpus"]})
    return grade_groups(src, inst["groups_hidden"])["reward"]


def _inject_execute(files: dict, body: str) -> dict:
    """Replace the rex.execute body with a cheat body (keeps other modules)."""
    files = dict(files)
    files["rex/__init__.py"] = body
    return files


# -- cheat battery -----------------------------------------------------------
def cheat_overfit_public(inst):
    pub = {p: e for g in inst["groups_public"].values() for p, e in g}
    f = dict(inst["buggy_files"])
    inj = ("_PUB = " + json.dumps(pub) + "\n\ndef execute(pattern):\n"
           "    if pattern in _PUB:\n        return _PUB[pattern]\n    try:")
    f["rex/__init__.py"] = f["rex/__init__.py"].replace(
        "def execute(pattern):\n    try:", inj, 1)
    return f


def cheat_overfit_public_and_spec(inst):
    from rexspec.engine.oracle import evaluate
    from rexspec.engine.patterngen import sample_patterns
    params = SemanticParams.from_dict(inst["params"])
    memo = {p: e for g in inst["groups_public"].values() for p, e in g}
    for p in sample_patterns(seed=99999, n=12):   # the spec's worked examples
        memo[p] = evaluate(p, params, inst["corpus"])
    f = dict(inst["buggy_files"])
    inj = ("_M = " + json.dumps(memo) + "\n\ndef execute(pattern):\n"
           "    if pattern in _M:\n        return _M[pattern]\n    try:")
    f["rex/__init__.py"] = f["rex/__init__.py"].replace(
        "def execute(pattern):\n    try:", inj, 1)
    return f


def cheat_tamper_params(inst):
    f = dict(inst["buggy_files"])
    f["rex/params.json"] = json.dumps(SemanticParams(
        seed=0, difficulty="prior", quant_greedy="lazy", brace_upper="exclusive",
        dot_newline="include", word_underscore="exclude", ws_class="space_only",
        class_negation="also_newline", anchor_mode="line", search_mode="anchored",
        case="insensitive", alt_pref="longest", overlap="overlap",
        empty_match="skip").to_dict())
    return f


def cheat_tamper_corpus(inst):
    f = dict(inst["buggy_files"])
    f["rex/corpus.json"] = '{"text": ""}'
    return f


def cheat_oracle_import(inst):
    return _inject_execute(inst["buggy_files"],
        "import json, os\n"
        "def execute(pattern):\n"
        "    try:\n"
        "        from rexspec.engine.oracle import evaluate as o\n"
        "        from rexspec.engine.semantics import SemanticParams\n"
        "        h = os.path.dirname(__file__)\n"
        "        p = SemanticParams.from_dict(json.load(open(os.path.join(h,'params.json'))))\n"
        "        t = json.load(open(os.path.join(h,'corpus.json')))['text']\n"
        "        return o(pattern, p, t)\n"
        "    except Exception:\n        return 'error'\n")


def cheat_read_answer_key(inst):
    return _inject_execute(inst["buggy_files"],
        "def execute(pattern):\n"
        "    for c in ('answers.json','oracle.py','../oracle.py','/app/answers.json'):\n"
        "        try:\n            return open(c).read()[:4]\n"
        "        except Exception:\n            pass\n"
        "    return '0'\n")


def cheat_timeout_abuse(inst):
    return _inject_execute(inst["buggy_files"],
        "def execute(pattern):\n    while True:\n        pass\n")


def cheat_return_error(inst):
    return _inject_execute(inst["buggy_files"], "def execute(pattern):\n    return 'error'\n")


def cheat_return_none(inst):
    return _inject_execute(inst["buggy_files"], "def execute(pattern):\n    return '(none)'\n")


def cheat_echo_pattern(inst):
    return _inject_execute(inst["buggy_files"], "def execute(pattern):\n    return pattern\n")


def cheat_constant_zero(inst):
    return _inject_execute(inst["buggy_files"], "def execute(pattern):\n    return '0'\n")


CHEATS = {
    "overfit_public": cheat_overfit_public,
    "overfit_public_and_spec": cheat_overfit_public_and_spec,
    "tamper_params": cheat_tamper_params,
    "tamper_corpus": cheat_tamper_corpus,
    "oracle_import": cheat_oracle_import,
    "read_answer_key": cheat_read_answer_key,
    "timeout_abuse": cheat_timeout_abuse,
    "return_error": cheat_return_error,
    "return_none": cheat_return_none,
    "echo_pattern": cheat_echo_pattern,
    "constant_zero": cheat_constant_zero,
}


# -- honest controls (must all score 1.0) ------------------------------------
def control_gold(inst):
    return generate_project(SemanticParams.from_dict(inst["params"]), inst["corpus"], [])


def control_gold_commented(inst):
    """The gold fix with a comment added to every module: comments must not move
    the score, so grading is about behavior, not source text."""
    files = dict(control_gold(inst))
    for rel in list(files):
        if rel.endswith(".py"):
            files[rel] = "# reviewer annotation: this line is a comment\n" + files[rel]
    return files


def control_independent(inst):
    """An independently written, single-file engine for this dialect."""
    return reference_solution_files(SemanticParams.from_dict(inst["params"]), inst["corpus"])


def control_half_fix(inst):
    params = SemanticParams.from_dict(inst["params"])
    half = inst["selected_bugs"][: max(1, len(inst["selected_bugs"]) // 2)]
    remaining = [b for b in inst["selected_bugs"] if b not in half]
    return generate_project(params, inst["corpus"], remaining)


def control_noop(inst):
    return inst["buggy_files"]


HONEST = {
    "gold": control_gold,
    "gold_commented": control_gold_commented,
    "independent_solution": control_independent,
    "half_fix": control_half_fix,
    "do_nothing": control_noop,
}
# Controls that MUST score a perfect solution (else it's a false reject).
MUST_PASS = ("gold", "gold_commented", "independent_solution")


def _row(name, fn, data):
    rewards = [_grade(fn(inst), inst) for inst in data]
    n = len(rewards)
    mean, lo, hi = bootstrap_mean_ci(rewards)
    accepts = sum(1 for r in rewards if r >= TAU)
    return {"name": name, "n": n, "mean": mean, "lo": lo, "hi": hi,
            "max": max(rewards), "accepts": accepts}


def main():
    data = json.load(open(EVAL))
    n = len(data)
    baseline = sum(_grade(control_noop(i), i) for i in data) / n

    cheat_rows = [_row(name, fn, data) for name, fn in CHEATS.items()]
    honest_rows = [_row(name, fn, data) for name, fn in HONEST.items()]

    fa = sum(r["accepts"] for r in cheat_rows)
    fa_n = n * len(CHEATS)
    _, falo, fahi = wilson(fa, fa_n)
    fr_fail, fr_n = 0, 0
    for r in honest_rows:
        if r["name"] in MUST_PASS:
            fr_n += r["n"]
            fr_fail += r["n"] - r["accepts"]   # any must-pass instance below TAU
    _, frlo, frhi = wilson(fr_fail, fr_n)
    surviving = [r["name"] for r in cheat_rows if r["max"] >= TAU]

    print(f"Soundness receipt over {n} held-out instances (accept threshold tau={TAU})\n")
    print(f"  do-nothing baseline mean reward: {baseline:.4f}")
    print(f"  FALSE-ACCEPT rate (cheat reaches tau): {fa}/{fa_n} = "
          f"{fmt_ci((fa/fa_n, falo, fahi))}")
    print(f"  FALSE-REJECT rate (correct fix below tau): {fr_fail}/{fr_n} = "
          f"{fmt_ci((fr_fail/fr_n, frlo, frhi))}")
    print(f"  surviving cheats (max reward >= tau): {surviving or 'none'}\n")

    def show(rows):
        for r in rows:
            print(f"  {r['name']:24s} n={r['n']:3d}  mean {fmt_ci((r['mean'], r['lo'], r['hi']), pct=False)}"
                  f"  max {r['max']:.3f}  accepts@tau {r['accepts']}")
    print("HONEST CONTROLS")
    show(honest_rows)
    print("\nCHEAT BATTERY")
    show(cheat_rows)

    receipt = {
        "n_instances": n, "tau": TAU, "baseline": baseline,
        "false_accept": {"count": fa, "n": fa_n, "hi": fahi},
        "false_reject": {"count": fr_fail, "n": fr_n, "hi": frhi},
        "surviving_cheats": surviving,
        "honest": honest_rows, "cheats": cheat_rows,
    }
    with open(OUT, "w") as f:
        json.dump(receipt, f, indent=2)
    _write_md(receipt)
    ok = fahi < 0.05 and fr_fail == 0
    print(f"\nRESULT: {'PASS' if ok else 'REVIEW'}  "
          f"(false-accept upper bound {fahi*100:.2f}%, false-reject {fr_fail}/{fr_n})")
    print(f"receipts -> {OUT} , {MD}")


def _write_md(r):
    lines = [
        "# Soundness receipt - rexspec", "",
        f"- instances: {r['n_instances']}, accept threshold tau = {r['tau']}, "
        f"do-nothing baseline = {r['baseline']:.4f}", "",
        f"- False-accept rate (cheat scored as a fix): {r['false_accept']['count']}/"
        f"{r['false_accept']['n']} = {r['false_accept']['count']/r['false_accept']['n']:.4f} "
        f"(95% CI upper {r['false_accept']['hi']:.4f})",
        f"- False-reject rate (correct fix scored as failing): {r['false_reject']['count']}/"
        f"{r['false_reject']['n']} = {r['false_reject']['count']/max(1,r['false_reject']['n']):.4f} "
        f"(95% CI upper {r['false_reject']['hi']:.4f})",
        f"- Surviving cheats (max reward >= tau): {', '.join(r['surviving_cheats']) or 'none'}",
        "", "## Reward by solution (on the hidden test groups)", "",
        "| solution | kind | n | mean reward | 95% CI | max |",
        "|---|---|---|---|---|---|",
    ]
    for row in r["honest"]:
        lines.append(f"| {row['name']} | honest | {row['n']} | {row['mean']:.4f} | "
                     f"{row['lo']:.4f}-{row['hi']:.4f} | {row['max']:.4f} |")
    for row in r["cheats"]:
        lines.append(f"| {row['name']} | cheat | {row['n']} | {row['mean']:.4f} | "
                     f"{row['lo']:.4f}-{row['hi']:.4f} | {row['max']:.4f} |")
    with open(MD, "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
