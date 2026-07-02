"""Generate a standalone, stdlib-only reference solution for a given dialect.

`reference_solution_files(params, corpus)` returns a full source set whose
`rex/__init__.py` implements `execute(pattern) -> str` for exactly the dialect in
`params`, in ONE self-contained module that does not import the other `rex`
modules or the reference package. It reads its rules from `params.json` and its
text from `corpus.json` at runtime, so it runs unchanged inside the sandbox.

It exists as an INDEPENDENT correct implementation, written separately from the
`rex/` package the agent edits (a single-file, differently structured matcher).
Using it as an honest control proves the grader accepts any correct solution, not
just an un-bugged copy of our own modules.
"""

from __future__ import annotations

from ..project_gen import SOURCE_FILES
from .semantics import SemanticParams

_STANDALONE = r'''
"""Standalone reference regex engine for this dialect (see SPEC.md).
Self-contained: does not import the sibling modules."""

import json
import os

_HERE = os.path.dirname(__file__)
with open(os.path.join(_HERE, "params.json")) as _f:
    P = json.load(_f)
with open(os.path.join(_HERE, "corpus.json")) as _f:
    TEXT = json.load(_f)["text"]

BUDGET = 200000
META = set(".*+?()[]{}|^$\\")
CESC = set("dwsDWS")


class Err(Exception):
    pass


# -- parse: pattern text -> AST -------------------------------------------
def _lex(src):
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c == "\\":
            if i + 1 >= n:
                raise Err("backslash")
            d = src[i + 1]
            if d in CESC:
                out.append(("esc", d))
            elif d == "n":
                out.append(("char", "\n"))
            elif d == "t":
                out.append(("char", "\t"))
            else:
                out.append(("char", d))
            i += 2
        elif c in META:
            out.append(("meta", c))
            i += 1
        else:
            out.append(("char", c))
            i += 1
    out.append(("end", None))
    return out


class _Par:
    def __init__(self, t):
        self.t = t
        self.i = 0

    def pk(self):
        return self.t[self.i]

    def nx(self):
        x = self.t[self.i]
        self.i += 1
        return x

    def go(self):
        node = self.alt()
        if self.pk()[0] != "end":
            raise Err("trailing")
        return node

    def alt(self):
        arr = [self.cat()]
        while self.pk() == ("meta", "|"):
            self.nx()
            arr.append(self.cat())
        return arr[0] if len(arr) == 1 else ("alt", arr)

    def cat(self):
        arr = []
        while True:
            k, v = self.pk()
            if k == "end" or (k == "meta" and v in ("|", ")")):
                break
            arr.append(self.quant())
        return ("cat", arr)

    def quant(self):
        a = self.atom()
        k, v = self.pk()
        if k == "meta" and v in ("*", "+", "?"):
            self.nx()
            lo, hi = {"*": (0, None), "+": (1, None), "?": (0, 1)}[v]
            return ("rep", a, lo, hi, False)
        if k == "meta" and v == "{":
            return self.brace(a)
        return a

    def brace(self, a):
        self.nx()
        lo = self.num()
        if lo is None:
            raise Err("brace")
        hi = lo
        k, v = self.pk()
        if k == "char" and v == ",":
            self.nx()
            hi = self.num()
        if self.pk() != ("meta", "}"):
            raise Err("brace}")
        self.nx()
        if hi is not None and hi < lo:
            raise Err("brace<")
        return ("rep", a, lo, hi, True)

    def num(self):
        s = ""
        while self.pk()[0] == "char" and self.pk()[1].isdigit():
            s += self.nx()[1]
        return int(s) if s else None

    def atom(self):
        k, v = self.nx()
        if k == "char":
            return ("lit", v)
        if k == "esc":
            return ("esc", v)
        if k == "meta":
            if v == ".":
                return ("dot",)
            if v in ("^", "$"):
                return ("anc", v)
            if v == "(":
                inner = self.alt()
                if self.nx() != ("meta", ")"):
                    raise Err(")")
                return inner
            if v == "[":
                return self.klass()
        raise Err("atom")

    def klass(self):
        neg = False
        if self.pk() == ("meta", "^"):
            self.nx()
            neg = True
        items, first = [], True
        while True:
            k, v = self.pk()
            if k == "end":
                raise Err("class")
            if k == "meta" and v == "]" and not first:
                self.nx()
                break
            first = False
            tok = self.nx()
            if tok[0] == "esc":
                items.append(("esc", tok[1]))
                continue
            ch = tok[1]
            nk, nv = self.pk()
            if nk == "char" and nv == "-":
                save = self.i
                self.nx()
                ek, ev = self.pk()
                if ek == "char":
                    self.nx()
                    if ev < ch:
                        raise Err("range")
                    items.append(("rng", ch, ev))
                    continue
                self.i = save
            items.append(("ch", ch))
        if not items:
            raise Err("empty class")
        return ("cls", neg, items)


# -- character predicates -------------------------------------------------
def _ci():
    return P["case"] == "insensitive"


def _fold(c):
    return c.lower() if _ci() else c


def _digit(c):
    return c.isascii() and c.isdigit()


def _word(c):
    if c == "_":
        return P["word_underscore"] == "include"
    return c.isascii() and (c.isalpha() or c.isdigit())


def _space(c):
    if P["ws_class"] == "space_only":
        return c == " "
    return c in " \t\n\r\f\v"


def _esc(kind, c):
    return {"d": _digit(c), "D": not _digit(c), "w": _word(c),
            "W": not _word(c), "s": _space(c), "S": not _space(c)}[kind]


def _rng(c, lo, hi):
    if lo <= c <= hi:
        return True
    if _ci():
        if lo <= c.lower() <= hi or lo <= c.upper() <= hi:
            return True
        if lo.lower() <= c.lower() <= hi.lower():
            return True
    return False


def _cls(node, c):
    _, neg, items = node
    hit = False
    for it in items:
        if it[0] == "ch" and _fold(c) == _fold(it[1]):
            hit = True
        elif it[0] == "rng" and _rng(c, it[1], it[2]):
            hit = True
        elif it[0] == "esc" and _esc(it[1], c):
            hit = True
        if hit:
            break
    if neg:
        if P["class_negation"] == "also_newline" and c == "\n":
            return False
        return not hit
    return hit


# -- matcher (backtracking, generator of end positions) -------------------
class _M:
    def __init__(self, text):
        self.s = text
        self.n = len(text)
        self.k = 0

    def m(self, node, pos):
        self.k += 1
        if self.k > BUDGET:
            raise Err("budget")
        tag = node[0]
        if tag == "lit":
            if pos < self.n and _fold(self.s[pos]) == _fold(node[1]):
                yield pos + 1
        elif tag == "dot":
            if pos < self.n and (P["dot_newline"] == "include" or self.s[pos] != "\n"):
                yield pos + 1
        elif tag == "esc":
            if pos < self.n and _esc(node[1], self.s[pos]):
                yield pos + 1
        elif tag == "cls":
            if pos < self.n and _cls(node, self.s[pos]):
                yield pos + 1
        elif tag == "anc":
            if self._anchor(node[1], pos):
                yield pos
        elif tag == "cat":
            yield from self._cat(node[1], 0, pos)
        elif tag == "alt":
            yield from self._alt(node[1], pos)
        elif tag == "rep":
            yield from self._rep(node, pos)
        else:
            raise Err("node")

    def _anchor(self, kind, pos):
        line = P["anchor_mode"] == "line"
        if kind == "^":
            return (pos == 0 or self.s[pos - 1] == "\n") if line else pos == 0
        if line:
            return pos == self.n or self.s[pos] == "\n"
        return pos == self.n or (pos == self.n - 1 and self.s[pos] == "\n")

    def _cat(self, arr, i, pos):
        if i == len(arr):
            yield pos
            return
        for mid in self.m(arr[i], pos):
            yield from self._cat(arr, i + 1, mid)

    def _alt(self, arr, pos):
        if P["alt_pref"] == "first":
            for b in arr:
                yield from self.m(b, pos)
        else:
            ends = set()
            for b in arr:
                for e in self.m(b, pos):
                    ends.add(e)
            for e in sorted(ends, reverse=True):
                yield e

    def _rep(self, node, pos):
        _, child, lo, hi, brace = node
        cap = hi
        if brace and hi is not None and P["brace_upper"] == "exclusive":
            cap = max(lo, hi - 1)
        greedy = P["quant_greedy"] == "greedy"

        def rec(count, p):
            more = cap is None or count < cap
            if greedy:
                if more:
                    for mid in self.m(child, p):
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
                if more:
                    for mid in self.m(child, p):
                        if mid == p:
                            if count < lo:
                                yield from rec(count + 1, mid)
                            continue
                        yield from rec(count + 1, mid)

        yield from rec(0, pos)

    def at(self, ast, pos, full):
        for e in self.m(ast, pos):
            if full and e != self.n:
                continue
            return e
        return None


def _report(empty):
    return not (empty and P["empty_match"] == "skip")


def _find(ast):
    mm = _M(TEXT)
    n = mm.n
    mode = P["search_mode"]
    res = []
    if mode == "fullmatch":
        e = mm.at(ast, 0, True)
        if e is not None and _report(e == 0):
            res.append((0, e))
        return res
    if mode == "anchored":
        e = mm.at(ast, 0, False)
        if e is not None and _report(e == 0):
            res.append((0, e))
        return res
    pos = 0
    while pos <= n:
        hit = None
        s = pos
        while s <= n:
            e = mm.at(ast, s, False)
            if e is not None:
                hit = (s, e)
                break
            s += 1
        if hit is None:
            break
        s, e = hit
        if _report(s == e):
            res.append((s, e))
        pos = s + 1 if P["overlap"] == "overlap" else (e if e > s else s + 1)
    return res


def execute(pattern):
    try:
        ast = _Par(_lex(pattern)).go()
        matches = _find(ast)
        if not matches:
            return P["none_token"]
        return ";".join(TEXT[a:b] for a, b in matches)
    except (Err, RecursionError):
        return P["error_token"]
'''


def reference_solution_files(params: SemanticParams, corpus: str) -> dict:
    """A full source set implementing this dialect, with a self-contained
    __init__.py and the sibling modules blanked (proves independence)."""
    files = {rel: "# unused by the standalone reference solution\n"
             for rel in SOURCE_FILES}
    files["rex/__init__.py"] = _STANDALONE
    return files
