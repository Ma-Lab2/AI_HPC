#!/usr/bin/env bash
set -euo pipefail

CLUSTER="wm2"
PHASE="core"

usage() {
  echo "usage: $0 [--cluster wm1|wmsk1|wm2] [--phase core|full]" >&2
  exit 2
}

while (($# > 0)); do
  case "$1" in
    --cluster)
      CLUSTER="${2:-}"
      shift 2
      ;;
    --phase)
      PHASE="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      ;;
    *)
      usage
      ;;
  esac
done

if [[ "$PHASE" != "core" && "$PHASE" != "full" ]]; then
  usage
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCENARIO_DIR="${SCRIPT_DIR}/scenarios"
failures=()

echo "=== connection_stability matrix (phase=${PHASE}, cluster=${CLUSTER}) ==="

run_scenario() {
  local id="$1" script="$2" cluster_arg="${3:-}"
  echo ""
  echo "--- Running ${id} ---"
  if [[ -n "$cluster_arg" ]]; then
    if bash "${SCENARIO_DIR}/${script}" "$cluster_arg"; then
      return 0
    fi
  else
    if bash "${SCENARIO_DIR}/${script}"; then
      return 0
    fi
  fi
  failures+=("$id")
  return 1
}

run_scenario S1 S1_campus_no_vpn.sh "$CLUSTER" || true
run_scenario S2 S2_campus_anycast_vpn.sh "$CLUSTER" || true
run_scenario S5 S5_vpn_hot_toggle.sh "$CLUSTER" || true

if [[ "$PHASE" == "full" ]]; then
  echo "S6 (tri-cluster) is only available via run_matrix.ps1; use core phase from WSL." >&2
  exit 2
fi

echo ""
if ((${#failures[@]} == 0)); then
  echo "All scenarios passed."
  exit 0
fi

echo "Failed scenarios: ${failures[*]}"
exit 1
