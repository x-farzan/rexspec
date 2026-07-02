"""Build one debugging instance: a buggy multi-module regex engine + grouped tests.

Bug selection is dynamic and self-validating: each candidate bug is planted alone
and kept only if it actually flips its feature's hidden group from pass to fail.
So every shipped bug is provably real and surfaced by the tests. The clean
(un-bugged) project is verified to pass every group, so "fix everything" is
reachable and scores 1.0.
"""

from __future__ import annotations

import random

from .dataset import build_corpus
from .engine.semantics import deviation_score, sample_params
from .project_gen import (BUG_CATALOG, SOURCE_FILES, bug_feature,
                          generate_project)
from .sandbox import grade_groups
from .testgen import build_groups

VERSION = "0.1.0"
__all__ = ["build_instance", "SOURCE_FILES"]

# Bias toward dialects that deviate from the regex prior, so the model's familiar
# fix is wrong. Gates are tuned so enough seeds survive per difficulty.
_MIN_DEVIATION = {"easy": 3, "medium": 4, "hard": 6}
_BUG_BUDGET = {"easy": (2, 4), "medium": (3, 6), "hard": (4, 8)}


def _hidden(groups: dict) -> dict:
    return {f: groups[f]["hidden"] for f in groups}


def build_instance(seed: int, difficulty: str, max_bugs: int | None = None,
                   min_bugs: int | None = None, min_deviation: int | None = None) -> dict | None:
    params = sample_params(seed, difficulty)
    _minb, _maxb = _BUG_BUDGET.get(difficulty, (5, 9))
    if min_bugs is None:
        min_bugs = _minb
    if max_bugs is None:
        max_bugs = _maxb
    if min_deviation is None:
        min_deviation = _MIN_DEVIATION.get(difficulty, 5)
    if deviation_score(params) < min_deviation:
        return None

    corpus = build_corpus(seed)
    groups = build_groups(params, corpus)
    if len(groups) < 3:
        return None  # not enough deviating features to be a good task

    hidden_all = _hidden(groups)

    # The clean project must pass every group (fix target is reachable, scores 1).
    clean = generate_project(params, corpus, [])
    clean_grade = grade_groups(clean, hidden_all)
    if clean_grade["n_passed"] != clean_grade["n_groups"]:
        return None  # generator/test mismatch for this dialect; skip it

    # Dynamic bug selection: keep bugs that actually break their own group.
    candidates = [b for b in BUG_CATALOG if bug_feature(b) in groups]
    surfacing = []
    for b in candidates:
        feat = bug_feature(b)
        g = grade_groups(generate_project(params, corpus, [b]),
                         {feat: groups[feat]["hidden"]})
        if not g["passed"][feat]:
            surfacing.append(b)
    if len(surfacing) < min_bugs:
        return None

    rng = random.Random(f"bugsel/{seed}/{difficulty}")
    rng.shuffle(surfacing)
    selected = surfacing[:max_bugs]

    buggy = generate_project(params, corpus, selected)
    base = grade_groups(buggy, hidden_all)
    if base["n_passed"] >= base["n_groups"]:
        return None  # bugs must break at least one group

    return {
        "example_id": f"{difficulty}-{seed:05d}",
        "seed": seed,
        "difficulty": difficulty,
        "params": params.to_dict(),
        "corpus": corpus,
        "buggy_files": buggy,
        "groups_public": {f: groups[f]["public"] for f in groups},
        "groups_hidden": hidden_all,
        "selected_bugs": selected,
        "bug_features": sorted({bug_feature(b) for b in selected}),
        "baseline_passing": [f for f, ok in base["passed"].items() if ok],
        "baseline_reward": round(base["reward"], 4),
        "stats": {
            "n_groups": clean_grade["n_groups"],
            "n_bugs": len(selected),
            "deviation_score": deviation_score(params),
            "features": list(groups.keys()),
        },
    }
