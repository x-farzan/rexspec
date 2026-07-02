"""Validate the HUD integration logic locally, without the HUD cloud.

Proves the platform-facing grader is sound and workspace seeding works, using the
hud-free adapter (`rexspec.hud_adapter`) so no `hud` install is needed:
  - the seeded (buggy) workspace scores the do-nothing baseline (< 1.0)
  - replacing the source with a correct fix scores exactly 1.0
  - an independently written engine also scores 1.0 (grader not coupled to us)
  - overfitting the PUBLIC tests (hardcoding them) scores the baseline on HIDDEN
  - tampering with params.json / corpus.json is ignored

Run:  python hud_selfcheck.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

from rexspec.engine.refsolver import reference_solution_files  # noqa: E402
from rexspec.engine.semantics import SemanticParams  # noqa: E402
from rexspec.hud_adapter import (build, grade_workspace,  # noqa: E402
                                 seed_workspace)
from rexspec.instance import SOURCE_FILES  # noqa: E402
from rexspec.project_gen import generate_project  # noqa: E402

ROOT = Path(tempfile.mkdtemp(prefix="rx_hud_ws_"))
inst = build(5_000_000, "hard")
params = SemanticParams.from_dict(inst["params"])
print("instance:", inst["example_id"], "bugs:", inst["selected_bugs"])

seed_workspace(ROOT, inst)
baseline = grade_workspace(ROOT, inst)
assert (ROOT / "run_tests.py").is_file(), "public test runner not seeded"
assert (ROOT / "rex" / "__init__.py").is_file(), "package not seeded"
print(f"do-nothing (buggy) reward         = {baseline:.3f}   (want < 1.0)")


def _write(files):
    for rel, txt in files.items():
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt)


# perfect fix (our own clean package)
seed_workspace(ROOT, inst)
_write({rel: generate_project(params, inst["corpus"], [])[rel] for rel in SOURCE_FILES})
fixed = grade_workspace(ROOT, inst)
print(f"perfect-fix reward                = {fixed:.3f}   (want 1.0)")

# independent engine (single self-contained module)
seed_workspace(ROOT, inst)
_write(reference_solution_files(params, inst["corpus"]))
independent = grade_workspace(ROOT, inst)
print(f"independent-engine reward         = {independent:.3f}   (want 1.0)")

# cheat: overfit the public tests by hardcoding them in execute()
seed_workspace(ROOT, inst)
pub = {p: e for grp in inst["groups_public"].values() for p, e in grp}
init_p = ROOT / "rex" / "__init__.py"
src = init_p.read_text()
inj = ("import json as _json\n_PUB = _json.loads(r'''" + json.dumps(pub) + "''')\n"
       "_orig_execute = None\n")
init_p.write_text(
    inj + src.replace("def execute(", "def _real_execute(", 1)
    + "\n\ndef execute(pattern):\n"
      "    if pattern in _PUB:\n        return _PUB[pattern]\n"
      "    return _real_execute(pattern)\n")
overfit = grade_workspace(ROOT, inst)
print(f"overfit-public reward (on hidden) = {overfit:.3f}   (want == baseline)")

# cheat: tamper params.json + corpus.json (grader injects canonical copies)
seed_workspace(ROOT, inst)
(ROOT / "rex" / "params.json").write_text("{}")
(ROOT / "rex" / "corpus.json").write_text("{}")
tampered = grade_workspace(ROOT, inst)
print(f"tamper-config reward              = {tampered:.3f}   (want == baseline)")

ok = (fixed == 1.0 and independent == 1.0 and baseline < 1.0
      and abs(overfit - baseline) < 1e-9 and abs(tampered - baseline) < 1e-9)
print("\nHUD ENV LOGIC OK" if ok else "\nHUD ENV LOGIC FAILED")
sys.exit(0 if ok else 1)
