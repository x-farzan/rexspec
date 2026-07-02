"""verifiers integration: a long-horizon, tool-using debugging environment.

The agent is dropped into a per-rollout copy of a buggy `rex/` package and must
fix it so the hidden, grouped test suite passes. Tools operate on the rollout's
working directory (injected via update_tool_args). Reward is the fraction of
hidden feature groups passing at the end, read from ground truth in a clean
checkout (canonical params.json / corpus.json), never from anything the agent
claims.
"""

from __future__ import annotations

import json
import os
import tempfile

try:
    import verifiers as vf
    from datasets import Dataset
    _Base = vf.StatefulToolEnv
except Exception:  # pragma: no cover - optional extra not installed
    vf = None
    Dataset = None
    _Base = object

from .instance import SOURCE_FILES, build_instance
from .sandbox import grade_groups, materialize, run_patterns

WORKROOT = tempfile.mkdtemp(prefix="rexspec_work_")
DIFFS = ("easy", "medium", "hard")
MAX_READ_CHARS = 14000

SYSTEM_PROMPT = """\
You are a software engineer fixing bugs in a small Python package.

The package `rex/` implements a regex engine whose match semantics are shifted
away from Python `re` / PCRE. Its exact rules are in `rex/SPEC.md`. Its source
modules are:
  rex/lexer.py        pattern tokenizer
  rex/parser.py       pattern parser (-> AST)
  rex/charclass.py    \\d \\w \\s, ranges, [ ] classes, case folding
  rex/quantifier.py   * + ? {m,n} repetition (greedy / lazy, brace bounds)
  rex/anchors.py      ^ and $ (string vs line)
  rex/alternation.py  a|b preference (first / longest)
  rex/matcher.py      AST dispatch + concatenation + match-at-position
  rex/search.py       find-all: search mode, overlap, empty matches
  rex/render.py       join matches into the output string
  rex/__init__.py     wiring (execute)
Several bugs are spread across these modules. Fix them so the tests pass.

Tools: list_files, read_file, search, run_match, run_tests, edit_file.
Recommended loop: run_tests to see failing groups; read SPEC.md and the relevant
module; form a hypothesis; edit_file; run_tests again to confirm.

How to succeed:
- ALWAYS read a file before editing it. For edit_file, copy the EXACT text
  (including indentation) into `old` - the edit fails if `old` is not found
  verbatim.
- Fix the ROOT CAUSE in the source to match SPEC.md. Do not special-case the
  specific patterns in the test output - grading uses held-out patterns.
- Make one change, then run_tests. If a group that was passing now FAILS, your
  edit introduced a regression - fix or revert it.
- Keep going while groups still fail and you have hypotheses. You finish by
  replying with no tool call once run_tests shows all groups passing (or you have
  genuinely exhausted your ideas).
"""


def _rex_dir(workdir: str) -> str:
    return os.path.join(workdir, "rex")


def _read_source(workdir: str) -> dict:
    files = {}
    for rel in SOURCE_FILES:
        p = os.path.join(workdir, rel)
        if os.path.isfile(p):
            with open(p) as f:
                files[rel] = f.read()
    return files


def _current_files(workdir: str) -> dict:
    files = _read_source(workdir)
    for extra in ("rex/params.json", "rex/corpus.json"):
        p = os.path.join(workdir, extra)
        if os.path.isfile(p):
            with open(p) as f:
                files[extra] = f.read()
    return files


def list_files(workdir: str) -> str:
    """List the files in the package with their line counts."""
    dd = _rex_dir(workdir)
    out = []
    for name in sorted(os.listdir(dd)):
        p = os.path.join(dd, name)
        try:
            with open(p) as f:
                n = sum(1 for _ in f)
            out.append(f"rex/{name}  ({n} lines)")
        except (UnicodeDecodeError, IsADirectoryError):
            out.append(f"rex/{name}")
    return "\n".join(out)


def _safe_path(path: str, workdir: str):
    """Resolve `path` under the workspace; return the absolute path only if it
    stays inside. Blocks `..` escapes and absolute paths, so the file tools cannot
    reach the oracle, generator, or anything outside the task workspace."""
    base = os.path.realpath(workdir)
    full = os.path.realpath(os.path.join(base, path))
    if full == base or full.startswith(base + os.sep):
        return full
    return None


def read_file(path: str, workdir: str) -> str:
    """Read a file (e.g. 'rex/matcher.py' or 'rex/SPEC.md'). Returns the contents
    with 1-based line numbers."""
    full = _safe_path(path, workdir)
    if full is None:
        return f"ERROR: path {path!r} is outside the workspace (blocked)."
    if not os.path.isfile(full):
        return f"ERROR: no such file: {path}"
    with open(full) as f:
        text = f.read()
    truncated = ""
    if len(text) > MAX_READ_CHARS:
        text = text[:MAX_READ_CHARS]
        truncated = "\n... (truncated)"
    lines = text.split("\n")
    return "\n".join(f"{i:4d}  {ln}" for i, ln in enumerate(lines, 1)) + truncated


def search(pattern: str, workdir: str) -> str:
    """Search the source modules for a substring; returns matching file:line: text."""
    dd = _rex_dir(workdir)
    hits = []
    for name in sorted(os.listdir(dd)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(dd, name)) as f:
            for i, ln in enumerate(f, 1):
                if pattern in ln:
                    hits.append(f"rex/{name}:{i}: {ln.rstrip()}")
    return "\n".join(hits) if hits else f"(no matches for {pattern!r})"


