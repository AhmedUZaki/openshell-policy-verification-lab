#!/usr/bin/env bash
# R02: is the F3_3 bypass specific to overlayfs, or does any secondary mount (e.g. a bind
# mount) trigger it? Runs the Landlock-only harness (no OpenShell, no Docker). Mounting
# needs root, so sudo is used when needed.
# Usage: run_test.sh [runs] [output dir]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
RUNS="${1:-5}"
OUT="${2:-$HERE/results/run-$(date +%Y%m%d-%H%M%S)}"
SUDO=""; [ "$(id -u)" -eq 0 ] || SUDO="sudo"
command -v python3 >/dev/null 2>&1 || { echo "python3 not found"; exit 1; }
$SUDO python3 "$HERE/landlock_bind_mount_test.py" --runs "$RUNS" --out "$OUT"
rc=$?
[ -n "$SUDO" ] && [ -d "$OUT" ] && $SUDO chown -R "$(id -u):$(id -g)" "$OUT"
exit $rc
