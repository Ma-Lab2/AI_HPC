#!/usr/bin/env bash
# AI_HPC WSL-native CLI (D1–D8). Action names align with hpc_wsl.ps1.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
STATE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/AI_HPC"
TOTP_SEED_FILE="${HPC_TOTP_SEED_FILE:-$STATE_DIR/totp_seed}"
CONTROL_DIR="${HOME}/.ssh/pku_hpc_cm"
CONTROL_PATH="${CONTROL_DIR}/%r@%h:%p"
OTP_TIMING_PATH="${HPC_OTP_TIMING_PATH:-$STATE_DIR/otp_timing.json}"

CLUSTER=""
ACTION=""
LOCAL_PATH=""
REMOTE_PATH=""
REMOTE_COMMAND=""
HOST_ROLE=""
CONFIG_PATH=""
MANIFEST_PATH=""
CASE_ROOT=""
REMOTE_ROOT=""
TRANSFER_PHASE="upload"
TRANSFER_STAGE=""
WAIT_NETWORK=0
WAIT_INTERVAL_SEC=15
WAIT_MAX_SEC=300

usage() {
  cat <<'EOF'
Usage: hpc.sh --cluster wm1|wmsk1|wm2 --action <name> [options]

Actions:
  ensure-session, connect, session-status, close-session, doctor
  upload, download, transfer-apply, run, quota, quota-json
  repair-routes, repair-routes-elevated

Options:
  --local-path PATH
  --remote-path PATH
  --remote-command CMD
  --manifest PATH        transfer-apply: hpc_transfer.toml
  --case-root PATH       transfer-apply: defaults to manifest parent dir
  --remote-root PATH     transfer-apply: remote job/case root (POSIX)
  --phase upload|download transfer-apply phase (default: upload)
  --stage NAME           transfer-apply download when download_default is stage-keyed
  --host-role Data|Login
  --config PATH
  --wait                 On network failure: retry every 15s up to 5min
EOF
}

die() { echo "ERROR: $*" >&2; exit 1; }
# Status chatter always on stderr so stdout stays clean for capture (quota-json / pipeline).
log() { echo "$*" >&2; }
log_dim() { echo "$*" >&2; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --cluster) CLUSTER="${2:-}"; shift 2 ;;
    --action) ACTION="${2:-}"; shift 2 ;;
    --local-path) LOCAL_PATH="${2:-}"; shift 2 ;;
    --remote-path) REMOTE_PATH="${2:-}"; shift 2 ;;
    --remote-command) REMOTE_COMMAND="${2:-}"; shift 2 ;;
    --manifest) MANIFEST_PATH="${2:-}"; shift 2 ;;
    --case-root) CASE_ROOT="${2:-}"; shift 2 ;;
    --remote-root) REMOTE_ROOT="${2:-}"; shift 2 ;;
    --phase) TRANSFER_PHASE="${2:-}"; shift 2 ;;
    --stage) TRANSFER_STAGE="${2:-}"; shift 2 ;;
    --host-role) HOST_ROLE="${2:-}"; shift 2 ;;
    --config) CONFIG_PATH="${2:-}"; shift 2 ;;
    --wait) WAIT_NETWORK=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[[ -n "$ACTION" ]] || { usage; die "--action is required"; }

case "$ACTION" in
  doctor|ensure-session|connect|session-status|close-session|upload|download|transfer-apply|run|quota|quota-json|repair-routes|repair-routes-elevated|probe-network|check-session) ;;
  set-password|password-status|clear-password)
    die "Action '$ACTION' stays on Windows (DPAPI). Use hpc_wsl.ps1."
    ;;
  *) die "unsupported action: $ACTION" ;;
esac

[[ -n "$CLUSTER" ]] || die "--cluster is required for action '$ACTION'"
case "$CLUSTER" in wm1|wmsk1|wm2) ;; *) die "invalid cluster: $CLUSTER" ;; esac

if [[ -z "$CONFIG_PATH" ]]; then
  CONFIG_PATH="$(python3 "${SCRIPT_DIR}/hpc_config_lib.py" resolve --repo-root "$REPO_ROOT" --cluster "$CLUSTER")" \
    || die "could not resolve config for cluster '$CLUSTER'"
fi
[[ -f "$CONFIG_PATH" ]] || die "config not found: $CONFIG_PATH"
python3 "${SCRIPT_DIR}/hpc_config_lib.py" validate "$CONFIG_PATH" >/dev/null \
  || die "invalid config: $CONFIG_PATH (see validate_config.py)"

