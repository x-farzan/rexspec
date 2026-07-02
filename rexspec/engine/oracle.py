"""Reference regex engine (the held-back oracle).

`evaluate(pattern, params, corpus)` returns the canonical output string for one
pattern matched against the instance's text corpus under a dialect's semantics.
This module is GROUND TRUTH and must never be visible to the model at solve time:
the verifier computes oracle outputs in the trusted parent and ships only
(pattern, expected-output) pairs into the sandbox.

Output contract (matches rex.execute in the buggy package):
  - all matches found by scanning the corpus, joined by ';'
  - the dialect's none_token if there are no matches
  - the dialect's error_token on a malformed pattern

Matching is a backtracking engine whose preference order (greedy/lazy,
alternation first/longest) and character semantics are all driven by `params`.
"""

from __future__ import annotations

from .semantics import SemanticParams
from .syntax import ParseError, parse

_STEP_BUDGET = 200_000


class EvalError(Exception):
    """A hard runtime error (e.g. runaway backtracking); surfaces as error_token."""


class _Matcher:
    def __init__(self, params: SemanticParams, text: str):
        self.p = params
        self.s = text
        self.n = len(text)
        self.steps = 0

    # -- character-level predicates ---------------------------------------
    def _eqchar(self, a: str, b: str) -> bool:
        if self.p.case == "insensitive":
            return a.lower() == b.lower()
        return a == b

    def _is_digit(self, c: str) -> bool:
        return c.isascii() and c.isdigit()

    def _is_word(self, c: str) -> bool:
        if c == "_":
            return self.p.word_underscore == "include"
        return c.isascii() and (c.isalpha() or c.isdigit())

    def _is_space(self, c: str) -> bool:
        if self.p.ws_class == "space_only":
            return c == " "
        return c in " \t\n\r\f\v"

    def _esc_match(self, kind: str, c: str) -> bool:
        if kind == "d":
            return self._is_digit(c)
        if kind == "D":
            return not self._is_digit(c)
        if kind == "w":
            return self._is_word(c)
        if kind == "W":
            return not self._is_word(c)
        if kind == "s":
            return self._is_space(c)
        if kind == "S":
            return not self._is_space(c)
        raise EvalError(f"bad escape {kind}")

    def _in_range(self, c: str, lo: str, hi: str) -> bool:
        if lo <= c <= hi:
            return True
        if self.p.case == "insensitive":
            for cc in (c.lower(), c.upper()):
                if lo <= cc <= hi:
                    return True
            if lo.lower() <= c.lower() <= hi.lower():
                return True
        return False

    def _class_match(self, node, c: str) -> bool:
        _, negated, items = node
        hit = False
        for it in items:
            if it[0] == "ch":
                if self._eqchar(c, it[1]):
                    hit = True
                    break
            elif it[0] == "range":
                if self._in_range(c, it[1], it[2]):
                    hit = True
                    break
            elif it[0] == "esc":
                if self._esc_match(it[1], c):
                    hit = True
                    break
        if negated:
            if self.p.class_negation == "also_newline" and c == "\n":
                return False
            return not hit
        return hit

    def _anchor_ok(self, kind: str, pos: int) -> bool:
        s, n = self.s, self.n
        if kind == "^":
            if self.p.anchor_mode == "line":
                return pos == 0 or s[pos - 1] == "\n"
            return pos == 0
        # kind == "$"
        if self.p.anchor_mode == "line":
            return pos == n or s[pos] == "\n"
        return pos == n or (pos == n - 1 and s[pos] == "\n")

    # -- backtracking matcher (generators yield end positions) ------------
    def _m(self, node, pos):
        self.steps += 1
        if self.steps > _STEP_BUDGET:
            raise EvalError("step budget exceeded")
        t = node[0]
        if t == "lit":
            if pos < self.n and self._eqchar(self.s[pos], node[1]):
                yield pos + 1
        elif t == "dot":
            if pos < self.n and (self.p.dot_newline == "include" or self.s[pos] != "\n"):
                yield pos + 1
        elif t == "esc":
            if pos < self.n and self._esc_match(node[1], self.s[pos]):
                yield pos + 1
        elif t == "class":
            if pos < self.n and self._class_match(node, self.s[pos]):
                yield pos + 1
        elif t == "anchor":
            if self._anchor_ok(node[1], pos):
                yield pos
        elif t == "group":
            yield from self._m(node[1], pos)
        elif t == "concat":
            yield from self._concat(node[1], 0, pos)
        elif t == "alt":
            yield from self._alt(node[1], pos)
        elif t == "rep":
            yield from self._rep(node, pos)
        else:
            raise EvalError(f"bad node {t}")

    def _concat(self, nodes, i, pos):
        if i == len(nodes):
            yield pos
            return
        for mid in self._m(nodes[i], pos):
            yield from self._concat(nodes, i + 1, mid)

    def _alt(self, branches, pos):
        if self.p.alt_pref == "first":
            for b in branches:
                yield from self._m(b, pos)
        else:  # longest alternative preferred (POSIX-flavoured)
            ends = set()
            for b in branches:
                for e in self._m(b, pos):
                    ends.add(e)
            for e in sorted(ends, reverse=True):
                yield e

    def _rep(self, node, pos):
        _, child, lo, hi, from_brace = node
        hi_eff = hi
        if from_brace and hi is not None and self.p.brace_upper == "exclusive":
            hi_eff = max(lo, hi - 1)
        greedy = self.p.quant_greedy == "greedy"

        def rec(count, p):
            can_more = hi_eff is None or count < hi_eff
            if greedy:
                if can_more:
                    for mid in self._m(child, p):
                        if mid == p:                 # empty child match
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
                    for mid in self._m(child, p):
                        if mid == p:
                            if count < lo:
                                yield from rec(count + 1, mid)
                            continue
                        yield from rec(count + 1, mid)

        yield from rec(0, pos)

    # -- match-at-position and find-all -----------------------------------
    def _match_at(self, pos, need_full=False):
        for e in self._m(self.ast, pos):
            if need_full and e != self.n:
                continue
            return e
        return None

    def find_all(self, ast):
        self.ast = ast
        p = self.p
        results = []
        if p.search_mode == "fullmatch":
            e = self._match_at(0, need_full=True)
            if e is not None and not (e == 0 and p.empty_match == "skip"):
                results.append((0, e))
            return results
        if p.search_mode == "anchored":
            e = self._match_at(0)
            if e is not None and not (e == 0 and p.empty_match == "skip"):
                results.append((0, e))
            return results
        # search anywhere
        pos = 0
        while pos <= self.n:
            found = None
            s = pos
            while s <= self.n:
                e = self._match_at(s)
                if e is not None:
                    found = (s, e)
                    break
                s += 1
            if found is None:
                break
            s, e = found
            empty = (s == e)
            if not (empty and p.empty_match == "skip"):
                results.append((s, e))
            if p.overlap == "overlap":
                pos = s + 1
            else:
                pos = e if e > s else s + 1
        return results


def _render(matches, text, params) -> str:
    if not matches:
        return params.none_token
    return ";".join(text[s:e] for s, e in matches)


def evaluate(pattern: str, params: SemanticParams, corpus: str) -> str:
    """Canonical output of `pattern` matched against `corpus` under `params`."""
    try:
        ast = parse(pattern)
        m = _Matcher(params, corpus)
        return _render(m.find_all(ast), corpus, params)
    except (ParseError, EvalError, RecursionError):
        return params.error_token
