#!/usr/bin/env bash
# Install systemd --user timer for AI_HPC session watchdog (D6).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
UNIT_SRC="${SCRIPT_DIR}/systemd"
UNIT_DST="${HOME}/.config/systemd/user"
mkdir -p "$UNIT_DST"
sed "s|@AI_HPC_ROOT@|${REPO_ROOT}|g" \
  "${UNIT_SRC}/hpc-session-watchdog.service" > "${UNIT_DST}/hpc-session-watchdog.service"
cp -f "${UNIT_SRC}/hpc-session-watchdog.timer" "${UNIT_DST}/"
systemctl --user daemon-reload
systemctl --user enable --now hpc-session-watchdog.timer
systemctl --user status hpc-session-watchdog.timer --no-pager || true
echo "Installed. Linger (survives logout): sudo loginctl enable-linger $(whoami)"
