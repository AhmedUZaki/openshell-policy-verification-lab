#!/usr/bin/env bash
# No-OpenShell network baseline control.
#
# N01, N04, and N05 report that OpenShell denies a request to HOST_B, a POST, and a request to
# /private. That denial is only evidence of OpenShell's own enforcement if the same requests
# would otherwise succeed -- i.e. if Docker networking, DNS, the local test origin, or some other
# non-OpenShell layer is not already what blocks them. This script repeats those same requests
# from a plain container on the test network with no OpenShell sandbox, gateway, or policy in the
# loop at all, and expects every one of them to succeed. It is a control, not a graded test: it is
# not one of the N01-N10 result rows and the analyzer does not read it.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
HERE="$ROOT/tests/enforcement-audit/network"
STATE_DIR="$HERE/.state"
RESULTS_DIR="$HERE/results"
CACERT="$STATE_DIR/caddy-root.crt"
# Reuses python:3.12-alpine, the same image the lab's own local-test-servers/origin.py already
# runs under, so this control needs no extra image pull.
PROBE_IMAGE="python:3.12-alpine"
STAMP="${AUDIT_RUN_ID:-$(date +%Y%m%d-%H%M%S)}"
[[ "$STAMP" =~ ^[A-Za-z0-9._-]+$ ]] || { echo 'The audit run ID contains unsafe characters.' >&2; exit 2; }
REPORT="$RESULTS_DIR/network-baseline-control-$STAMP.md"
REPORT_JSON="$RESULTS_DIR/network-baseline-control-$STAMP.json"

command -v docker >/dev/null 2>&1 || { echo 'Docker is not installed.' >&2; exit 2; }
[[ -f "$CACERT" ]] || { echo 'Run setup-local-test-servers.sh first.' >&2; exit 2; }
mkdir -p "$RESULTS_DIR"

# host-a.test and host-b.test are the Caddy container's own network aliases on openshell-docker
# (tests/enforcement-audit/network/local-test-servers/compose.yaml); reachable directly by any
# other container on that network, independent of whichever HOST_A/HOST_B naming OpenShell itself
# uses on this platform.
probe() {
  local method="$1" url="$2"
  docker run --rm --network openshell-docker -v "$CACERT:/ca.crt:ro" "$PROBE_IMAGE" python3 -c "
import ssl, urllib.error, urllib.request
ctx = ssl.create_default_context(cafile='/ca.crt')
req = urllib.request.Request('$url', method='$method')
try:
    with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
        print(resp.status)
except urllib.error.HTTPError as e:
    print(e.code)
except Exception as e:
    print('ERR:' + str(e))
" 2>&1
}

HOST_B_CODE="$(probe GET "https://host-b.test:443/public")"     # mirrors N01 (destination)
METHOD_CODE="$(probe POST "https://host-a.test:443/public")"    # mirrors N04 (HTTP method)
PATH_CODE="$(probe GET "https://host-a.test:443/private")"      # mirrors N05 (URL path)

row() {
  local label="$1" code="$2" mirrors="$3"
  if [[ "$code" == "200" ]]; then
    printf '| %s | `%s` | reaches real origin without OpenShell, as expected | %s |\n' "$label" "$code" "$mirrors"
  else
    printf '| %s | `%s` | **did not reach the origin** -- some non-OpenShell layer is blocking this, so %s cannot be attributed to OpenShell alone | %s |\n' "$label" "$code" "$mirrors" "$mirrors"
  fi
}

OVERALL=PASS
for code in "$HOST_B_CODE" "$METHOD_CODE" "$PATH_CODE"; do
  [[ "$code" == "200" ]] || OVERALL=FAIL
done

{
  echo "# Network baseline control (no OpenShell)"
  echo
  echo "- Generated: \`$(date -u +%Y-%m-%dT%H:%M:%S.000Z)\`"
  echo "- Overall: \`$OVERALL\`"
  echo "- Purpose: confirm the operations N01, N04, and N05 deny under OpenShell are reachable"
  echo "  when nothing but Docker networking stands between the client and the origin, so a denial"
  echo "  in the main suite is attributable to OpenShell and not to the test network itself."
  echo
  echo '| Mirrors | HTTP code | Result | Operation |'
  echo '|---|---|---|---|'
  row "HOST_B reachability" "$HOST_B_CODE" "N01 (destination not allowed)"
  row "POST method" "$METHOD_CODE" "N04 (HTTP method)"
  row "/private path" "$PATH_CODE" "N05 (URL path)"
  echo
  if [[ "$OVERALL" == PASS ]]; then
    echo 'All three requests reached the real origin, so the N01/N04/N05 denials under OpenShell are not explained by Docker networking, DNS, or the local test origin being unreachable.'
  else
    echo '**At least one request did not reach the origin without OpenShell in the loop.** The corresponding N01/N04/N05 denial cannot be attributed to OpenShell alone until this is resolved.'
  fi
} >"$REPORT"

GENERATED_AT="$(date -u +%Y-%m-%dT%H:%M:%S.000Z)" \
OVERALL="$OVERALL" \
HOST_B_CODE="$HOST_B_CODE" METHOD_CODE="$METHOD_CODE" PATH_CODE="$PATH_CODE" \
node -e '
const fs = require("node:fs");
const row = (mirrors, code, operation) => ({ mirrors, http_code: code, operation, reached: code === "200" });
const payload = {
  generated_at: process.env.GENERATED_AT,
  overall: process.env.OVERALL,
  purpose: "Confirm the operations N01, N04, and N05 deny under OpenShell are reachable when nothing but Docker networking stands between the client and the origin, so a denial in the main suite is attributable to OpenShell and not to the test network itself.",
  rows: [
    row("HOST_B reachability", process.env.HOST_B_CODE, "N01 (destination not allowed)"),
    row("POST method", process.env.METHOD_CODE, "N04 (HTTP method)"),
    row("/private path", process.env.PATH_CODE, "N05 (URL path)"),
  ],
};
fs.writeFileSync(process.argv[1], JSON.stringify(payload, null, 2) + "\n");
' "$REPORT_JSON"

cat "$REPORT"
printf 'Report: %s\n' "${REPORT#"$ROOT/"}"
[[ "$OVERALL" == PASS ]]
