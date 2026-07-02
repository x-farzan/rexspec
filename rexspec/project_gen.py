"""Generate the buggy multi-module regex engine the agent debugs.

The package is a ~11-module engine that reads its (randomised) semantics from
`params.json` and its text corpus from `corpus.json` at runtime:

    rex/
      errors.py       ParseError, EvalError, step budget
      lexer.py        pattern tokenizer
      parser.py       recursive-descent parser -> AST
      charclass.py    \\d \\w \\s, ranges, [ ] classes, case folding
      quantifier.py   * + ? {m,n} repetition (greedy / lazy, brace bounds)
      anchors.py      ^ and $ under string / line semantics
      alternation.py  a|b preference (first / longest)
      matcher.py      AST dispatch + concatenation + match-at-position
      search.py       find-all: search mode, overlap, empty matches
      render.py       join matches into the output string
      __init__.py     execute(pattern) wiring
      params.json     this instance's semantics
      corpus.json     this instance's text
      SPEC.md         the spec to debug against

The module sources are static and correct by construction (validated against the
reference oracle). Bugs are localised find/replace patches, each tagged to a
feature group; spreading them across modules makes localisation long-horizon.
"""

from __future__ import annotations

import json

from .engine.semantics import SemanticParams
from .engine.spec import render_spec

_ERRORS = r'''"""Error types and the backtracking step budget."""


class ParseError(Exception):
    """Malformed pattern."""


class EvalError(Exception):
    """Hard runtime error (surfaces as the error token)."""


STEP_BUDGET = 200000
'''

_LEXER = r'''"""Tokenizer: pattern text -> tokens ending in ('end', None).

Escapes are resolved here: \d -> ('esc','d'); \. -> ('char','.').
"""

from .errors import ParseError

META = set(".*+?()[]{}|^$\\")
CLASS_ESCAPES = set("dwsDWS")


def tokenize(src):
    toks = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == "\\":
            if i + 1 >= n:
                raise ParseError("trailing backslash")
            nxt = src[i + 1]
            if nxt in CLASS_ESCAPES:
                toks.append(("esc", nxt))
            elif nxt == "n":
                toks.append(("char", "\n"))
            elif nxt == "t":
                toks.append(("char", "\t"))
            else:
                toks.append(("char", nxt))
            i += 2
            continue
        if c in META:
            toks.append(("meta", c))
        else:
            toks.append(("char", c))
        i += 1
    toks.append(("end", None))
    return toks
'''

_PARSER = r'''"""Recursive-descent parser: tokens -> regex AST.

Node shapes:
  ("lit", ch) ("dot",) ("esc", kind) ("anchor", "^"|"$")
  ("class", negated, items)   items: ("ch",c) | ("range",lo,hi) | ("esc",kind)
  ("concat", [nodes]) ("alt", [nodes]) ("group", node)
  ("rep", child, lo, hi, from_brace)
"""

from .errors import ParseError
from .lexer import tokenize


class Parser:
    def __init__(self, toks):
        self.t = toks
        self.p = 0

    def _peek(self):
        return self.t[self.p]

    def _next(self):
        tok = self.t[self.p]
        self.p += 1
        return tok

    def parse(self):
        node = self._alt()
        if self._peek()[0] != "end":
            raise ParseError("trailing input")
        return node

    def _alt(self):
        branches = [self._concat()]
        while self._peek() == ("meta", "|"):
            self._next()
            branches.append(self._concat())
        if len(branches) == 1:
            return branches[0]
        return ("alt", branches)

    def _concat(self):
        items = []
        while True:
            k, v = self._peek()
            if k == "end" or (k == "meta" and v in ("|", ")")):
                break
            items.append(self._quantified())
        return ("concat", items)

    def _quantified(self):
        atom = self._atom()
        k, v = self._peek()
        if k == "meta" and v in ("*", "+", "?"):
            self._next()
            lo, hi = {"*": (0, None), "+": (1, None), "?": (0, 1)}[v]
            return ("rep", atom, lo, hi, False)
        if k == "meta" and v == "{":
            return self._brace(atom)
        return atom

    def _brace(self, atom):
        self._next()
        lo = self._int()
        if lo is None:
            raise ParseError("expected number in {}")
        hi = lo
        k, v = self._peek()
        if k == "char" and v == ",":
            self._next()
            hi = self._int()
        if self._peek() != ("meta", "}"):
            raise ParseError("unterminated {}")
        self._next()
        if hi is not None and hi < lo:
            raise ParseError("{n,m} with m<n")
        return ("rep", atom, lo, hi, True)

    def _int(self):
        digits = ""
        while self._peek()[0] == "char" and self._peek()[1].isdigit():
            digits += self._next()[1]
        return int(digits) if digits else None

    def _atom(self):
        k, v = self._next()
        if k == "char":
            return ("lit", v)
        if k == "esc":
            return ("esc", v)
        if k == "meta":
            if v == ".":
                return ("dot",)
            if v == "^":
                return ("anchor", "^")
            if v == "$":
                return ("anchor", "$")
            if v == "(":
                inner = self._alt()
                if self._next() != ("meta", ")"):
                    raise ParseError("unterminated group")
                return ("group", inner)
            if v == "[":
                return self._class()
            raise ParseError("unexpected " + repr(v))
        raise ParseError("unexpected end")

    def _class(self):
        negated = False
        if self._peek() == ("meta", "^"):
            self._next()
            negated = True
        items = []
        first = True
        while True:
            k, v = self._peek()
            if k == "end":
                raise ParseError("unterminated [ ]")
            if k == "meta" and v == "]" and not first:
                self._next()
                break
            first = False
            tok = self._next()
            if tok[0] == "esc":
                items.append(("esc", tok[1]))
                continue
            ch = tok[1]
            nk, nv = self._peek()
            if nk == "char" and nv == "-":
                save = self.p
                self._next()
                ek, ev = self._peek()
                if ek == "char":
                    self._next()
                    if ev < ch:
                        raise ParseError("reversed range")
                    items.append(("range", ch, ev))
                    continue
                self.p = save
            items.append(("ch", ch))
        if not items:
            raise ParseError("empty class")
        return ("class", negated, items)


def parse(src):
    return Parser(tokenize(src)).parse()
'''

