#!/usr/bin/env bash
# Stage 2 launcher: starts the resumable runner again after a crash, up to 8 times (P12).
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../.worktree" && pwd)" || exit 2
cd "$ROOT/wt-option-b/packages/cda_selfplay" || exit 2
OUT="$ROOT/runs/stage2-option-h/out"
for attempt in 1 2 3 4 5 6 7 8; do
  echo "attempt $attempt $(date -u +%FT%TZ)" >> "$OUT.attempts"
  XLA_PYTHON_CLIENT_PREALLOCATE=false PYTHONUNBUFFERED=1 ~/venvs/jaxbench/bin/python scripts/stage2.py --option-h --plan docs/stage2_plan.json --out "$OUT" >> "$OUT.log" 2>&1
  code=$?
  echo "exit $code $(date -u +%FT%TZ)" >> "$OUT.attempts"
  [ -f "$OUT/summary.json" ] && exit 0
  sleep 10
done
exit 1
