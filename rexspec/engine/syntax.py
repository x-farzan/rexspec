"""Regex pattern parser for the reference matcher: pattern text -> a small AST.

The surface syntax is fixed and familiar; only the *semantics* (in oracle.py) are
sampled per instance. Supported syntax:

  literals, `.`  (any char), `\\d \\w \\s \\D \\W \\S`  (class escapes),
  `[...]` and `[^...]` character classes with `a-z` ranges,
  `*` `+` `?` and `{n}` `{n,}` `{n,m}` quantifiers,
  `|` alternation, `(...)` grouping, `^` and `$` anchors,
  and `\\` to escape a metacharacter into a literal.

A single parser serves every dialect; grammar (loosest to tightest):
  alt   := concat ('|' concat)*
  concat:= quantified*
  quant := atom ('*' | '+' | '?' | '{...}')?
  atom  := '(' alt ')' | '[' class ']' | '.' | '^' | '$' | escape | literal
"""

from __future__ import annotations

_META = set(".*+?()[]{}|^$\\")
_CLASS_ESCAPES = set("dwsDWS")


class ParseError(Exception):
    """A malformed pattern; surfaces as the dialect's error token."""


def _tokenize(src: str) -> list:
    """Split into ('char', c), ('meta', c) and ('esc', kind) tokens.

    Escapes are resolved here: `\\d` -> ('esc','d'); `\\.` -> ('char','.').
    """
    toks = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == "\\":
            if i + 1 >= n:
                raise ParseError("trailing backslash")
            nxt = src[i + 1]
            if nxt in _CLASS_ESCAPES:
                toks.append(("esc", nxt))
            elif nxt == "n":
                toks.append(("char", "\n"))
            elif nxt == "t":
                toks.append(("char", "\t"))
            else:
                toks.append(("char", nxt))   # escaped literal (incl. metachars)
            i += 2
            continue
        if c in _META:
            toks.append(("meta", c))
        else:
            toks.append(("char", c))
        i += 1
    toks.append(("end", None))
    return toks


class _Parser:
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
        self._next()  # consume '{'
        lo = self._int()
        if lo is None:
            raise ParseError("expected number in {}")
        hi = lo
        k, v = self._peek()
        if k == "char" and v == ",":
            self._next()
            hi = self._int()  # may be None -> {n,}
        if self._peek() != ("meta", "}"):
            raise ParseError("unterminated {}")
        self._next()  # consume '}'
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
            raise ParseError(f"unexpected {v!r}")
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
            # a range like a-z: current char, then '-', then another char
            nk, nv = self._peek()
            if nk == "char" and nv == "-":
                save = self.p
                self._next()  # consume '-'
                ek, ev = self._peek()
                if ek == "char":
                    self._next()
                    if ev < ch:
                        raise ParseError("reversed range")
                    items.append(("range", ch, ev))
                    continue
                self.p = save  # '-' was a literal
            items.append(("ch", ch))
        if not items:
            raise ParseError("empty class")
        return ("class", negated, items)


def parse(src: str):
    """Parse a regex pattern into an AST, or raise ParseError."""
    return _Parser(_tokenize(src)).parse()