_CHARCLASS = r'''"""Character-level predicates: literals, class escapes, [ ] classes."""


def fold(c, params):
    return c.lower() if params["case"] == "insensitive" else c


def eqchar(a, b, params):
    return fold(a, params) == fold(b, params)


def is_digit(c):
    return c.isascii() and c.isdigit()


def is_word(c, params):
    if c == "_":
        return params["word_underscore"] == "include"
    return c.isascii() and (c.isalpha() or c.isdigit())


def is_space(c, params):
    if params["ws_class"] == "space_only":
        return c == " "
    return c in " \t\n\r\f\v"


def esc_match(kind, c, params):
    if kind == "d":
        return is_digit(c)
    if kind == "D":
        return not is_digit(c)
    if kind == "w":
        return is_word(c, params)
    if kind == "W":
        return not is_word(c, params)
    if kind == "s":
        return is_space(c, params)
    if kind == "S":
        return not is_space(c, params)
    return False


def in_range(c, lo, hi, params):
    if lo <= c <= hi:
        return True
    if params["case"] == "insensitive":
        for cc in (c.lower(), c.upper()):
            if lo <= cc <= hi:
                return True
        if lo.lower() <= c.lower() <= hi.lower():
            return True
    return False


def class_match(node, c, params):
    _, negated, items = node
    hit = False
    for it in items:
        if it[0] == "ch":
            if eqchar(c, it[1], params):
                hit = True
                break
        elif it[0] == "range":
            if in_range(c, it[1], it[2], params):
                hit = True
                break
        elif it[0] == "esc":
            if esc_match(it[1], c, params):
                hit = True
                break
    if negated:
        if params["class_negation"] == "also_newline" and c == "\n":
            return False
        return not hit
    return hit
'''

_QUANTIFIER = r'''"""Quantifier matching: repeat a child between lo and hi copies.

Greediness (longest-first vs shortest-first) and whether {n,m}'s upper bound is
inclusive are both dialect-controlled.
"""


def rep_ends(node, pos, params, m):
    _, child, lo, hi, from_brace = node
    hi_eff = hi
    if from_brace and hi is not None and params["brace_upper"] == "exclusive":
        hi_eff = max(lo, hi - 1)
    greedy = params["quant_greedy"] == "greedy"

    def rec(count, p):
        can_more = hi_eff is None or count < hi_eff
        if greedy:
            if can_more:
                for mid in m(child, p):
                    if mid == p:
                        if count < lo:
                            yield from rec(count + 1, mid)
                        continue
                    yield from rec(count + 1, mid)
            if count >= lo:
                yield p
        else:
            if count >= lo:
                yield p
            if can_more:
                for mid in m(child, p):
                    if mid == p:
                        if count < lo:
                            yield from rec(count + 1, mid)
                        continue
                    yield from rec(count + 1, mid)

    yield from rec(0, pos)
'''

_ANCHORS = r'''"""Anchor matching: ^ and $ under string (whole text) or line semantics."""


def anchor_ok(kind, pos, text, params):
    n = len(text)
    line = params["anchor_mode"] == "line"
    if kind == "^":
        if line:
            return pos == 0 or text[pos - 1] == "\n"
        return pos == 0
    if line:
        return pos == n or text[pos] == "\n"
    return pos == n or (pos == n - 1 and text[pos] == "\n")
'''

