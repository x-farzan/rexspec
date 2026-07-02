#!/usr/bin/env bash
# Reproduce the receipts from an existing venv (no re-bootstrap). Run verify.sh
# first if you do not have a .venv yet.
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck disable=SC1091
source .venv/bin/activate

python -m analysis.make_eval_set --n 17
python -m analysis.soundness
python -m analysis.ladder
python -m analysis.familiar_fix
python -m analysis.failure_check
python -m analysis.contamination

echo
echo "Optional live leaderboard (needs OPENAI_API_KEY):"
echo "  python -m analysis.leaderboard_run --models MODEL_A MODEL_B --n 4 -k 3 --plan   # cost dry-run"
echo "  OPENAI_API_KEY=sk-... python -m analysis.leaderboard_run --models MODEL_A MODEL_B --n 4 -k 3"
echo "  python -m analysis.leaderboard_report      # writes analysis/out/leaderboard.{json,md}"
