#!/usr/bin/env bash
# WSL-native connection stability harness helpers (mirrors measure.ps1).
set -euo pipefail

MEASURE_REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
MEASURE_RESULTS_DIR="${MEASURE_REPO_ROOT}/tests/connection_stability/results"
MEASURE_WSL_TIMING_PATH="${HOME}/.local/share/AI_HPC/otp_timing.json"

resolve_repo_root() {
  if [[ -n "${AI_HPC_ROOT:-}" ]]; then
    printf '%s\n' "$AI_HPC_ROOT"
    return 0
  fi
  printf '%s\n' "$MEASURE_REPO_ROOT"
}

initialize_stability_run() {
  mkdir -p "$MEASURE_RESULTS_DIR"
  rm -f "$MEASURE_WSL_TIMING_PATH"
}

complete_stability_run() {
  :
}

invoke_hpc_harness() {
  local action="$1"
  local cluster="$2"
  local allow_fail=0
  shift 2
  if [[ $# -ge 1 && ( "$1" == "0" || "$1" == "1" ) ]]; then
    allow_fail="$1"
    shift
  fi
  local root
  root="$(resolve_repo_root)"
  local -a cmd=(./scripts/hpc.sh --cluster "$cluster" --action "$action")
  while (($# > 0)); do
    local flag="$1"
    local value="${2:-}"
    shift 2
    cmd+=("$flag" "$value")
  done
  echo "+ (cd $root && ${cmd[*]})" >&2
  local output
  if ! output="$(cd "$root" && "${cmd[@]}" 2>&1)"; then
    echo "$output" >&2
    if [[ "$allow_fail" -eq 1 ]]; then
      return 1
    fi
    die_harness "hpc.sh --action $action failed"
  fi
  printf '%s\n' "$output"
}

die_harness() {
  echo "$1" >&2
  exit 1
}

session_healthy() {
  local cluster="$1"
  local output
  output="$(invoke_hpc_harness session-status "$cluster")"
  local data_ok=0 login_ok=0
  [[ "$output" == *"data=control:ok probe:ok healthy"* ]] && data_ok=1
  [[ "$output" == *"login=control:ok probe:ok healthy"* ]] && login_ok=1
  [[ "$data_ok" -eq 1 && "$login_ok" -eq 1 ]]
}

wait_session_healthy() {
  local cluster="$1"
  local timeout_seconds="${2:-30}"
  local started
  started="$(date +%s)"
  while true; do
    if session_healthy "$cluster"; then
      local now elapsed
      now="$(date +%s)"
      elapsed=$((now - started))
      awk -v s="$elapsed" 'BEGIN { printf "%.3f\n", s }'
      return 0
    fi
    local now elapsed
    now="$(date +%s)"
    elapsed=$((now - started))
    if ((elapsed >= timeout_seconds)); then
      echo "-1"
      return 0
    fi
    sleep 0.5
  done
}

read_wsl_otp_timing_events() {
  if [[ ! -f "$MEASURE_WSL_TIMING_PATH" ]]; then
    return 0
  fi
  cat "$MEASURE_WSL_TIMING_PATH"
}

latest_o2_metrics() {
  local raw o2_seconds=0 o2a_seconds=0
  raw="$(read_wsl_otp_timing_events || true)"
  if [[ -z "$raw" ]]; then
    printf 'o2_seconds=0\no2a_seconds=0\n'
    return 0
  fi
  python3 - "$raw" <<'PY'
import json, sys
raw = sys.argv[1]
try:
    parsed = json.loads(raw)
except json.JSONDecodeError:
    print("o2_seconds=0")
    print("o2a_seconds=0")
    raise SystemExit(0)
if isinstance(parsed, list):
    events = parsed
elif isinstance(parsed, dict) and "events" in parsed:
    events = parsed["events"]
else:
    events = [parsed]
o2 = 0.0
o2a = 0.0
ready = [e for e in events if e.get("event") == "host_ready"]
submitted = [e for e in events if e.get("event") == "otp_submitted"]
feedback = [e for e in events if e.get("event") == "otp_feedback"]
if ready and "o2_seconds" in ready[-1]:
    o2 = float(ready[-1]["o2_seconds"])
if submitted and feedback:
    delta_ms = int(feedback[-1]["unix_ms"]) - int(submitted[-1]["unix_ms"])
    o2a = max(0.0, delta_ms / 1000.0)
print(f"o2_seconds={o2:.3f}")
print(f"o2a_seconds={o2a:.3f}")
PY
}

test_o2_thresholds() {
  local o2="$1" o2a="$2"
  awk -v o2="$o2" -v o2a="$o2a" 'BEGIN {
    o2_ok = (o2 == 0 || o2 <= 5)
    o2a_ok = (o2a == 0 || o2a <= 0.5)
    exit (o2_ok && o2a_ok) ? 0 : 1
  }'
}

write_stability_report() {
  local scenario="$1" cluster="$2" vpn_state="$3" session_healthy_flag="$4"
  local recovery_seconds="$5" o2_seconds="$6" o2a_seconds="$7" pass_flag="$8"
  local timestamp out_path
  timestamp="$(date +%Y%m%d_%H%M%S)"
  out_path="${MEASURE_RESULTS_DIR}/${scenario}_${timestamp}.json"
  python3 - "$out_path" "$scenario" "$cluster" "$vpn_state" \
    "$session_healthy_flag" "$recovery_seconds" "$o2_seconds" "$o2a_seconds" "$pass_flag" <<'PY'
import json, sys
path, scenario, cluster, vpn_state, healthy, recovery, o2, o2a, passed = sys.argv[1:10]
report = {
    "scenario": scenario,
    "cluster": cluster,
    "vpn_state": vpn_state,
    "session_healthy": healthy.lower() == "true",
    "recovery_seconds": float(recovery),
    "o2_seconds": float(o2),
    "o2a_seconds": float(o2a),
    "pass": passed.lower() == "true",
}
with open(path, "w", encoding="utf-8") as handle:
    json.dump(report, handle, indent=2)
    handle.write("\n")
print(path)
PY
  echo ""
  echo "Report: $out_path"
  if [[ "$pass_flag" == "true" ]]; then
    echo "${scenario}: PASS"
  else
    echo "${scenario}: FAIL"
  fi
}

wait_operator_step() {
  local message="$1"
  echo ""
  echo "$message"
  IFS= read -r -p "Press Enter when ready " _ || true
}
