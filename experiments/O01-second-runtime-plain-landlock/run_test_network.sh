#!/usr/bin/env bash
# O01 network extension: plain Landlock's TCP bind/connect-by-port mediation
# (ABI >= 4, kernel 6.7+). No root needed.
# Usage: run_test_network.sh [output dir]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/results-network/run-$(date +%Y%m%d-%H%M%S)}"
command -v python3 >/dev/null 2>&1 || { echo "python3 not found"; exit 1; }
python3 "$HERE/landlock_network_case_study.py" --out "$OUT"
exit $?
