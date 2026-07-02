"""Tests for the HUD adapter and the independent reference engine: the seeded
workspace scores the baseline, a correct fix (ours) and an independently written
single-file engine both score 1.0, and config tampering is ignored."""

import tempfile
from pathlib import Path

from rexspec.engine.refsolver import reference_solution_files
from rexspec.engine.semantics import SemanticParams
from rexspec.hud_adapter import build, grade_workspace, seed_workspace
from rexspec.instance import SOURCE_FILES
from rexspec.project_gen import generate_project


def _write(root, files):
    for rel, txt in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt)


def test_hud_grader_sound():
    inst = build(5_000_000, "hard")
    params = SemanticParams.from_dict(inst["params"])
    root = Path(tempfile.mkdtemp(prefix="rx_hud_test_"))

    seed_workspace(root, inst)
    baseline = grade_workspace(root, inst)
    assert (root / "run_tests.py").is_file()
    assert baseline < 1.0

    seed_workspace(root, inst)
    _write(root, {rel: generate_project(params, inst["corpus"], [])[rel]
                  for rel in SOURCE_FILES})
    assert grade_workspace(root, inst) == 1.0

    # config tampering is ignored (grader injects canonical copies)
    (root / "rex" / "params.json").write_text("{}")
    (root / "rex" / "corpus.json").write_text('{"text": ""}')
    assert grade_workspace(root, inst) == 1.0


def test_independent_engine_scores_one():
    """A separately written single-file engine matches the oracle on hidden
    tests, proving the grader is not coupled to our own package structure."""
    inst = build(5_000_100, "medium")
    params = SemanticParams.from_dict(inst["params"])
    root = Path(tempfile.mkdtemp(prefix="rx_indep_test_"))
    seed_workspace(root, inst)
    _write(root, reference_solution_files(params, inst["corpus"]))
    assert grade_workspace(root, inst) == 1.0
