"""Feature-targeted pattern generation.

Each semantic feature has a generator that emits small regex patterns which
reliably exercise it. testgen.py runs each pattern under the dialect and under a
prior that differs only in that one feature; a pattern is kept for the feature's
group when flipping the feature alone changes the output (clean attribution) and
the full standard-`re` prior also disagrees (so the familiar fix fails).

The generators lean on character classes and anchors rather than specific
letters, so they discriminate regardless of the randomly generated corpus.
"""

from __future__ import annotations

import random
import re as _re

FEATURES = ("greedy", "brace", "dot_newline", "word_class", "ws_class",
            "class_neg", "anchor", "case", "alt", "search_mode",
            "overlap", "empty")

_WORD_CLASSES = (r"\w", "[a-z]", "[A-Za-z]", r"\S")


def _dedup(xs):
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _gen_greedy(rng, n):
    out = []
    for _ in range(n * 3):
        cls = rng.choice((r"\w", "[a-z]", ".", r"\S", r"\d"))
        out.append(cls + "+")
        out.append(cls + "{2,}")
        out.append(cls + "+" + rng.choice((r"\w", ".", "[a-z]")))
    return out


def _gen_brace(rng, n):
    out = []
    for _ in range(n * 3):
        cls = rng.choice((r"\w", "[a-z]", ".", r"\S"))
        lo = rng.randint(1, 2)
        hi = lo + rng.randint(2, 3)
        out.append(f"{cls}{{{lo},{hi}}}")
        out.append(f"{cls}{{{lo},{hi + 1}}}")
    return out


def _gen_dot_newline(rng, n):
    out = []
    for _ in range(n * 3):
        out.append("." + rng.choice(("+", "{2,}", "{3,}")))
        out.append(rng.choice((r"\w", "[a-z]")) + "." + rng.choice((r"\w", "[a-z]")))
        out.append(".+" + rng.choice((r"\w", "[a-z]", r"\d")))
    return out


def _gen_word_class(rng, n):
    out = []
    for _ in range(n * 3):
        out.append(r"\w+")
        out.append(r"\w{2,}")
        out.append(rng.choice((r"\d", "[a-z]")) + r"\w+")
        out.append(r"\w+" + rng.choice((r"\d", "[a-z]")))
        out.append(r"\W+")
    return out


def _gen_ws_class(rng, n):
    out = [r"\s", r"\s+", r"\s{1,2}", r"\S", r"\S+", r"\S{2,}", r"\S{1,3}",
           r"\s\S", r"\S\s", r"\w\S+", r"\S+\w"]
    for _ in range(n * 3):
        out.append(rng.choice((r"\w", "[a-z]")) + r"\s" + rng.choice((r"\w", "[a-z]")))
        out.append(r"\S" + rng.choice(("+", "{2,}", "{1,3}")))
    return out


def _gen_class_neg(rng, n):
    out = []
    for _ in range(n * 3):
        excl = rng.choice(("[^ ]", "[^0-9]", "[^a-z]", "[^_]", "[^ \t]"))
        out.append(excl + rng.choice(("+", "{2,}", "{3,}")))
    return out


def _gen_anchor(rng, n):
    out = []
    for _ in range(n * 3):
        cls = rng.choice(_WORD_CLASSES)
        out.append("^" + cls + rng.choice(("+", "", "{2,}")))
        out.append(cls + rng.choice(("+", "", "{2,}")) + "$")
    return out


def _gen_case(rng, n):
    out = ["[a-z]", "[a-z]+", "[a-z]{2,}", "[a-z]{1,3}", "[A-Z]", "[A-Z]+",
           "[A-Z]{2,}", "[a-c]+", "[x-z]+", "[A-C]+", "[a-m]+", "[a-z][a-z]"]
    for _ in range(n * 3):
        out.append(rng.choice(("[a-z]", "[A-Z]", "[a-c]", "[x-z]"))
                   + rng.choice(("+", "{2,}", "{1,3}")))
    return out


def _gen_alt(rng, n):
    out = []
    for _ in range(n * 3):
        c = rng.choice((r"\w", "[a-z]", r"\d", "."))
        out.append(f"{c}|{c}{c}")
        out.append(f"{c}{c}|{c}")
        out.append(f"{c}|{c}{c}|{c}{c}{c}")
    return out


