"""Render a SemanticParams (plus the instance corpus) into the specification the
model debugs against.

The spec is generated from the same SemanticParams that drives the oracle, so the
two can never disagree about the rules. It must be complete enough that a
competent engineer could implement a matching engine from it alone.
"""

from __future__ import annotations

from .oracle import evaluate
from .patterngen import sample_patterns
from .semantics import SemanticParams

N_WORKED = 10


def _greedy(p):
    if p.quant_greedy == "greedy":
        return ("Quantifiers `*` `+` `?` `{m,n}` are GREEDY: each matches as many "
                "repetitions as possible, giving back only when the rest of the "
                "pattern would otherwise fail.")
    return ("Quantifiers `*` `+` `?` `{m,n}` are LAZY: each matches as few "
            "repetitions as possible, taking more only when the rest of the "
            "pattern would otherwise fail.")


def _brace(p):
    if p.brace_upper == "inclusive":
        return ("`{n,m}` matches between n and m repetitions, INCLUSIVE of the "
                "upper bound m. `{n}` matches exactly n; `{n,}` matches n or more.")
    return ("`{n,m}` matches between n and m-1 repetitions: the upper bound m is "
            "EXCLUSIVE. `{n}` still matches exactly n; `{n,}` matches n or more.")


def _dot(p):
    if p.dot_newline == "exclude":
        return "`.` matches any single character EXCEPT a newline (`\\n`)."
    return "`.` matches any single character, INCLUDING a newline (`\\n`)."


def _anchor(p):
    if p.anchor_mode == "string":
        return ("`^` matches only at the start of the whole text; `$` matches only "
                "at the end of the whole text (and just before a single trailing "
                "newline). These are WHOLE-TEXT anchors.")
    return ("`^` matches at the start of the text and immediately after every "
            "newline; `$` matches at the end of the text and immediately before "
            "every newline. These are LINE (multiline) anchors.")


def _case(p):
    if p.case == "sensitive":
        return "Matching is CASE-SENSITIVE."
    return ("Matching is CASE-INSENSITIVE: literal characters and character "
            "ranges match regardless of letter case.")


def _alt(p):
    if p.alt_pref == "first":
        return ("For alternation `a|b`, the LEFTMOST branch that lets the overall "
                "match continue is chosen (ordered / first-match alternation).")
    return ("For alternation `a|b`, the branch that yields the LONGEST match at "
            "that position is chosen (longest-match alternation).")


def _search(p):
    return {
        "search": "Matches are found by SEARCHING anywhere in the text, scanning "
                  "left to right.",
        "anchored": "Every match must begin at the very START of the text; at most "
                    "one match is produced (anchored-at-start).",
        "fullmatch": "A match is produced only if the pattern matches the ENTIRE "
                     "text from start to end (full match); otherwise there are no "
                     "matches.",
    }[p.search_mode]


def _word(p):
    if p.word_underscore == "include":
        return ("`\\w` is `[A-Za-z0-9_]` (underscore IS a word character); `\\W` is "
                "its complement.")
    return ("`\\w` is `[A-Za-z0-9]` (underscore is NOT a word character); `\\W` is "
            "its complement.")


def _ws(p):
    if p.ws_class == "full":
        return ("`\\s` matches any of space, tab, newline, carriage return, form "
                "feed, vertical tab; `\\S` is its complement.")
    return ("`\\s` matches ONLY a space character; `\\S` is its complement (so a "
            "tab or newline counts as `\\S`).")


def _class_neg(p):
    if p.class_negation == "listed_only":
        return ("A negated class `[^...]` matches any character that is not listed, "
                "INCLUDING a newline.")
    return ("A negated class `[^...]` matches any character that is not listed and "
            "NEVER matches a newline (newline is always excluded).")


def _overlap(p):
    if p.overlap == "nonoverlap":
        return ("Matches do NOT overlap: after a match, the next search resumes at "
                "the END of the previous match.")
    return ("Matches MAY overlap: after a match, the next search resumes ONE "
            "character after the previous match's start.")


def _empty(p):
    if p.empty_match == "report":
        return ("Empty (zero-width) matches ARE reported; after an empty match the "
                "scan advances by one character.")
    return ("Empty (zero-width) matches are SKIPPED (never reported); the scan "
            "still advances by one character.")


def _corpus(corpus):
    numbered = "\n".join(f"    {i}: {line!r}" for i, line in enumerate(corpus.split("\n")))
    return ("The corpus (the exact text every pattern is matched against) is a "
            "single string with the lines below joined by `\\n`. Each line is shown "
            "as a Python repr so spaces, tabs and digits are unambiguous:\n\n"
            f"{numbered}\n\nThe whole corpus as one Python string:\n\n    {corpus!r}")


def _worked(params, corpus):
    pats = sample_patterns(seed=99999, n=N_WORKED)
    rows = [f"    {p!r}\n      => {evaluate(p, params, corpus)!r}" for p in pats]
    return "\n".join(rows)


def render_spec(params: SemanticParams, corpus: str) -> str:
    return f"""\
# SPEC: a small regex engine with shifted match semantics

Implement `execute(pattern: str) -> str` that matches one regex `pattern` against
this instance's fixed text corpus and returns the canonical result string, under
EXACTLY the rules below. This dialect deliberately departs from Python `re` / PCRE
conventions. Follow the rules literally; do not assume familiar defaults.

## Surface syntax (fixed, standard)

- Literals; `.` (any char, see below); `\\d \\w \\s \\D \\W \\S` class escapes.
- Character classes `[...]` and negated `[^...]`, with `a-z` style ranges.
- Quantifiers `*` `+` `?` and `{{n}}` `{{n,}}` `{{n,m}}`.
- Alternation `|`, grouping `(...)`, anchors `^` and `$`.
- `\\` escapes a metacharacter into a literal (e.g. `\\.` is a literal dot);
  `\\n` and `\\t` are newline and tab.
- A malformed pattern is an `error`.

## Quantifiers

- {_greedy(params)}
- {_brace(params)}

## The dot and character classes

- {_dot(params)}
- {_word(params)}
- {_ws(params)}
- {_class_neg(params)}

## Anchors and search mode

- {_anchor(params)}
- {_search(params)}

## Matching preferences

- {_case(params)}
- {_alt(params)}
- {_overlap(params)}
- {_empty(params)}

## Output format

`execute` returns one string:
- The matched substrings, joined by `;` (a semicolon), in the order found.
- If there are no matches, it returns the literal `{params.none_token}`.
- A malformed pattern returns the single token `{params.error_token}`.

The corpus never contains a `;`, so the separator is unambiguous.

## The data

{_corpus(corpus)}

## Worked examples (computed under these exact rules)

{_worked(params, corpus)}
"""
