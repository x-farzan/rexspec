#!/usr/bin/env bash
# Model-free verification: everything a reviewer needs to trust the environment,
# with no API key required. Bootstraps a venv, installs the package, runs the unit
# tests, builds the held-out eval set, and produces every receipt.
set -euo pipefail
cd "$(dirname "$0")"

PY=${PY:-python3}
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -q --upgrade pip
pip install -q -e ".[dev,verifiers]"

echo "== unit tests =="
python -m pytest tests/ -q

echo "== HUD grader self-check (offline) =="
python hud_selfcheck.py

echo "== build held-out eval set =="
python -m analysis.make_eval_set --n 17

echo "== soundness (cheat battery) =="
python -m analysis.soundness

echo "== capability ladder =="
python -m analysis.ladder

echo "== familiar-fix (out-of-distribution) =="
python -m analysis.familiar_fix

echo "== failure attribution =="
python -m analysis.failure_check

echo "== contamination / originality =="
python -m analysis.contamination

echo
echo "All model-free checks complete. Receipts are in analysis/out/."
