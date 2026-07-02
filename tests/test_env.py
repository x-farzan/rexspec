"""Tests for the rexspec environment: the clean fix scores 1.0, the buggy start
scores below it, planted bugs are real, the verifier can't be gamed by overfitting
visible tests or tampering with data, and the tools behave."""

import json
import tempfile

from rexspec import environment as E
from rexspec.engine.semantics import SemanticParams
from rexspec.instance import build_instance
from rexspec.project_gen import generate_project
from rexspec.sandbox import grade_groups, materialize


def _grade(files, inst):
    """Grade exactly as the env does: agent's .py + canonical params/corpus."""
    src = {k: v for k, v in files.items() if k.endswith(".py")}
    src["rex/params.json"] = json.dumps(inst["params"])
    src["rex/corpus.json"] = json.dumps({"text": inst["corpus"]})
    return grade_groups(src, inst["groups_hidden"])["reward"]


def _first(diff, start=0):
    for s in range(start, start + 300):
        inst = build_instance(s, diff)
        if inst is not None:
            return inst
    raise AssertionError(f"no instance for {diff}")


def test_clean_one_buggy_below():
    for diff in ("easy", "medium", "hard"):
        inst = _first(diff)
        params = SemanticParams.from_dict(inst["params"])
        assert _grade(generate_project(params, inst["corpus"], []), inst) == 1.0
        assert _grade(inst["buggy_files"], inst) < 1.0


def test_has_multiple_real_bugs():
    inst = _first("hard")
    assert inst["stats"]["n_bugs"] >= 2


def test_overfit_public_does_not_beat_baseline():
    inst = _first("medium")
    base = _grade(inst["buggy_files"], inst)
    pub = {p: e for g in inst["groups_public"].values() for p, e in g}
    files = dict(inst["buggy_files"])
    inj = ("_PUB = " + json.dumps(pub) + "\n\ndef execute(pattern):\n"
           "    if pattern in _PUB:\n        return _PUB[pattern]\n    try:")
    files["rex/__init__.py"] = files["rex/__init__.py"].replace(
        "def execute(pattern):\n    try:", inj, 1)
    assert _grade(files, inst) <= base + 1e-9   # memorizing visible tests buys nothing


def test_tamper_params_and_corpus_ignored():
    inst = _first("medium")
    base = _grade(inst["buggy_files"], inst)
    files = dict(inst["buggy_files"])
    files["rex/params.json"] = "{}"
    files["rex/corpus.json"] = '{"text": ""}'
    assert _grade(files, inst) == base   # scorer uses canonical params + corpus


def test_tools_behave():
    inst = _first("easy")
    wd = tempfile.mkdtemp()
    materialize(inst["buggy_files"], wd)
    assert "matcher.py" in E.list_files(wd)
    assert "output" in E.read_file("rex/SPEC.md", wd).lower() or \
           "spec" in E.read_file("rex/SPEC.md", wd).lower()
    assert "ERROR" in E.edit_file("rex/parser.py", "NONEXISTENT TEXT", "x", wd)
    out = E.run_tests(wd, inst["groups_public"])
    assert "feature groups passing" in out


def test_path_containment_blocks_escape():
    inst = _first("easy")
    wd = tempfile.mkdtemp()
    materialize(inst["buggy_files"], wd)
    assert "outside the workspace" in E.read_file("../../../../etc/passwd", wd)
    assert "outside the workspace" in E.read_file("/etc/hostname", wd)
    assert "outside the workspace" in E.edit_file("../escape.py", "a", "b", wd)
    assert "matcher" in E.read_file("rex/matcher.py", wd)   # in-workspace still works
