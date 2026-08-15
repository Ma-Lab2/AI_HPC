#!/usr/bin/env bash
set -euo pipefail

CLUSTER="${1:-}"
RECOVERY_TIMEOUT_SECONDS="${2:-30}"
if [[ -z "$CLUSTER" ]]; then
  echo "usage: $0 <wm1|wmsk1|wm2> [recovery_timeout_seconds]" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/measure.sh
source "${SCRIPT_DIR}/../lib/measure.sh"

initialize_stability_run
trap complete_stability_run EXIT

wait_operator_step "S5 prep: Ensure VPN state is stable and session is healthy, then press Enter."
invoke_hpc_harness ensure-session "$CLUSTER" >/dev/null
if ! session_healthy "$CLUSTER"; then
  echo "Session is not healthy before VPN toggle." >&2
  exit 1
fi

wait_operator_step "S5: Toggle Anycast VPN (ON<->OFF) while keeping campus WLAN, then press Enter."
invoke_hpc_harness repair-routes "$CLUSTER" 1 >/dev/null || true
recovery="$(wait_session_healthy "$CLUSTER" "$RECOVERY_TIMEOUT_SECONDS")"
if ! python3 - "$recovery" <<'PY'
import sys
sys.exit(0 if float(sys.argv[1]) >= 0 else 1)
PY
then
  invoke_hpc_harness ensure-session "$CLUSTER" 1 >/dev/null || true
  recovery="$(wait_session_healthy "$CLUSTER" "$RECOVERY_TIMEOUT_SECONDS")"
fi

healthy=0
if python3 - "$recovery" <<'PY'
import sys
sys.exit(0 if float(sys.argv[1]) >= 0 else 1)
PY
then
  session_healthy "$CLUSTER" && healthy=1
fi

eval "$(latest_o2_metrics)"
o2_ok=0
test_o2_thresholds "$o2_seconds" "$o2a_seconds" && o2_ok=1

read -r pass recovery_display < <(python3 - "$recovery" "$RECOVERY_TIMEOUT_SECONDS" "$healthy" "$o2_ok" <<'PY'
import sys
recovery = float(sys.argv[1])
timeout = float(sys.argv[2])
healthy = int(sys.argv[3])
o2_ok = int(sys.argv[4])
ok = healthy == 1 and recovery >= 0 and recovery <= timeout and o2_ok == 1
display = max(0.0, recovery) if recovery >= 0 else 0.0
print("true" if ok else "false", f"{display:g}")
PY
)

write_stability_report S5 "$CLUSTER" hot_toggle "$([[ "$healthy" -eq 1 ]] && echo true || echo false)" "$recovery_display" "$o2_seconds" "$o2a_seconds" "$pass"
[[ "$pass" == true ]]
