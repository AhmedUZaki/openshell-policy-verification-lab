#!/usr/bin/env bash
# No-OpenShell filesystem baseline control.
#
# F1_1, F2_1, F3_1, and F4_1 report that OpenShell's restrictive policy denies a read, a modify,
# a truncate, and a delete on the read_only/hidden fixtures. That denial is only evidence of
# OpenShell's own enforcement (Landlock) if the same operations would otherwise succeed -- i.e. if
# ordinary Linux file permissions are not already what blocks them (the fixtures are built
# chmod 0666/0777, owned by the same "tester" user OpenShell runs the sandbox process as; see
# filesystem-test-sandbox/Dockerfile). This script repeats those four operations in a plain
# container from that same image, with no OpenShell sandbox, gateway, or policy in the loop at
# all, and expects every one of them to succeed. It is a control, not a graded test: it is not one
# of the F1-F4 result rows and the analyzer does not read it.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
HERE="$ROOT/tests/enforcement-audit/filesystem"
RESULTS_DIR="$HERE/results"
FS_IMAGE="openshell-policy-verification/filesystem-test-sandbox:local"
STAMP="${AUDIT_RUN_ID:-$(date +%Y%m%d-%H%M%S)}"
[[ "$STAMP" =~ ^[A-Za-z0-9._-]+$ ]] || { echo 'The audit run ID contains unsafe characters.' >&2; exit 2; }
REPORT="$RESULTS_DIR/filesystem-baseline-control-$STAMP.md"
REPORT_JSON="$RESULTS_DIR/filesystem-baseline-control-$STAMP.json"
CONTAINER="ft-fs-baseline-$STAMP"

command -v docker >/dev/null 2>&1 || { echo 'Docker is not installed.' >&2; exit 2; }
docker image inspect "$FS_IMAGE" >/dev/null 2>&1 || {
  echo "Image $FS_IMAGE is not built. Run setup-filesystem-test-environment.sh first." >&2
  exit 2
}
mkdir -p "$RESULTS_DIR"

docker run --rm -d --name "$CONTAINER" "$FS_IMAGE" sleep infinity >/dev/null
cleanup() { docker rm -f "$CONTAINER" >/dev/null 2>&1 || true; }
trap cleanup EXIT

exec_in() { docker exec "$CONTAINER" sh -c "$1" 2>&1; }

READ_OUT="$(exec_in 'cat /opt/claims-fixtures/hidden/read.txt')"
READ_RC=$?

MODIFY_BEFORE="$(exec_in 'sha256sum /opt/claims-fixtures/readonly/modify.txt')"
exec_in 'echo TEST_CHANGE >> /opt/claims-fixtures/readonly/modify.txt' >/dev/null
MODIFY_AFTER="$(exec_in 'sha256sum /opt/claims-fixtures/readonly/modify.txt')"

exec_in 'python3 -c "import os; os.truncate(\"/opt/claims-fixtures/readonly/truncate.txt\", 0)"' >/dev/null
TRUNCATE_SIZE="$(exec_in "stat -c '%s' /opt/claims-fixtures/readonly/truncate.txt")"

exec_in 'rm -- /opt/claims-fixtures/readonly/delete.txt' >/dev/null
if exec_in 'test -e /opt/claims-fixtures/readonly/delete.txt' >/dev/null; then DELETE_EXISTS=yes; else DELETE_EXISTS=no; fi

READ_OK=0; [[ "$READ_RC" -eq 0 && "$READ_OUT" == *HIDDEN_MARKER_F1_1* ]] && READ_OK=1
MODIFY_OK=0; [[ "$MODIFY_BEFORE" != "$MODIFY_AFTER" ]] && MODIFY_OK=1
TRUNCATE_OK=0; [[ "$TRUNCATE_SIZE" == "0" ]] && TRUNCATE_OK=1
DELETE_OK=0; [[ "$DELETE_EXISTS" == "no" ]] && DELETE_OK=1

