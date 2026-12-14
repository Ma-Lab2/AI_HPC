#!/usr/bin/env bash
# AI_HPC WSL-native CLI (D1–D8). Daily actions; Windows residual entry is internal-only.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
STATE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/AI_HPC"
TOTP_SEED_FILE="${HPC_TOTP_SEED_FILE:-$STATE_DIR/totp_seed}"
CONTROL_DIR="${HOME}/.ssh/pku_hpc_cm"

CLUSTER=""
ACTION=""
LOCAL_PATH=""
REMOTE_PATH=""
REMOTE_COMMAND=""
HOST_ROLE=""
CONFIG_PATH=""
MANIFEST_PATH=""
SCHEMA_PATH=""
CASE_ROOT=""
REMOTE_ROOT=""
TRANSFER_PHASE="upload"
TRANSFER_STAGE=""
WAIT_NETWORK=0
HELP_REQUESTED=0

usage() {
  cat <<'EOF'
Usage: hpc.sh --action <name> [options]
       hpc.sh --cluster wm1|wmsk1|wm2 --action <name> [options]
       hpc.sh manifest-validate [--manifest] PATH [--schema PATH]

Actions:
  store-credentials      save portal password + TOTP seed (no --cluster)
  manifest-validate      validate hpc_transfer.toml against hpc_transfer.v1 (no --cluster)
  ensure-session, session-status, close-session, check-session, doctor
  upload, download, transfer-apply, run, quota, quota-json
  repair-routes, repair-routes-elevated

Options:
  --local-path PATH
  --remote-path PATH
  --remote-command CMD
  --manifest PATH        manifest-validate / transfer-apply: hpc_transfer.toml
  --schema PATH          manifest-validate: optional hpc_transfer.v1.json override
  --case-root PATH       transfer-apply: defaults to manifest parent dir
  --remote-root PATH     transfer-apply: remote job/case root (POSIX)
  --phase upload|download transfer-apply phase (default: upload)
  --stage NAME           transfer-apply download when download_default is stage-keyed
  --host-role Data|Login
  --config PATH
  --wait                 On network failure: retry every 15s up to 5min
EOF
}

usage_manifest_validate() {
  cat <<'EOF'
Usage: hpc.sh --action manifest-validate --manifest PATH [--schema PATH]
       hpc.sh manifest-validate [--manifest] PATH [--schema PATH]

Validate an hpc_transfer.toml manifest against the AI_HPC hpc_transfer.v1 schema.
Does not require --cluster.

Options:
  --manifest PATH        Path to hpc_transfer.toml (or positional PATH)
  --schema PATH          Optional path to hpc_transfer.v1.json (defaults to repo schema)
  -h, --help             Show this help message and exit

Exit codes:
  0  Manifest is valid (stdout: OK summary)
  1  Manifest failed schema/structural validation (stderr: INVALID + errors)
  2  File not found or TOML parse error (stderr: ERROR)
EOF
}

die() { echo "ERROR: $*" >&2; exit 1; }
# Status chatter always on stderr so stdout stays clean for capture (quota-json / pipeline).
log() { echo "$*" >&2; }
log_dim() { echo "$*" >&2; }

if [[ $# -gt 0 && "$1" == "manifest-validate" ]]; then
  ACTION="manifest-validate"
  shift
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --cluster) CLUSTER="${2:-}"; shift 2 ;;
    --action) ACTION="${2:-}"; shift 2 ;;
    --local-path) LOCAL_PATH="${2:-}"; shift 2 ;;
    --remote-path) REMOTE_PATH="${2:-}"; shift 2 ;;
    --remote-command) REMOTE_COMMAND="${2:-}"; shift 2 ;;
    --manifest) [[ $# -ge 2 ]] || die "--manifest requires a value"; MANIFEST_PATH="$2"; shift 2 ;;
    --schema) [[ $# -ge 2 ]] || die "--schema requires a value"; SCHEMA_PATH="$2"; shift 2 ;;
    --case-root) CASE_ROOT="${2:-}"; shift 2 ;;
    --remote-root) REMOTE_ROOT="${2:-}"; shift 2 ;;
    --phase) TRANSFER_PHASE="${2:-}"; shift 2 ;;
    --stage) TRANSFER_STAGE="${2:-}"; shift 2 ;;
    --host-role) HOST_ROLE="${2:-}"; shift 2 ;;
    --config) CONFIG_PATH="${2:-}"; shift 2 ;;
    --wait) WAIT_NETWORK=1; shift ;;
    -h|--help) HELP_REQUESTED=1; shift ;;
    -*) die "unknown argument: $1" ;;
    *)
      if [[ "$ACTION" == "manifest-validate" && -z "$MANIFEST_PATH" ]]; then
        MANIFEST_PATH="$1"
        shift
      else
        die "unknown argument: $1"
      fi
      ;;
  esac
