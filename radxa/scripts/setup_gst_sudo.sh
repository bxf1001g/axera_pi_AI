#!/bin/bash
# Allow radxa user to run GStreamer for IMX415 ISP without a password prompt.
# Required for thunder_server.py and bird_lora_test.py (en-awisp needs /mnt).
set -euo pipefail

GST="$(command -v gst-launch-1.0)"
if [[ -z "$GST" ]]; then
  echo "Install gstreamer first: sudo apt install -y gstreamer1.0-tools"
  exit 1
fi

RULE="radxa ALL=(ALL) NOPASSWD: ${GST}"
KILL_RULE="radxa ALL=(ALL) NOPASSWD: /usr/bin/pkill, /bin/kill"
FILE="/etc/sudoers.d/axonyx-gst"

echo "$RULE" | sudo tee "$FILE" >/dev/null
echo "$KILL_RULE" | sudo tee -a "$FILE" >/dev/null
sudo chmod 440 "$FILE"
sudo visudo -cf "$FILE"

echo "OK — testing non-interactive gst-launch:"
sudo -n gst-launch-1.0 --version | head -1
echo "Restart thunder_server.py — stream should work without sudo password."