json_get() {
  # json_get KEY [default]
  local key="$1"
  local default="${2:-}"
  python3 "${SCRIPT_DIR}/hpc_config_lib.py" get "$CONFIG_PATH" "$key" "$default"
}

USER_NAME="$(json_get user)"
LOGIN_HOST="$(json_get login_host)"
DATA_HOST="$(json_get data_host)"
CONTROL_PERSIST="$(json_get control_persist 24h)"
QUOTA_TOOL="$(json_get quota_tool)"
CLUSTER_LABEL="$(json_get cluster_label "$CLUSTER")"
LOGIN_IP="$(python3 - "$CONFIG_PATH" <<'PY'
import json,sys
cfg=json.load(open(sys.argv[1],encoding="utf-8"))
eps=cfg.get("hpc_endpoints") or {}
print(eps.get("login_ip",""))
PY
)"
DATA_IP="$(python3 - "$CONFIG_PATH" <<'PY'
import json,sys
cfg=json.load(open(sys.argv[1],encoding="utf-8"))
eps=cfg.get("hpc_endpoints") or {}
print(eps.get("data_ip",""))
PY
)"
DATA_PROBE_TOKEN="$(json_get data_probe_token "")"
LOGIN_PROBE_TOKEN="$(json_get login_probe_token "")"
TCP_PORT="$(json_get hpc_tcp_port 22)"
BANNER_TIMEOUT="$(json_get hpc_banner_timeout_sec 4)"

[[ -n "$USER_NAME" && -n "$LOGIN_HOST" && -n "$DATA_HOST" ]] || die "incomplete config: $CONFIG_PATH"
if [[ -z "$DATA_PROBE_TOKEN" ]]; then DATA_PROBE_TOKEN="${DATA_HOST%%.*}"; fi
if [[ -z "$LOGIN_PROBE_TOKEN" ]]; then LOGIN_PROBE_TOKEN="${LOGIN_HOST%%.*}"; fi

LOGIN_SPEC="${USER_NAME}@${LOGIN_HOST}"
DATA_SPEC="${USER_NAME}@${DATA_HOST}"

SSH_OPTS=(
  -o PreferredAuthentications=keyboard-interactive,password
  -o PubkeyAuthentication=no
  -o ControlMaster=auto
  -o "ControlPersist=${CONTROL_PERSIST}"
  -o "ControlPath=${CONTROL_PATH}"
  -o ServerAliveInterval=60
  -o ServerAliveCountMax=3
  -o TCPKeepAlive=yes
)

mkdir -p "$CONTROL_DIR" "$STATE_DIR"
chmod 700 "$STATE_DIR" 2>/dev/null || true

POWERSHELL_EXE="${HPC_POWERSHELL_EXE:-/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe}"

resolve_win_root() {
  if [[ -n "${AI_HPC_WIN_ROOT:-}" ]]; then
    printf '%s\n' "$AI_HPC_WIN_ROOT"
    return
  fi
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
  log_dim "+ powershell -File ${ps1} -Cluster ${CLUSTER} -Action ${win_action}"
  "$POWERSHELL_EXE" -NoProfile -File "$ps1" -Cluster "$CLUSTER" -Action "$win_action"
}

probe_banner_one() {
  local host="$1"
  local ip="$2"
  python3 - "$host" "$ip" "$TCP_PORT" "$BANNER_TIMEOUT" <<'PY'
import socket, sys
host, ip, port_s, timeout_s = sys.argv[1:5]
port = int(port_s)
timeout = float(timeout_s)
targets = []
if ip:
    targets.append(ip)
targets.append(host)
last = None
for target in targets:
    try:
        s = socket.create_connection((target, port), timeout=timeout)
        s.settimeout(timeout)
        data = s.recv(64)
        s.close()
        if data.startswith(b"SSH-"):
            sys.exit(0)
        last = f"non-ssh banner from {target}"
    except Exception as e:
        last = f"{target}: {e}"
sys.stderr.write(f"banner fail: {last}\n")
sys.exit(1)
PY
}

probe_network_ok() {
  probe_banner_one "$LOGIN_HOST" "$LOGIN_IP" \
    && probe_banner_one "$DATA_HOST" "$DATA_IP"
}

