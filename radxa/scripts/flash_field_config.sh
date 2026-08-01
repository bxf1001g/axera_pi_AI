#!/bin/bash
# Apply flashed field config: install systemd unit and restart thunder_server.
set -euo pipefail

export AXONYX_SUDO_PW="${AXONYX_SUDO_PW:-radxa}"
CFG="$HOME/.axonyx/field_config.json"

if [ ! -f "$CFG" ]; then
  echo "Missing $CFG — use Flash to Cubie in the diag tool first."
  exit 1
fi

python3 "$HOME/radxa/scripts/install_thunder_from_config.py"
echo "$AXONYX_SUDO_PW" | sudo -S systemctl restart axonyx-thunder.service
echo "axonyx-thunder restarted — will auto-start on every power-on."
systemctl is-enabled axonyx-thunder.service || true
