#!/usr/bin/env bash
# Passive + periodic ensure-session for configured clusters (D6).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HPC_SH="${SCRIPT_DIR}/hpc.sh"
CLUSTERS="${HPC_WATCHDOG_CLUSTERS:-wm2}"
IFS=',' read -r -a cluster_list <<< "$CLUSTERS"
rc=0
for cluster in "${cluster_list[@]}"; do
  cluster="$(echo "$cluster" | tr -d '[:space:]')"
  [[ -n "$cluster" ]] || continue
  echo "[watchdog] ensure-session cluster=${cluster}"
  if ! "$HPC_SH" --cluster "$cluster" --action ensure-session; then
    echo "[watchdog] FAILED cluster=${cluster}" >&2
    rc=1
  fi
done
exit "$rc"
