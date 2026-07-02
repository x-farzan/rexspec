"""Feature-targeted test generation with an adversarial public/hidden split.

For every semantic feature that DEVIATES from the standard-`re` prior we build a
HIDDEN scoring group and a PUBLIC feedback group, deliberately split against the
test-iteration loop (the "contraspec" trap):

  - hidden (scoring) patterns are DISCRIMINATING: the dialect disagrees with the
    standard prior, and flipping ONLY this feature back to its prior value changes
    the output. So a familiar "just write normal regex" fix fails every hidden
    test, and each hidden group is cleanly attributable to its own feature's bug.
  - public (feedback) patterns are NON-DISCRIMINATING: the dialect and the
    standard prior AGREE on them. A familiar fix passes every public test, so the
    visible `run_tests` loop never reveals the deviation. The agent cannot iterate
    its way to the dialect from feedback; it has to read and internalise SPEC.md.

Net effect: gold (the true dialect) passes both splits, so the task stays
solvable and the verifier stays sound, but a model that trusts its prior sails
through the public tests and still scores 0 on the hidden split.

All patterns are globally de-duplicated across groups and splits, so no pattern
is public in one place and hidden in another, and worked-example patterns from
SPEC.md are excluded from every scored set.
"""

from __future__ import annotations

import random

from .engine.oracle import evaluate
from .engine.patterngen import (FEATURE_FIELD, FEATURES, feature_patterns,
                                nondisc_pool, sample_patterns)
from .engine.semantics import (SemanticParams, flip_to_prior, prior_params)

_PRIOR = prior_params()

# Worked-example patterns appear in SPEC.md; exclude them from every scored set
# so grading measures generalisation, not echoing the spec.
_WORKED = set(sample_patterns(seed=99999, n=12))

_MIN_HIDDEN = 4
_MIN_GROUPS = 3


def build_groups(params: SemanticParams, corpus: str,
                 n_public: int = 2, n_hidden: int = 8) -> dict:
    """Return {feature: {"public": [...], "hidden": [...]}} for every deviating
    feature, with discriminating hidden tests and non-discriminating public
    feedback tests (see the module docstring)."""
    used = set(_WORKED)

    # 1) Discriminating HIDDEN groups per deviating feature. While scanning the
    #    feature's own generator we also stash any non-discriminating patterns it
    #    produces (feature-relevant public feedback where available).
    hidden_by_feat: dict[str, list] = {}
    feat_nondisc: dict[str, list] = {}
    for feat in FEATURES:
        field = FEATURE_FIELD[feat]
        if getattr(params, field) == getattr(_PRIOR, field):
            continue  # this feature does not deviate; nothing to discriminate
        prior_f = flip_to_prior(params, field)
        rng = random.Random(f"grp/{params.seed}/{params.difficulty}/{feat}")
        cands = feature_patterns(feat, rng, 12 * (n_public + n_hidden))

        disc, nondisc = [], []
        for pat in cands:
            if pat in used:
                continue
            out = evaluate(pat, params, corpus)
            if out == params.error_token:
                continue
            prior_out = evaluate(pat, _PRIOR, corpus)
            if out != prior_out:
                if out == evaluate(pat, prior_f, corpus):
                    continue  # flipping F alone does not change it
                disc.append((pat, out))
                used.add(pat)
            else:
                nondisc.append((pat, out))
                used.add(pat)

        if len(disc) < _MIN_HIDDEN:
            for pat, _ in disc + nondisc:
                used.discard(pat)  # release; feature is dropped
            continue
        hidden_by_feat[feat] = disc[:n_hidden]
        feat_nondisc[feat] = nondisc

    if len(hidden_by_feat) < _MIN_GROUPS:
        return {}

    # 2) NON-DISCRIMINATING public feedback. Draw from a broad pool of ordinary
    #    patterns and keep those where the dialect agrees with the standard prior.
    rng = random.Random(f"pub/{params.seed}/{params.difficulty}")
    broad_nondisc = []
    for pat in nondisc_pool(corpus, rng):
        if pat in used:
            continue
        out = evaluate(pat, params, corpus)
        if out == params.error_token:
            continue
        if out != evaluate(pat, _PRIOR, corpus):
            continue  # must be non-discriminating (familiar fix passes it)
        broad_nondisc.append((pat, out))
        used.add(pat)

    # 3) Assemble each feature's public set: its own non-discriminating patterns
    #    first (feature-relevant), then top up from the broad pool.
    feats = list(hidden_by_feat.keys())
    bi = 0
    groups = {}
    for feat in feats:
        pub = list(feat_nondisc.get(feat, []))[:n_public]
        while len(pub) < n_public and bi < len(broad_nondisc):
            pub.append(broad_nondisc[bi])
            bi += 1
        groups[feat] = {
            "public": [[p, o] for p, o in pub],
            "hidden": [[p, o] for p, o in hidden_by_feat[feat]],
        }
    return groups