classify_network_failure() {
  # Best-effort classification via Windows adapters (D4).
  local info
  info="$("$POWERSHELL_EXE" -NoProfile -Command '
$ErrorActionPreference = "SilentlyContinue"
$up = Get-NetAdapter | Where-Object { $_.Status -eq "Up" }
$ivanti = @($up | Where-Object { $_.InterfaceDescription -match "Ivanti|Pulse Secure|Corporate" -or $_.Name -match "Ivanti|Pulse|Corporate" }).Count
$anycast = @($up | Where-Object { $_.InterfaceDescription -match "Anycast" -or $_.Name -match "Anycast" }).Count
$campusGw = @(Get-NetRoute -AddressFamily IPv4 -ErrorAction SilentlyContinue |
  Where-Object { $_.NextHop -like "10.*" -and $_.DestinationPrefix -eq "0.0.0.0/0" }).Count
Write-Output ("ivanti={0};anycast={1};campus_default={2}" -f $ivanti, $anycast, $campusGw)
' 2>/dev/null | tr -d '\r' | tail -n1)"
  local ivanti=0
  if [[ "$info" =~ ivanti=([0-9]+) ]]; then ivanti="${BASH_REMATCH[1]}"; fi
  if [[ "$ivanti" -gt 0 ]]; then
    echo "HPC SSH banner unreachable. Ivanti appears connected but campus path failed — VPN session may be expired; reconnect Ivanti."
  else
    echo "HPC SSH banner unreachable and no campus VPN candidate found. Please open Ivanti (campus VPN) and retry."
  fi
  echo "adapter_probe: ${info:-unavailable}"
}

ensure_network() {
  local started elapsed
  started="$(date +%s)"
  while true; do
    if probe_network_ok; then
      return 0
    fi
    log "Network probe failed; requesting Windows route repair..."
    if invoke_windows_action repair-routes; then
      if probe_network_ok; then
        return 0
      fi
    fi
    classify_network_failure >&2
    if [[ "$WAIT_NETWORK" -ne 1 ]]; then
      return 1
    fi
    elapsed=$(( $(date +%s) - started ))
    if [[ "$elapsed" -ge "$WAIT_MAX_SEC" ]]; then
      log_dim "Gave up after ${WAIT_MAX_SEC}s (--wait)."
      return 1
    fi
    log_dim "Retrying network probe in ${WAIT_INTERVAL_SEC}s (elapsed ${elapsed}s / ${WAIT_MAX_SEC}s)..."
    sleep "$WAIT_INTERVAL_SEC"
  done
}

ssh_check() {
  local spec="$1"
  ssh "${SSH_OPTS[@]}" -O check "$spec" >/dev/null 2>&1
}

ssh_exit_master() {
  local spec="$1"
  ssh "${SSH_OPTS[@]}" -O exit "$spec" >/dev/null 2>&1 || true
}

remove_stale_socket() {
  local host="$1"
  local spec="$2"
  local sock="${CONTROL_DIR}/${USER_NAME}@${host}:22"
  if [[ -S "$sock" ]]; then
    if ! ssh_check "$spec"; then
      rm -f -- "$sock"
    fi
  fi
}

remote_probe() {
  local spec="$1"
  local token="$2"
  local out
  out="$(timeout 5 ssh "${SSH_OPTS[@]}" "$spec" 'echo __hpc_probe_ok__; hostname' 2>/dev/null || true)"
  [[ "$out" == *__hpc_probe_ok__* && "$out" == *"$token"* ]]
}

host_ready() {
  local role="$1"
  local spec token
  if [[ "$role" == "Data" ]]; then
    spec="$DATA_SPEC"; token="$DATA_PROBE_TOKEN"
  else
    spec="$LOGIN_SPEC"; token="$LOGIN_PROBE_TOKEN"
  fi
  ssh_check "$spec" || return 1
  if remote_probe "$spec" "$token"; then
    return 0
  fi
  sleep 0.2
  remote_probe "$spec" "$token"
}

get_dpapi_password() {
  [[ -x "$POWERSHELL_EXE" || -f "$POWERSHELL_EXE" ]] || die "powershell.exe not found: $POWERSHELL_EXE"
  "$POWERSHELL_EXE" -NoProfile -Command '
$ErrorActionPreference = "Stop"
$p = Join-Path $env:LOCALAPPDATA "AI_HPC\hpc_password.dpapi"
if (-not (Test-Path -LiteralPath $p)) { Write-Error "DPAPI password missing. Run hpc_wsl.ps1 -Action set-password on Windows."; exit 1 }
$enc = (Get-Content -LiteralPath $p -Raw -Encoding ASCII).Trim()
$sec = ConvertTo-SecureString $enc
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
try {
  $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  [Console]::Out.Write($plain)
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
}
' | tr -d '\r'
}