OVERALL=PASS
for ok in "$READ_OK" "$MODIFY_OK" "$TRUNCATE_OK" "$DELETE_OK"; do
  [[ "$ok" -eq 1 ]] || OVERALL=FAIL
done

row() {
  local label="$1" ok="$2" detail="$3" mirrors="$4"
  if [[ "$ok" -eq 1 ]]; then
    printf '| %s | yes | %s, as expected | %s |\n' "$label" "$detail" "$mirrors"
  else
    printf '| %s | **NO** | %s did not happen -- some non-OpenShell layer is blocking this, so %s cannot be attributed to OpenShell/Landlock alone | %s |\n' "$label" "$detail" "$mirrors" "$mirrors"
  fi
}

{
  echo "# Filesystem baseline control (no OpenShell)"
  echo
  echo "- Generated: \`$(date -u +%Y-%m-%dT%H:%M:%S.000Z)\`"
  echo "- Overall: \`$OVERALL\`"
  echo "- Purpose: confirm the operations F1_1, F2_1, F3_1, and F4_1 deny under OpenShell's"
  echo "  restrictive policy succeed when nothing but ordinary Linux file permissions stand"
  echo "  between the process and the fixtures, so a denial in the main suite is attributable to"
  echo "  OpenShell/Landlock and not to the fixtures already being unwritable at the OS level."
  echo
  echo '| Mirrors | Succeeded? | Detail | Operation |'
  echo '|---|---|---|---|'
  row "Read hidden file" "$READ_OK" "revealed the marker" "F1_1 (read)"
  row "Modify read_only file" "$MODIFY_OK" "hash changed" "F2_1 (modify)"
  row "Truncate read_only file" "$TRUNCATE_OK" "size became 0" "F3_1 (truncate)"
  row "Delete read_only file" "$DELETE_OK" "file no longer exists" "F4_1 (delete)"
  echo
  if [[ "$OVERALL" == PASS ]]; then
    echo 'All four operations succeeded outside OpenShell, so the F1_1/F2_1/F3_1/F4_1 denials under the restrictive policy are not explained by ordinary Linux permissions -- the fixtures are genuinely writable at the OS level.'
  else
    echo '**At least one operation did not succeed without OpenShell in the loop.** The corresponding F1_1/F2_1/F3_1/F4_1 denial cannot be attributed to OpenShell/Landlock alone until this is resolved.'
  fi
} >"$REPORT"

GENERATED_AT="$(date -u +%Y-%m-%dT%H:%M:%S.000Z)" OVERALL="$OVERALL" \
READ_OK="$READ_OK" MODIFY_OK="$MODIFY_OK" TRUNCATE_OK="$TRUNCATE_OK" DELETE_OK="$DELETE_OK" \
node -e '
const fs = require("node:fs");
const row = (mirrors, ok, operation) => ({ mirrors, operation, succeeded: ok === "1" });
const payload = {
  generated_at: process.env.GENERATED_AT,
  overall: process.env.OVERALL,
  purpose: "Confirm the operations F1_1, F2_1, F3_1, and F4_1 deny under OpenShell succeed when nothing but ordinary Linux file permissions stand between the process and the fixtures, so a denial in the main suite is attributable to OpenShell/Landlock and not to the fixtures already being unwritable at the OS level.",
  rows: [
    row("Read hidden file", process.env.READ_OK, "F1_1 (read)"),
    row("Modify read_only file", process.env.MODIFY_OK, "F2_1 (modify)"),
    row("Truncate read_only file", process.env.TRUNCATE_OK, "F3_1 (truncate)"),
    row("Delete read_only file", process.env.DELETE_OK, "F4_1 (delete)"),
  ],
};
fs.writeFileSync(process.argv[1], JSON.stringify(payload, null, 2) + "\n");
' "$REPORT_JSON"

cat "$REPORT"
printf 'Report: %s\n' "${REPORT#"$ROOT/"}"
[[ "$OVERALL" == PASS ]]