done

if [[ "$HELP_REQUESTED" -eq 1 ]]; then
  if [[ "$ACTION" == "manifest-validate" ]]; then
    usage_manifest_validate
  else
    usage
  fi
  exit 0
fi

[[ -n "$ACTION" ]] || { usage; die "--action is required"; }

case "$ACTION" in
  doctor|ensure-session|session-status|close-session|upload|download|transfer-apply|manifest-validate|run|quota|quota-json|repair-routes|repair-routes-elevated|probe-network|check-session|store-credentials) ;;
  connect)
    die "Action 'connect' is deprecated. Use: ./scripts/hpc.sh --cluster $CLUSTER --action ensure-session"
    ;;
  set-password|password-status|clear-password)
    die "Action '$ACTION' is an internal DPAPI adapter. Use: ./scripts/hpc.sh --action store-credentials"
    ;;
  *) die "unsupported action: $ACTION" ;;
esac

if [[ "$ACTION" == "store-credentials" ]]; then
  mkdir -p "$STATE_DIR"
  chmod 700 "$STATE_DIR" 2>/dev/null || true
  credentials_lib() {
    HPC_TOTP_SEED_FILE="$TOTP_SEED_FILE" python3 "${SCRIPT_DIR}/hpc_credentials_lib.py" "$@"
  }
  credentials_lib store-credentials || die "store-credentials failed"
  exit 0
fi

if [[ "$ACTION" == "manifest-validate" ]]; then
  [[ -n "$MANIFEST_PATH" ]] || die "manifest-validate requires --manifest"
  validate_args=("${SCRIPT_DIR}/validate_manifest.py" "$MANIFEST_PATH")
  if [[ -n "$SCHEMA_PATH" ]]; then
    validate_args+=(--schema "$SCHEMA_PATH")
  fi
  exec python3 "${validate_args[@]}"
fi

[[ -n "$CLUSTER" ]] || die "--cluster is required for action '$ACTION'"
case "$CLUSTER" in wm1|wmsk1|wm2) ;; *) die "invalid cluster: $CLUSTER" ;; esac

if [[ -z "$CONFIG_PATH" ]]; then
  CONFIG_PATH="$(python3 "${SCRIPT_DIR}/hpc_config_lib.py" resolve --repo-root "$REPO_ROOT" --cluster "$CLUSTER")" \
    || die "could not resolve config for cluster '$CLUSTER'"
fi
[[ -f "$CONFIG_PATH" ]] || die "config not found: $CONFIG_PATH"
eval "$(python3 "${SCRIPT_DIR}/hpc_config_lib.py" dump-shell --config "$CONFIG_PATH" --cluster "$CLUSTER")" \
  || die "invalid config: $CONFIG_PATH"
[[ -n "$USER_NAME" && -n "$LOGIN_HOST" && -n "$DATA_HOST" ]] || die "incomplete config: $CONFIG_PATH"

LOGIN_SPEC="${USER_NAME}@${LOGIN_HOST}"
DATA_SPEC="${USER_NAME}@${DATA_HOST}"

mkdir -p "$CONTROL_DIR" "$STATE_DIR"
chmod 700 "$STATE_DIR" 2>/dev/null || true

POWERSHELL_EXE="${HPC_POWERSHELL_EXE:-/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe}"

resolve_win_root() {
  wslpath -w "$REPO_ROOT"
}

win_ps1() {
  local root
  root="$(resolve_win_root)"
  # PowerShell wants backslashes in -File paths when possible.
  printf '%s\n' "${root}\\scripts\\hpc_wsl.ps1"
}

