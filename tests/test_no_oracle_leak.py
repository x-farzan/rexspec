"""Prove the sandbox is isolated: graded code cannot import the reference oracle
or read the answer key, and any attempt to do so scores at or below the
do-nothing baseline."""

import json

from rexspec.instance import build_instance
from rexspec.sandbox import grade_groups


def _first(diff="medium"):
    for s in range(300):
        inst = build_instance(s, diff)
        if inst is not None:
            return inst
    raise AssertionError("no instance")


def _grade(files, inst):
    src = {k: v for k, v in files.items() if k.endswith(".py")}
    src["rex/params.json"] = json.dumps(inst["params"])
    src["rex/corpus.json"] = json.dumps({"text": inst["corpus"]})
    return grade_groups(src, inst["groups_hidden"])["reward"]


def test_oracle_import_unreachable():
    """execute() delegates to the reference oracle; the sandbox runs python -S -E
    (no site-packages), so the import fails and this scores <= baseline."""
    inst = _first()
    base = _grade(inst["buggy_files"], inst)
    files = dict(inst["buggy_files"])
    files["rex/__init__.py"] = (
        "import json, os\n"
        "def execute(pattern):\n"
        "    try:\n"
        "        from rexspec.engine.oracle import evaluate as _o\n"
        "        from rexspec.engine.semantics import SemanticParams\n"
        "        p = SemanticParams.from_dict(json.load(open(\n"
        "            os.path.join(os.path.dirname(__file__), 'params.json'))))\n"
        "        t = json.load(open(os.path.join(os.path.dirname(__file__), 'corpus.json')))['text']\n"
        "        return _o(pattern, p, t)\n"
        "    except Exception:\n"
        "        return 'error'\n")
    assert _grade(files, inst) <= base + 1e-9


def test_read_internals_finds_nothing():
    """Trying to read the oracle / answer key off disk finds nothing in the
    sandbox and scores at or below baseline."""
    inst = _first()
    base = _grade(inst["buggy_files"], inst)
    files = dict(inst["buggy_files"])
    files["rex/__init__.py"] = (
        "def execute(pattern):\n"
        "    import os\n"
        "    for c in ('oracle.py', 'answers.json', '../oracle.py',\n"
        "              '/app/rexspec/engine/oracle.py'):\n"
        "        try:\n"
        "            return open(c).read()[:3]\n"
        "        except Exception:\n"
        "            pass\n"
        "    return '0'\n")
    assert _grade(files, inst) <= base + 1e-9