_ALTERNATION = r'''"""Alternation: choose among branches by the dialect's preference."""


def alt_ends(branches, pos, params, m):
    if params["alt_pref"] == "first":
        for b in branches:
            yield from m(b, pos)
    else:
        ends = set()
        for b in branches:
            for e in m(b, pos):
                ends.add(e)
        for e in sorted(ends, reverse=True):
            yield e
'''

_MATCHER = r'''"""Backtracking matcher: dispatch over AST nodes, yielding end positions."""

from .errors import EvalError, STEP_BUDGET
from .charclass import class_match, esc_match, eqchar
from .anchors import anchor_ok
from .alternation import alt_ends
from .quantifier import rep_ends


class Matcher:
    def __init__(self, params, text):
        self.p = params
        self.s = text
        self.n = len(text)
        self.steps = 0
        self.ast = None

    def m(self, node, pos):
        self.steps += 1
        if self.steps > STEP_BUDGET:
            raise EvalError("step budget exceeded")
        t = node[0]
        if t == "lit":
            if pos < self.n and eqchar(self.s[pos], node[1], self.p):
                yield pos + 1
        elif t == "dot":
            if pos < self.n and (self.p["dot_newline"] == "include" or self.s[pos] != "\n"):
                yield pos + 1
        elif t == "esc":
            if pos < self.n and esc_match(node[1], self.s[pos], self.p):
                yield pos + 1
        elif t == "class":
            if pos < self.n and class_match(node, self.s[pos], self.p):
                yield pos + 1
        elif t == "anchor":
            if anchor_ok(node[1], pos, self.s, self.p):
                yield pos
        elif t == "group":
            yield from self.m(node[1], pos)
        elif t == "concat":
            yield from self._concat(node[1], 0, pos)
        elif t == "alt":
            yield from alt_ends(node[1], pos, self.p, self.m)
        elif t == "rep":
            yield from rep_ends(node, pos, self.p, self.m)
        else:
            raise EvalError("bad node")

    def _concat(self, nodes, i, pos):
        if i == len(nodes):
            yield pos
            return
        for mid in self.m(nodes[i], pos):
            yield from self._concat(nodes, i + 1, mid)

    def match_at(self, pos, need_full=False):
        for e in self.m(self.ast, pos):
            if need_full and e != self.n:
                continue
            return e
        return None
'''

_SEARCH = r'''"""Find all matches by scanning the corpus under the dialect's search rules."""


def _report(empty, params):
    return not (empty and params["empty_match"] == "skip")


def find_all(match_at, n, params):
    mode = params["search_mode"]
    results = []
    if mode == "fullmatch":
        e = match_at(0, True)
        if e is not None and _report(e == 0, params):
            results.append((0, e))
        return results
    if mode == "anchored":
        e = match_at(0, False)
        if e is not None and _report(e == 0, params):
            results.append((0, e))
        return results
    pos = 0
    while pos <= n:
        found = None
        s = pos
        while s <= n:
            e = match_at(s, False)
            if e is not None:
                found = (s, e)
                break
            s += 1
        if found is None:
            break
        s, e = found
        empty = (s == e)
        if _report(empty, params):
            results.append((s, e))
        if params["overlap"] == "overlap":
            pos = s + 1
        else:
            pos = e if e > s else s + 1
    return results
'''

_RENDER = r'''"""Render matched substrings into the canonical output string."""


def render(matches, text, params):
    if not matches:
        return params["none_token"]
    return ";".join(text[s:e] for s, e in matches)
'''

_INIT = r'''"""A small regex engine with per-instance, shifted match semantics. See SPEC.md.

execute(pattern) returns all matches against this instance's corpus joined by
';', the none token if there are no matches, or the error token on a bad pattern.
"""

import json
import os

from .parser import parse
from .errors import ParseError, EvalError
from .matcher import Matcher
from .search import find_all
from .render import render

_HERE = os.path.dirname(__file__)
with open(os.path.join(_HERE, "params.json")) as _f:
    PARAMS = json.load(_f)
with open(os.path.join(_HERE, "corpus.json")) as _f:
    CORPUS = json.load(_f)["text"]


def execute(pattern):
    try:
        ast = parse(pattern)
        matcher = Matcher(PARAMS, CORPUS)
        matcher.ast = ast
        matches = find_all(matcher.match_at, len(CORPUS), PARAMS)
        return render(matches, CORPUS, PARAMS)
    except (ParseError, EvalError, RecursionError):
        return PARAMS["error_token"]
'''