open_host_session() {
  local role="$1"
  local spec host token label
  if [[ "$role" == "Data" ]]; then
    spec="$DATA_SPEC"; host="$DATA_HOST"; token="$DATA_PROBE_TOKEN"; label="$DATA_HOST (upload/download)"
  else
    spec="$LOGIN_SPEC"; host="$LOGIN_HOST"; token="$LOGIN_PROBE_TOKEN"; label="$LOGIN_HOST (Slurm control)"
  fi
  remove_stale_socket "$host" "$spec"
  log ">>> Opening SSH ControlMaster for ${spec}"
  local password
  password="$(get_dpapi_password)" || die "failed to decrypt Windows DPAPI password"
  [[ -n "$password" ]] || die "empty DPAPI password"
  mkdir -p "$STATE_DIR"
  export HPC_SSH_PASSWORD="$password"
  export HPC_TOTP_SEED_FILE="$TOTP_SEED_FILE"
  export HPC_OTP_TIMING_PATH="$OTP_TIMING_PATH"
  set +e
  python3 "${SCRIPT_DIR}/hpc_ssh_interactive.py" \
    --spec "$spec" \
    --control-path "$CONTROL_PATH" \
    --persist "$CONTROL_PERSIST" \
    --host-label "$host" \
    --probe-marker "__hpc_probe_ok__" \
    --probe-host-token "$token"
  local rc=$?
  set -e
  unset HPC_SSH_PASSWORD
  password=""
  [[ "$rc" -eq 0 ]] || die "interactive SSH setup failed for ${label} (exit ${rc})"
  host_ready "$role" || die "session not ready after connect for ${label}"
}

ensure_session() {
  ensure_network || die "HPC network path unreachable"
  local need=0
  if ! host_ready Data; then need=1; fi
  if ! host_ready Login; then need=1; fi
  if [[ "$need" -eq 0 ]]; then
    log "SSH sessions already ready for ${DATA_SPEC} and ${LOGIN_SPEC} (ControlMaster + remote probe)."
    return 0
  fi
  log "SSH sessions missing/stale; rebuilding (TOTP auto if seed present)..."
  if ! host_ready Data; then open_host_session Data; fi
  if ! host_ready Login; then open_host_session Login; fi
  host_ready Data && host_ready Login || die "sessions still not ready after rebuild"
  log "SSH sessions confirmed for ${DATA_SPEC} and ${LOGIN_SPEC}."
}

transport_ssh() {
  local spec="$1"
  shift
  ensure_session
  set +e
  ssh "${SSH_OPTS[@]}" "$spec" "$@"
  local rc=$?
  set -e
  if [[ "$rc" -ne 0 ]]; then
    log_dim "SSH transport failed (rc=${rc}); forcing network repair + session rebuild..."
    WAIT_NETWORK=0
    ensure_network || die "network repair failed during transport retry"
    # Force rebuild of the relevant host by exiting master if probe fails
    if [[ "$spec" == "$DATA_SPEC" ]]; then
      if ! host_ready Data; then open_host_session Data; fi
    else
      if ! host_ready Login; then open_host_session Login; fi
    fi
    ssh "${SSH_OPTS[@]}" "$spec" "$@"
  fi
}

transport_scp() {
  local role_spec="$1"
  shift
  ensure_session
  set +e
  scp "${SSH_OPTS[@]}" "$@"
  local rc=$?
  set -e
  if [[ "$rc" -ne 0 ]]; then
    log_dim "SCP failed (rc=${rc}); repairing and retrying..."
    ensure_network || die "network repair failed during scp retry"
    if [[ "$role_spec" == "$DATA_SPEC" ]]; then
      if ! host_ready Data; then open_host_session Data; fi
    else
      if ! host_ready Login; then open_host_session Login; fi
    fi
    scp "${SSH_OPTS[@]}" "$@"
  fi
}

resolve_role_spec() {
  local default_role="$1"
  local role="${HOST_ROLE:-$default_role}"
  case "$role" in
    Data|data) echo "$DATA_SPEC" ;;
    Login|login) echo "$LOGIN_SPEC" ;;
    *) die "invalid --host-role: $role" ;;
  esac
}

