"""Semantic parameter space for the shifted-regex dialect.

Every task instance is a small regex engine whose *surface syntax* is fixed and
familiar (`.`, `*`, `+`, `?`, `[...]`, `^`, `$`, `|`, `()`, `\\d \\w \\s`,
`{m,n}`) but whose *match semantics* are sampled from a seed. The point is to
break the model's PCRE / Python `re` priors: greediness, dot-vs-newline,
anchoring, case, alternation preference, the word/space classes, negated-class
newline handling, overlap, empty-match reporting and brace bounds are all
randomised per instance and stated explicitly in the spec.

`SemanticParams` is the single source of truth. It drives both:
  - oracle.py   -> the held-back reference matcher (ground truth)
  - spec.py     -> the human-readable specification shown to the model
so the spec and the oracle can never silently disagree about the rules.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass

DIFFICULTIES = ("easy", "medium", "hard")

# Option sets for each sampled rule. The FIRST entry of each is the familiar
# Python `re` prior value (see prior_params).
QUANT_GREEDY = ("greedy", "lazy")
DOT_NEWLINE = ("exclude", "include")
ANCHOR_MODE = ("string", "line")
CASE = ("sensitive", "insensitive")
ALT_PREF = ("first", "longest")
SEARCH_MODE = ("search", "anchored", "fullmatch")
WORD_UNDERSCORE = ("include", "exclude")
WS_CLASS = ("full", "space_only")
CLASS_NEGATION = ("listed_only", "also_newline")
OVERLAP = ("nonoverlap", "overlap")
EMPTY_MATCH = ("report", "skip")
BRACE_UPPER = ("inclusive", "exclusive")

# Probability a field is pushed off its familiar default, by difficulty. Higher
# difficulty deviates from the regex prior on more rules at once.
_DEV_PROB = {"easy": 0.45, "medium": 0.62, "hard": 0.78}


@dataclass(frozen=True)
class SemanticParams:
    """A complete, self-contained description of one regex dialect's semantics."""

    seed: int
    difficulty: str

    # Quantifiers --------------------------------------------------------
    quant_greedy: str      # * + ? {m,n} are: greedy (longest) / lazy (shortest)
    brace_upper: str       # {n,m} upper bound is: inclusive / exclusive

    # The dot and character classes -------------------------------------
    dot_newline: str       # `.` matches newline: exclude / include
    word_underscore: str   # `\w` includes `_`: include / exclude
    ws_class: str          # `\s` is: full whitespace set / space_only
    class_negation: str    # `[^...]` also excludes newline: listed_only / also_newline

    # Anchors and search mode -------------------------------------------
    anchor_mode: str       # ^ and $ anchor: string (whole text) / line (multiline)
    search_mode: str       # matches are found by: search / anchored (at start) / fullmatch

    # Matching preferences ----------------------------------------------
    case: str              # matching is: sensitive / insensitive
    alt_pref: str          # `a|b` prefers: first alternative / longest alternative
    overlap: str           # matches may be: nonoverlap / overlap
    empty_match: str       # empty matches are: report(ed) / skip(ped)

    none_token: str = "(none)"
    error_token: str = "error"

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "SemanticParams":
        return SemanticParams(**dict(d))


# Fields that get sampled, with their option sets. Order is stable so the
# deviation score and the spec are deterministic.
_SAMPLED_CHOICE = {
    "quant_greedy": QUANT_GREEDY,
    "brace_upper": BRACE_UPPER,
    "dot_newline": DOT_NEWLINE,
    "word_underscore": WORD_UNDERSCORE,
    "ws_class": WS_CLASS,
    "class_negation": CLASS_NEGATION,
    "anchor_mode": ANCHOR_MODE,
    "search_mode": SEARCH_MODE,
    "case": CASE,
    "alt_pref": ALT_PREF,
    "overlap": OVERLAP,
    "empty_match": EMPTY_MATCH,
}


def prior_params() -> SemanticParams:
    """The familiar Python `re` semantics a model assumes if it ignores the spec.

    Used only to flag which patterns are *discriminating* (dialect disagrees with
    this prior). Never shown to the model.
    """
    return SemanticParams(
        seed=-1, difficulty="prior",
        quant_greedy="greedy", brace_upper="inclusive",
        dot_newline="exclude", word_underscore="include", ws_class="full",
        class_negation="listed_only",
        anchor_mode="string", search_mode="search",
        case="sensitive", alt_pref="first", overlap="nonoverlap",
        empty_match="report",
    )


_PRIOR = prior_params()


def sample_params(seed: int, difficulty: str = "medium") -> SemanticParams:
    """Deterministically sample a full dialect from `seed` and `difficulty`.

    Each rule independently deviates from the regex prior with probability set by
    difficulty; when it deviates, a non-prior option is chosen uniformly.
    """
    if difficulty not in DIFFICULTIES:
        raise ValueError(f"unknown difficulty {difficulty!r}")
    rng = random.Random(f"shifted-regex/v1/{seed}/{difficulty}")
    p_dev = _DEV_PROB[difficulty]

    chosen = {}
    for field, options in _SAMPLED_CHOICE.items():
        prior_val = getattr(_PRIOR, field)
        if rng.random() < p_dev:
            alts = [o for o in options if o != prior_val]
            chosen[field] = rng.choice(alts)
        else:
            chosen[field] = prior_val

    return SemanticParams(seed=seed, difficulty=difficulty, **chosen)


def flip_to_prior(params: SemanticParams, field: str) -> SemanticParams:
    """A copy of `params` with a single `field` reset to its prior value. Used to
    check that a pattern is discriminating *for that one feature* in isolation."""
    d = params.to_dict()
    d[field] = getattr(_PRIOR, field)
    return SemanticParams.from_dict(d)


def deviation_score(params: SemanticParams) -> int:
    """How many rules deviate from the familiar regex prior. Difficulty reporting
    and the deviation gate use this; never shown to the model."""
    return sum(1 for field in _SAMPLED_CHOICE
               if getattr(params, field) != getattr(_PRIOR, field))