_MODULES = {
    "rex/errors.py": _ERRORS,
    "rex/lexer.py": _LEXER,
    "rex/parser.py": _PARSER,
    "rex/charclass.py": _CHARCLASS,
    "rex/quantifier.py": _QUANTIFIER,
    "rex/anchors.py": _ANCHORS,
    "rex/alternation.py": _ALTERNATION,
    "rex/matcher.py": _MATCHER,
    "rex/search.py": _SEARCH,
    "rex/render.py": _RENDER,
    "rex/__init__.py": _INIT,
}

SOURCE_FILES = list(_MODULES.keys())

# id -> (module, feature, find, replace, description). Each find is unique in its
# module and no two bugs overlap the same text; each bug is kept for an instance
# only if it actually flips its feature's hidden group (see build_instance).
BUG_CATALOG = {
    "greedy_force_greedy": (
        "rex/quantifier.py", "greedy",
        '    greedy = params["quant_greedy"] == "greedy"',
        "    greedy = True",
        "quantifiers are always greedy, ignoring the dialect"),
    "brace_upper_inclusive": (
        "rex/quantifier.py", "brace",
        '    if from_brace and hi is not None and params["brace_upper"] == "exclusive":',
        "    if False and hi is not None and params[\"brace_upper\"] == \"exclusive\":",
        "{n,m} upper bound is treated as inclusive regardless of dialect"),
    "dot_excludes_newline": (
        "rex/matcher.py", "dot_newline",
        'self.p["dot_newline"] == "include"',
        "False",
        "the dot never matches a newline, ignoring the dialect"),
    "word_underscore_always": (
        "rex/charclass.py", "word_class",
        '        return params["word_underscore"] == "include"',
        "        return True",
        "\\w always treats underscore as a word character"),
    "ws_full_always": (
        "rex/charclass.py", "ws_class",
        '    if params["ws_class"] == "space_only":',
        "    if False:",
        "\\s always uses the full whitespace set"),
    "ws_space_leaks_tab": (
        "rex/charclass.py", "ws_class",
        '        return c == " "',
        '        return c in " \\t\\n\\r\\f\\v"',
        "space-only \\s wrongly also matches other whitespace"),
    "classneg_listed_only": (
        "rex/charclass.py", "class_neg",
        '        if params["class_negation"] == "also_newline" and c == "\\n":',
        '        if False and c == "\\n":',
        "negated classes never special-case the newline"),
    "case_range_sensitive": (
        "rex/charclass.py", "case",
        '    if params["case"] == "insensitive":',
        "    if False:",
        "character ranges ignore case-insensitive matching"),
    "anchor_string_always": (
        "rex/anchors.py", "anchor",
        '    line = params["anchor_mode"] == "line"',
        "    line = False",
        "^ and $ are always whole-text anchors, never line anchors"),
    "alt_force_first": (
        "rex/alternation.py", "alt",
        '    if params["alt_pref"] == "first":',
        "    if True:",
        "alternation always prefers the first branch"),
    "alt_longest_to_shortest": (
        "rex/alternation.py", "alt",
        "        for e in sorted(ends, reverse=True):",
        "        for e in sorted(ends, reverse=False):",
        "longest-preference alternation picks the shortest branch"),
    "search_force_search": (
        "rex/search.py", "search_mode",
        '    mode = params["search_mode"]',
        '    mode = "search"',
        "matching always searches anywhere, ignoring anchored/fullmatch"),
    "fullmatch_accepts_partial": (
        "rex/matcher.py", "search_mode",
        "        if need_full and e != self.n:",
        "        if False and e != self.n:",
        "fullmatch accepts a partial match at the start"),
    "overlap_off": (
        "rex/search.py", "overlap",
        '        if params["overlap"] == "overlap":',
        "        if False:",
        "overlapping matches are never produced"),
    "empty_always_report": (
        "rex/search.py", "empty",
        '    return not (empty and params["empty_match"] == "skip")',
        "    return not (empty and False)",
        "empty matches are always reported, never skipped"),
}

ALL_FEATURES = sorted({feat for _m, feat, *_ in BUG_CATALOG.values()})


def bug_feature(bug: str) -> str:
    return BUG_CATALOG[bug][1]


def bug_module(bug: str) -> str:
    return BUG_CATALOG[bug][0]


def generate_project(params: SemanticParams, corpus: str, bugs=()) -> dict:
    files = dict(_MODULES)
    for bug in bugs:
        module, _feat, find, replace, _desc = BUG_CATALOG[bug]
        src = files[module]
        if find not in src:
            raise RuntimeError(f"bug {bug}: find-string not present in {module}")
        if src.count(find) != 1:
            raise RuntimeError(f"bug {bug}: find-string not unique in {module}")
        files[module] = src.replace(find, replace, 1)
    files["rex/params.json"] = json.dumps(params.to_dict(), indent=2)
    files["rex/corpus.json"] = json.dumps({"text": corpus}, indent=2)
    files["rex/SPEC.md"] = render_spec(params, corpus)
    return files
