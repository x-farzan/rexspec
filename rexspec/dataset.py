"""Per-instance text corpus.

Each instance ships one small multiline text (the same string is fed to the
oracle and to the standard-`re` prior when classifying discriminating tests, so
the public/hidden split is meaningful). The corpus is deterministic in the seed
and deliberately packed so every sampled rule is actually exercisable:

  - newlines                -> dot_newline, anchor_mode (string vs line)
  - a letter in both cases   -> case sensitivity
  - underscores next to word -> word_underscore (\\w includes _ ?)
  - tabs and runs of spaces  -> ws_class (\\s full vs space-only)
  - long runs of one char    -> greediness, {n,m} bounds, overlap
  - digit runs               -> \\d and numeric classes
  - repeated bigrams         -> overlapping matches

The separator character ';' never appears in the corpus, since execute() joins
matches with ';'.
"""

from __future__ import annotations

import random

N_LINES = 6

_LETTERS = "abcdefghkmnpqrstxyz"


def _word(rng, lo=3, hi=6):
    n = rng.randint(lo, hi)
    return "".join(rng.choice(_LETTERS) for _ in range(n))


def build_corpus(seed: int) -> str:
    """Return one multiline text string for this instance."""
    rng = random.Random(f"corpus/v1/{seed}")
    lines = []

    # 1. Mixed-case word with an underscore joint (case + word_underscore).
    w = _word(rng, 3, 4)
    lines.append(f"{w.capitalize()}_{_word(rng, 2, 3)} {w.upper()}{w}")

    # 2. Digit runs and a word_number join (\\d, \\w, brace bounds).
    lines.append(f"{_word(rng, 2, 3)}{rng.randint(10, 99)} "
                 f"{rng.randint(100, 999)}_{rng.randint(0, 9)}")

    # 3. A long run of one char + a tab (greedy / brace / ws_class).
    runlen = rng.randint(4, 6)
    ch = rng.choice("abxy")
    lines.append(f"{ch * runlen}\t{_word(rng, 2, 3)}  {rng.randint(0, 9)}")

    # 4. Repeated bigram for overlap, plus mixed case (overlap + case).
    big = rng.choice(["ab", "xy", "aa", "za"])
    lines.append(f"{big * 3} {big[0].upper()}{big[1]}{big}")

    # 5. Leading spaces + word (anchor_mode line, ws runs).
    lines.append(f"  {_word(rng, 3, 5)}{rng.randint(0, 9)}")

    # 6. A final line with no trailing newline (string vs line anchors at end).
    lines.append(f"{_word(rng, 2, 4)}_{rng.randint(0, 9)}{_word(rng, 1, 2)}")

    text = "\n".join(lines[:N_LINES])
    assert ";" not in text
    return text