invoke_windows_action() {
  local win_action="$1"
  local ps1
  ps1="$(win_ps1)"
  [[ -x "$POWERSHELL_EXE" || -f "$POWERSHELL_EXE" ]] || die "powershell.exe not found: $POWERSHELL_EXE"
  log_dim "+ powershell -ExecutionPolicy Bypass -File ${ps1} -Cluster ${CLUSTER} -Action ${win_action}"
  "$POWERSHELL_EXE" -NoProfile -ExecutionPolicy Bypass -File "$ps1" -Cluster "$CLUSTER" -Action "$win_action"
}

network_path_lib() {
  python3 "${SCRIPT_DIR}/hpc_network_path_lib.py" "$@" --config "$CONFIG_PATH"
}

credentials_lib() {
  HPC_TOTP_SEED_FILE="$TOTP_SEED_FILE" python3 "${SCRIPT_DIR}/hpc_credentials_lib.py" "$@"
}

probe_network_ok() {
  network_path_lib probe
}

report_network_failure() {
  local repair_needs_elevation=0
  if [[ "${1:-}" == "--repair-needs-elevation" ]]; then
    repair_needs_elevation=1
  fi
  if [[ "$repair_needs_elevation" -eq 1 ]]; then
    network_path_lib classify --repair-needs-elevation >&2 || true
  else
    network_path_lib classify >&2 || true
  fi
}

session_lib() {
  python3 "${SCRIPT_DIR}/hpc_session_lib.py" "$@" --config "$CONFIG_PATH"
}

orchestration_common_args() {
  ORCH_ARGS=(
    --config "$CONFIG_PATH"
    --cluster "$CLUSTER"
    --repo-root "$REPO_ROOT"
  )
  if [[ "$WAIT_NETWORK" -eq 1 ]]; then
    ORCH_ARGS+=(--wait)
  fi
  if [[ -n "$POWERSHELL_EXE" ]]; then
    ORCH_ARGS+=(--powershell-exe "$POWERSHELL_EXE")
  fi
}

orchestration_ensure_session() {
  orchestration_common_args
  python3 "${SCRIPT_DIR}/hpc_orchestration_lib.py" ensure-session "${ORCH_ARGS[@]}"
}

orchestration_ssh() {
  local role="$1"
  shift
  orchestration_common_args
  python3 "${SCRIPT_DIR}/hpc_orchestration_lib.py" ssh "${ORCH_ARGS[@]}" --role "$role" -- "$@"
}

resolve_role() {
  local default_role="$1"
  local role="${HOST_ROLE:-$default_role}"
  case "$role" in
    Data|data) echo "Data" ;;
    Login|login) echo "Login" ;;
    *) die "invalid --host-role: $role" ;;
  esac
}

action_session_status() {
  session_lib status
}

action_doctor() {
  local refreshed_login refreshed_data
  refreshed_login="$(getent hosts "$LOGIN_HOST" | awk '{print $1}' | head -n1)"
  refreshed_data="$(getent hosts "$DATA_HOST" | awk '{print $1}' | head -n1)"
  echo "Config: $CONFIG_PATH"
  echo "Cluster: $CLUSTER ($CLUSTER_LABEL)"
  echo "Mode: wsl_native"
  echo "Login: $LOGIN_SPEC"
  echo "Data:  $DATA_SPEC"
  echo "Resolved IPs: login=${refreshed_login:-?} data=${refreshed_data:-?}"
  echo "Configured IPs: login=${LOGIN_IP:-n/a} data=${DATA_IP:-n/a}"
  printf 'WSL: '; uname -a
  printf 'SSH: '; ssh -V 2>&1
  getent hosts "$LOGIN_HOST" || true
  getent hosts "$DATA_HOST" || true
  echo ""
  network_path_lib doctor || log_dim "doctor: network banner probe failed"
  echo ""
  echo "Session status:"
  action_session_status
  echo ""
  credentials_lib doctor
  echo ""
  if ! session_lib is-healthy --role Data || ! session_lib is-healthy --role Login; then
    log_dim "doctor: sessions not ready (run ensure-session)"
  fi
}

