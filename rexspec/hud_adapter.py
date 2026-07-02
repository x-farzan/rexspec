"""Platform-agnostic HUD glue for rexspec (no `hud` dependency).

Holds the reusable pieces the HUD entrypoint (`env.py`) needs: build a validated
instance, seed a workspace with the buggy `rex/` package plus a standalone
public-test runner, and grade the agent's final source on the HIDDEN groups with
the SAME sound grader the verifiers env uses. Keeping this hud-free means the
integration logic is fully testable offline via `hud_selfcheck.py`.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .instance import SOURCE_FILES, build_instance
from .sandbox import grade_groups, materialize

PROMPT = """\
The `rex/` package implements a small regex engine specified in `rex/SPEC.md`.
This dialect deviates from Python `re` / PCRE in several rules (greediness, the
dot, anchors, case, alternation, the word/space classes, overlap, empty matches,
brace bounds, ...). The package has several bugs across its modules. Fix the
source so the tests pass.

Use the shell:
- `python run_tests.py` runs the public tests, grouped by feature, and shows which
  groups fail with examples (got vs expected). Run it first.
- read `rex/SPEC.md` for the EXACT intended semantics, and read the modules.
- edit the source to fix the ROOT CAUSE. Do not special-case the specific patterns
  in the test output - grading uses held-out patterns under this same dialect.
- after each change, re-run `python run_tests.py`; watch for regressions.

You are done when all feature groups pass.
"""


def build(seed: int, difficulty: str) -> dict:
    """First valid instance at/after `seed` (build_instance skips some seeds)."""
    s = seed
    for _ in range(400):
        inst = build_instance(s, difficulty)
        if inst is not None:
            return inst
        s += 1
    raise RuntimeError(f"no instance for difficulty={difficulty} near seed={seed}")


def run_tests_script(public_groups: dict) -> str:
    """A standalone (no rexspec import) public-test runner seeded into the
    workspace so the agent gets feedback without seeing the hidden tests."""
    blob = json.dumps(public_groups)
    return (
        "import json, sys\n"
        "try:\n"
        "    import rex\n"
        "except Exception as e:\n"
        "    print('IMPORT ERROR:', type(e).__name__, e); sys.exit(1)\n"
        f"PUBLIC = json.loads(r'''{blob}''')\n"
        "groups_pass = 0\n"
        "for feat, tests in PUBLIC.items():\n"
        "    npass = 0; fails = []\n"
        "    for p, exp in tests:\n"
        "        try: got = rex.execute(p)\n"
        "        except Exception as e: got = '<crash:%s>' % type(e).__name__\n"
        "        if got == exp: npass += 1\n"
        "        elif len(fails) < 3: fails.append((p, got, exp))\n"
        "    ok = npass == len(tests); groups_pass += ok\n"
        "    print(('[PASS] ' if ok else '[FAIL] ') + f'{feat}: {npass}/{len(tests)}')\n"
        "    for p, got, exp in fails:\n"
        "        print(f'    {p!r} -> got {got!r} expected {exp!r}')\n"
        "print(f'{groups_pass}/{len(PUBLIC)} feature groups passing')\n"
    )


def seed_workspace(root: Path, instance: dict) -> None:
    """Reset the workspace and write the buggy package + public test runner."""
    root.mkdir(parents=True, exist_ok=True)
    for child in root.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    materialize(instance["buggy_files"], str(root))
    (root / "run_tests.py").write_text(run_tests_script(instance["groups_public"]))


def grade_workspace(root: Path, instance: dict) -> float:
    """Grade the agent's final source on the HIDDEN groups, clean-checkout style:
    take the agent's .py modules but the canonical params.json / corpus.json, so
    tampering with the config or editing the tests cannot change the score."""
    files = {}
    for rel in SOURCE_FILES:
        p = root / rel
        if p.is_file():
            files[rel] = p.read_text()
    files["rex/params.json"] = json.dumps(instance["params"])
    files["rex/corpus.json"] = json.dumps({"text": instance["corpus"]})
    return grade_groups(files, instance["groups_hidden"])["reward"]
