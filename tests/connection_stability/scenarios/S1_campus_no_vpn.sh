#!/usr/bin/env bash
set -euo pipefail

CLUSTER="${1:-}"
if [[ -z "$CLUSTER" ]]; then
  echo "usage: $0 <wm1|wmsk1|wm2>" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/measure.sh
source "${SCRIPT_DIR}/../lib/measure.sh"

initialize_stability_run
trap complete_stability_run EXIT

wait_operator_step "S1: Ensure campus WLAN is active and Anycast VPN is OFF, then press Enter."
invoke_hpc_harness ensure-session "$CLUSTER" >/dev/null
healthy=0
session_healthy "$CLUSTER" && healthy=1
eval "$(latest_o2_metrics)"
o2_ok=0
test_o2_thresholds "$o2_seconds" "$o2a_seconds" && o2_ok=1
pass=false
[[ "$healthy" -eq 1 && "$o2_ok" -eq 1 ]] && pass=true
write_stability_report S1 "$CLUSTER" campus_wlan_no_anycast "$([[ "$healthy" -eq 1 ]] && echo true || echo false)" 0 "$o2_seconds" "$o2a_seconds" "$pass"
[[ "$pass" == true ]]
