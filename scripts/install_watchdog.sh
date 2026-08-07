#!/usr/bin/env bash
# Install systemd --user timer for AI_HPC session watchdog (D6).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UNIT_SRC="${SCRIPT_DIR}/systemd"
UNIT_DST="${HOME}/.config/systemd/user"
mkdir -p "$UNIT_DST"
cp -f "${UNIT_SRC}/hpc-session-watchdog.service" "${UNIT_DST}/"
cp -f "${UNIT_SRC}/hpc-session-watchdog.timer" "${UNIT_DST}/"
systemctl --user daemon-reload
systemctl --user enable --now hpc-session-watchdog.timer
systemctl --user status hpc-session-watchdog.timer --no-pager || true
echo "Installed. Linger (survives logout): sudo loginctl enable-linger $(whoami)"