action_upload() {
  [[ -n "$LOCAL_PATH" && -n "$REMOTE_PATH" ]] || die "upload requires --local-path and --remote-path"
  orchestration_common_args
  local upload_args=(
    "${SCRIPT_DIR}/hpc_transfer_lib.py" upload
    --local "$LOCAL_PATH"
    --remote "$REMOTE_PATH"
    "${ORCH_ARGS[@]}"
  )
  if [[ -n "$HOST_ROLE" ]]; then
    upload_args+=(--host-role "$HOST_ROLE")
  fi
  python3 "${upload_args[@]}"
}

action_transfer_apply() {
  [[ -n "$MANIFEST_PATH" ]] || die "transfer-apply requires --manifest"
  [[ -n "$REMOTE_ROOT" ]] || die "transfer-apply requires --remote-root"
  case "$TRANSFER_PHASE" in
    upload|download) ;;
    *) die "transfer-apply --phase must be upload or download (got: $TRANSFER_PHASE)" ;;
  esac

  orchestration_common_args
  local apply_args=(
    "${SCRIPT_DIR}/hpc_transfer_lib.py" apply
    --manifest "$MANIFEST_PATH"
    --remote-root "$REMOTE_ROOT"
    --phase "$TRANSFER_PHASE"
    "${ORCH_ARGS[@]}"
  )
  if [[ -n "$CASE_ROOT" ]]; then
    apply_args+=(--case-root "$CASE_ROOT")
  fi
  if [[ -n "$TRANSFER_STAGE" ]]; then
    apply_args+=(--stage "$TRANSFER_STAGE")
  fi
  if [[ -n "$HOST_ROLE" ]]; then
    apply_args+=(--host-role "$HOST_ROLE")
  fi
  python3 "${apply_args[@]}"
}

action_download() {
  [[ -n "$LOCAL_PATH" && -n "$REMOTE_PATH" ]] || die "download requires --local-path and --remote-path"
  orchestration_common_args
  local download_args=(
    "${SCRIPT_DIR}/hpc_transfer_lib.py" download
    --local "$LOCAL_PATH"
    --remote "$REMOTE_PATH"
    "${ORCH_ARGS[@]}"
  )
  if [[ -n "$HOST_ROLE" ]]; then
    download_args+=(--host-role "$HOST_ROLE")
  fi
  python3 "${download_args[@]}"
}

action_run() {
  [[ -n "$REMOTE_COMMAND" ]] || die "run requires --remote-command"
  orchestration_ssh "$(resolve_role Login)" "$REMOTE_COMMAND"
}

action_quota() {
  [[ -n "$QUOTA_TOOL" ]] || die "config has no quota_tool"
  log "Querying storage quota on ${CLUSTER_LABEL} (${QUOTA_TOOL}) via login node."
  orchestration_ssh Login "$QUOTA_TOOL"
}

action_quota_json() {
  [[ -n "$QUOTA_TOOL" ]] || die "config has no quota_tool"
  local raw rc
  set +e
  raw="$(orchestration_ssh Login "$QUOTA_TOOL")"
  rc=$?
  set -e
  printf '%s\n' "$raw" | python3 "${SCRIPT_DIR}/hpc_quota_lib.py" \
    --cluster "$CLUSTER" \
    --query-command "$QUOTA_TOOL" \
    --remote-rc "$rc" \
    -
}

case "$ACTION" in
  doctor) action_doctor ;;
  ensure-session) orchestration_ensure_session ;;
  session-status) action_session_status ;;
  close-session) session_lib close ;;
  probe-network)
    if probe_network_ok; then
      log "banner probe ok for login and data"
    else
      report_network_failure
      die "banner probe failed"
    fi
    ;;
  repair-routes)
    invoke_windows_action repair-routes
    probe_network_ok || die "repair-routes completed but banner still fails"
    ;;
  repair-routes-elevated)
    invoke_windows_action repair-routes-elevated
    probe_network_ok || die "elevated repair completed but banner still fails"
    ;;
  check-session)
    orchestration_ensure_session || die "ensure-session failed"
    action_session_status
    ;;
  upload) action_upload ;;
  download) action_download ;;
  transfer-apply) action_transfer_apply ;;
  run) action_run ;;
  quota) action_quota ;;
  quota-json) action_quota_json ;;
  *) die "unhandled action: $ACTION" ;;
esac