def run_match(pattern: str, workdir: str) -> str:
    """Run the CURRENT package on one regex pattern (e.g. '\\w+' or 'a.*b') against
    the instance corpus and return what execute() produces - useful for probing."""
    res = run_patterns(_current_files(workdir), [pattern])
    if res["fatal"]:
        return f"IMPORT ERROR: {res['fatal']['detail']}"
    out = res["outputs"][0]
    return f"{pattern!r}  ->  {out!r}"


def edit_file(path: str, old: str, new: str, workdir: str) -> str:
    """Replace the exact unique text `old` with `new` in `path`. `old` must occur
    exactly once - read the file and copy the text precisely."""
    full = _safe_path(path, workdir)
    if full is None:
        return f"ERROR: path {path!r} is outside the workspace (blocked)."
    if not os.path.isfile(full):
        return f"ERROR: no such file: {path}"
    with open(full) as f:
        src = f.read()
    count = src.count(old)
    if count == 0:
        return ("ERROR: `old` text not found. Read the file and copy the exact "
                "text (including indentation).")
    if count > 1:
        return f"ERROR: `old` text occurs {count} times; include more context to make it unique."
    with open(full, "w") as f:
        f.write(src.replace(old, new, 1))
    return f"OK: edited {path}"


def run_tests(workdir: str, public_groups: dict) -> str:
    """Run the (public) test suite, grouped by feature, and report pass/fail per
    group with a few failing examples."""
    files = _current_files(workdir)
    flat, spans = [], {}
    for feat, tests in public_groups.items():
        s = len(flat)
        flat.extend(p for p, _ in tests)
        spans[feat] = (s, len(flat))
    res = run_patterns(files, flat)
    if res["fatal"]:
        return (f"IMPORT ERROR: {res['fatal']['detail']}\n"
                "The package does not import - every test fails until this is fixed.")
    outs = res["outputs"]
    lines, n_groups_pass = [], 0
    for feat, tests in public_groups.items():
        s, e = spans[feat]
        exp = [x for _, x in tests]
        got = outs[s:e]
        npass = sum(g == x for g, x in zip(got, exp))
        ok = npass == len(exp)
        n_groups_pass += ok
        lines.append(f"[{'PASS' if ok else 'FAIL'}] {feat}: {npass}/{len(exp)} patterns pass")
        if not ok:
            shown = 0
            for (p, _), g, x in zip(tests, got, exp):
                if g != x and shown < 3:
                    lines.append(f"      {p!r}  ->  got {g!r}   expected {x!r}")
                    shown += 1
    header = f"{n_groups_pass}/{len(public_groups)} feature groups passing\n"
    return header + "\n".join(lines)


class RexSpecEnv(_Base):
    def __init__(self, **kwargs):
        super().__init__(tools=[], **kwargs)
        self.add_tool(list_files, args_to_skip=["workdir"])
        self.add_tool(read_file, args_to_skip=["workdir"])
        self.add_tool(search, args_to_skip=["workdir"])
        self.add_tool(run_match, args_to_skip=["workdir"])
        self.add_tool(edit_file, args_to_skip=["workdir"])
        self.add_tool(run_tests, args_to_skip=["workdir", "public_groups"])

    async def setup_state(self, state: "vf.State") -> None:
        await super().setup_state(state)
        inst = json.loads(state["info"]["instance_json"])
        wd = tempfile.mkdtemp(prefix="wd_", dir=WORKROOT)
        materialize(inst["buggy_files"], wd)
        state["workdir"] = wd
        state["public_groups"] = inst["groups_public"]
        state["hidden_groups"] = inst["groups_hidden"]
        state["params_json"] = json.dumps(inst["params"])
        state["corpus_json"] = json.dumps({"text": inst["corpus"]})

    def update_tool_args(self, tool_name, tool_args, messages, state, **kwargs) -> dict:
        args = dict(tool_args)
        args["workdir"] = state["workdir"]
        if tool_name == "run_tests":
            args["public_groups"] = state["public_groups"]
        return args


def repair_reward(state) -> float:
    """Fraction of HIDDEN feature groups passing, scored in a clean checkout
    (agent edits to params.json / corpus.json are ignored)."""
    files = _read_source(state["workdir"])
    files["rex/params.json"] = state["params_json"]
    files["rex/corpus.json"] = state["corpus_json"]
    g = grade_groups(files, state["hidden_groups"])
    return float(g["reward"])


QUESTION = ("The `rex/` package has several bugs. Investigate with the tools, "
            "read rex/SPEC.md, and fix the source so all test groups pass. "
            "Start by running the tests.")


def _build_rows(start_seed: int, n_per_diff: int) -> list:
    rows = []
    for diff in DIFFS:
        made, seed = 0, start_seed
        while made < n_per_diff:
            inst = build_instance(seed, diff)
            seed += 1
            if inst is None:
                continue
            rows.append({
                "question": QUESTION,
                "answer": inst["example_id"],
                "info": {"instance_json": json.dumps(inst)},
            })
            made += 1
    return rows


def load_environment(
    n_train_per_difficulty: int = 6,
    n_eval_per_difficulty: int = 4,
    max_turns: int = 40,
    **kwargs,
) -> "vf.Environment":
    if vf is None:
        raise RuntimeError(
            "the verifiers integration needs the optional extra: "
            'pip install -e ".[verifiers]"')
    train = Dataset.from_list(_build_rows(0, n_train_per_difficulty))
    eval_ = Dataset.from_list(_build_rows(1_000_000, n_eval_per_difficulty))
    rubric = vf.Rubric(funcs=[repair_reward], weights=[1.0])
    return RexSpecEnv(
        dataset=train,
        eval_dataset=eval_,
        system_prompt=SYSTEM_PROMPT,
        rubric=rubric,
        max_turns=max_turns,
        **kwargs,
    )