def _gen_search_mode(rng, n):
    out = [r"\w+", r"[a-z]+", r"\d+", r"\S+", r"\w{2,}", r"[a-z]{2,}",
           r"\w", r"[a-z]", r"\d", r".", r"[A-Za-z]+"]
    for _ in range(n * 3):
        cls = rng.choice(_WORD_CLASSES + (r"\d",))
        out.append(cls + rng.choice(("+", "{2,}", "{1,3}")))
    return out


def _gen_overlap(rng, n):
    out = []
    for _ in range(n * 3):
        c = rng.choice((r"\w", ".", "[a-z]", r"\S"))
        out.append(c + c)
        out.append(c + c + c)
    return out


def _gen_empty(rng, n):
    out = [r"\w*", r"\d*", r"[a-z]*", r"[A-Z]*", r"[0-9]*", r"\s*", r"\S*",
           r"[a-c]*", r"[x-z]*", r".*", r"\w*\d", r"\d*[a-z]"]
    for _ in range(n * 2):
        cls = rng.choice((r"\w", "[a-z]", r"\d", r"\s", "[0-9]", r"\S"))
        out.append(cls + "*")
    return out


_GENERATORS = {
    "greedy": _gen_greedy,
    "brace": _gen_brace,
    "dot_newline": _gen_dot_newline,
    "word_class": _gen_word_class,
    "ws_class": _gen_ws_class,
    "class_neg": _gen_class_neg,
    "anchor": _gen_anchor,
    "case": _gen_case,
    "alt": _gen_alt,
    "search_mode": _gen_search_mode,
    "overlap": _gen_overlap,
    "empty": _gen_empty,
}

# Which single semantic field each feature flips (for the isolation check).
FEATURE_FIELD = {
    "greedy": "quant_greedy",
    "brace": "brace_upper",
    "dot_newline": "dot_newline",
    "word_class": "word_underscore",
    "ws_class": "ws_class",
    "class_neg": "class_negation",
    "anchor": "anchor_mode",
    "case": "case",
    "alt": "alt_pref",
    "search_mode": "search_mode",
    "overlap": "overlap",
    "empty": "empty_match",
}


def feature_patterns(feature: str, rng: random.Random, n: int) -> list[str]:
    return _dedup(_GENERATORS[feature](rng, n))


# --- non-discriminating public pool -----------------------------------------
# A broad pool of ordinary patterns. testgen keeps the subset whose output under
# this instance's dialect equals the standard-`re` prior, i.e. patterns where the
# deviation does NOT surface. Those become the PUBLIC feedback tests: a familiar
# (standard-regex) fix passes every one of them, so the visible test loop never
# reveals the dialect's deviations - the agent has to read the spec.
_POOL_CLASSES = (r"\w", r"\d", r"\s", r"\S", r"\W", "[a-z]", "[A-Z]", "[0-9]",
                 "[a-c]", "[x-z]", "[^ ]", "[^0-9]", ".")
_POOL_QUANTS = ("", "+", "*", "?", "{2}", "{2,}", "{1,3}", "{2,4}")
_POOL_ANCHORS = (("", ""), ("^", ""), ("", "$"), ("^", "$"))


def _corpus_literals(corpus: str, limit: int = 40) -> list[str]:
    seen, out = set(), []
    for w in _re.split(r"\W+", corpus):
        if 1 <= len(w) <= 5 and w not in seen:
            seen.add(w)
            out.append(w)
    return out[:limit]


def nondisc_pool(corpus: str, rng: random.Random, n: int = 400) -> list[str]:
    """A varied pool of ordinary patterns (corpus literals, simple classes with
    quantifiers, optional anchors) to be filtered down to the non-discriminating
    ones by testgen."""
    lits = _corpus_literals(corpus)
    seen, pool = set(), []
    for _ in range(n):
        if rng.random() < 0.35 and lits:
            base = rng.choice(lits)
        else:
            base = rng.choice(_POOL_CLASSES) + rng.choice(_POOL_QUANTS)
        pre, suf = rng.choice(_POOL_ANCHORS)
        pat = pre + base + suf
        if pat not in seen:
            seen.add(pat)
            pool.append(pat)
    return pool


def sample_patterns(seed: int, n: int = 10) -> list[str]:
    """A varied set of valid patterns (for the spec's worked examples)."""
    rng = random.Random(f"worked/{seed}")
    pool = []
    for feat in FEATURES:
        pool.extend(feature_patterns(feat, rng, 2))
    rng.shuffle(pool)
    return _dedup(pool)[:n]