action_session_status() {
  local role control probe state label spec
  for role in Data Login; do
    if [[ "$role" == "Data" ]]; then
      label="data"
      spec="$DATA_SPEC"
    else
      label="login"
      spec="$LOGIN_SPEC"
    fi
    if ssh_check "$spec"; then
      control="ok"
    else
      control="no"
    fi
    if [[ "$control" == "ok" ]] && host_ready "$role"; then
      probe="ok"; state="healthy"
    elif [[ "$control" == "ok" ]]; then
      probe="no"; state="stale"
    else
      probe="no"; state="missing"
    fi
    printf '%s=control:%s probe:%s %s\n' "$label" "$control" "$probe" "$state"
  done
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
  echo "Network banner probe:"
  if probe_banner_one "$LOGIN_HOST" "$LOGIN_IP"; then
    echo "  login: ok"
  else
    echo "  login: FAIL"
  fi
  if probe_banner_one "$DATA_HOST" "$DATA_IP"; then
    echo "  data:  ok"
  else
    echo "  data:  FAIL"
  fi
  echo ""
  echo "Session status:"
  action_session_status
  echo ""
  if [[ -f "$TOTP_SEED_FILE" ]]; then
    if python3 "${SCRIPT_DIR}/hpc_totp.py" check --seed-file "$TOTP_SEED_FILE" >/dev/null; then
      echo "TOTP seed: ok ($TOTP_SEED_FILE)"
    else
      echo "TOTP seed: INVALID ($TOTP_SEED_FILE)"
    fi
  else
    echo "TOTP seed: missing ($TOTP_SEED_FILE) — OTP will be interactive"
  fi
  if "$POWERSHELL_EXE" -NoProfile -Command 'Test-Path (Join-Path $env:LOCALAPPDATA "AI_HPC\hpc_password.dpapi")' 2>/dev/null | tr -d '\r' | grep -qi True; then
    echo "DPAPI password: configured"
  else
    echo "DPAPI password: MISSING"
  fi
  # Fail doctor if core probes fail
  probe_network_ok || die "doctor: network banner probe failed"
  host_ready Data && host_ready Login || log_dim "doctor: sessions not ready (run ensure-session)"
}

action_upload() {
  [[ -n "$LOCAL_PATH" && -n "$REMOTE_PATH" ]] || die "upload requires --local-path and --remote-path"
  [[ -e "$LOCAL_PATH" ]] || die "local path not found: $LOCAL_PATH"
  local spec remote remote_parent local_leaf remote_leaf
  spec="$(resolve_role_spec Data)"
  remote="${REMOTE_PATH%/}"
  if [[ -d "$LOCAL_PATH" ]]; then
    local_leaf="$(basename "$LOCAL_PATH")"
    remote_leaf="$(basename "$remote")"
    [[ "$local_leaf" == "$remote_leaf" ]] || die "directory upload requires matching leaf names (local=${local_leaf} remote=${remote_leaf})"
    remote_parent="$(dirname "$remote")"
    [[ "$remote_parent" == "." ]] && remote_parent="/"
    transport_ssh "$spec" "mkdir -p $(printf '%q' "$remote_parent") && rm -rf $(printf '%q' "$remote")"
    transport_scp "$spec" -r "$LOCAL_PATH" "${spec}:${remote_parent}/"
  else
    remote_parent="$(dirname "$remote")"
    [[ "$remote_parent" == "." ]] && remote_parent="/"
    transport_ssh "$spec" "mkdir -p $(printf '%q' "$remote_parent")"
    transport_scp "$spec" "$LOCAL_PATH" "${spec}:${remote}"
  fi
}

