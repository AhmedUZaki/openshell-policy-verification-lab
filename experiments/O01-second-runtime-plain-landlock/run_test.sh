#!/usr/bin/env bash
# O01 (minimal second-runtime case study): a plain Landlock sandbox, no OpenShell,
# no Docker, no container/overlay filesystem. No root needed (nothing is mounted).
# Usage: run_test.sh [output dir]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/results/run-$(date +%Y%m%d-%H%M%S)}"
command -v python3 >/dev/null 2>&1 || { echo "python3 not found"; exit 1; }
python3 "$HERE/landlock_case_study.py" --out "$OUT"
exit $?