action_transfer_apply() {
  [[ -n "$MANIFEST_PATH" ]] || die "transfer-apply requires --manifest"
  [[ -n "$REMOTE_ROOT" ]] || die "transfer-apply requires --remote-root"
  [[ -f "$MANIFEST_PATH" ]] || die "manifest not found: $MANIFEST_PATH"
  case "$TRANSFER_PHASE" in
    upload|download) ;;
    *) die "transfer-apply --phase must be upload or download (got: $TRANSFER_PHASE)" ;;
  esac

  local plan_args=(
    "${SCRIPT_DIR}/hpc_transfer_lib.py" plan
    --manifest "$MANIFEST_PATH"
    --remote-root "$REMOTE_ROOT"
    --phase "$TRANSFER_PHASE"
  )
  if [[ -n "$CASE_ROOT" ]]; then
    plan_args+=(--case-root "$CASE_ROOT")
  fi
  if [[ -n "$TRANSFER_STAGE" ]]; then
    plan_args+=(--stage "$TRANSFER_STAGE")
  fi

  local ops_json
  ops_json="$(python3 "${plan_args[@]}")" || die "transfer plan failed (see stderr)"

  local op_count
  op_count="$(python3 -c 'import json,sys; print(len(json.load(sys.stdin)))' <<<"$ops_json")"
  log "transfer-apply: phase=${TRANSFER_PHASE} ops=${op_count} manifest=${MANIFEST_PATH}"

  local index=0
  while IFS=$'\t' read -r local_path remote_path; do
    index=$((index + 1))
    LOCAL_PATH="$local_path"
    REMOTE_PATH="$remote_path"
    log "transfer-apply [${index}/${op_count}] ${TRANSFER_PHASE}: ${LOCAL_PATH} -> ${REMOTE_PATH}"
    if [[ "$TRANSFER_PHASE" == "upload" ]]; then
      action_upload
    else
      action_download
    fi
  done < <(printf '%s' "$ops_json" | python3 -c 'import json,sys
for op in json.load(sys.stdin):
    print(op["local"] + "\t" + op["remote"])')
}

action_download() {
  [[ -n "$LOCAL_PATH" && -n "$REMOTE_PATH" ]] || die "download requires --local-path and --remote-path"
  local spec remote remote_leaf as_file=0
  spec="$(resolve_role_spec Data)"
  remote="${REMOTE_PATH%/}"
  remote_leaf="$(basename "$remote")"
  if [[ -f "$LOCAL_PATH" ]]; then
    as_file=1
  elif [[ ! -d "$LOCAL_PATH" ]]; then
    if [[ "$LOCAL_PATH" == *.* || "$remote_leaf" == *.* ]]; then
      as_file=1
    fi
  fi
  if [[ "$as_file" -eq 1 ]]; then
    mkdir -p "$(dirname "$LOCAL_PATH")"
    transport_scp "$spec" "${spec}:${remote}" "$LOCAL_PATH"
  else
    mkdir -p "$LOCAL_PATH"
    transport_scp "$spec" -r "${spec}:${remote}" "${LOCAL_PATH}/"
  fi
}

action_run() {
  [[ -n "$REMOTE_COMMAND" ]] || die "run requires --remote-command"
  local spec
  spec="$(resolve_role_spec Login)"
  transport_ssh "$spec" "$REMOTE_COMMAND"
}

action_quota() {
  [[ -n "$QUOTA_TOOL" ]] || die "config has no quota_tool"
  log "Querying storage quota on ${CLUSTER_LABEL} (${QUOTA_TOOL}) via login node."
  transport_ssh "$LOGIN_SPEC" "$QUOTA_TOOL"
}

action_quota_json() {
  [[ -n "$QUOTA_TOOL" ]] || die "config has no quota_tool"
  local raw
  set +e
  raw="$(transport_ssh "$LOGIN_SPEC" "$QUOTA_TOOL" 2>/dev/null)"
  local rc=$?
  set -e
  if [[ "$rc" -ne 0 ]]; then
    python3 - <<PY
import json
print(json.dumps({
  "status": "failed",
  "cluster": "${CLUSTER}",
  "query_command": """${QUOTA_TOOL}""",
  "error": "remote quota command failed (exit ${rc})",
}, indent=2))
PY
    return 1
  fi
  printf '%s\n' "$raw" | python3 "${SCRIPT_DIR}/hpc_quota_lib.py" --cluster "$CLUSTER" --query-command "$QUOTA_TOOL" -
}

case "$ACTION" in
  doctor) action_doctor ;;
  ensure-session) ensure_session ;;
  connect) ensure_session; log "HPC connect: network and SSH sessions ready." ;;
  session-status) action_session_status ;;
  close-session)
    ssh_exit_master "$DATA_SPEC"
    ssh_exit_master "$LOGIN_SPEC"
    log "Closed ControlMaster sessions for ${DATA_SPEC} and ${LOGIN_SPEC}."
    ;;
  probe-network)
    if probe_network_ok; then
      log "banner probe ok for login and data"
    else
      classify_network_failure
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
    ensure_session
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
