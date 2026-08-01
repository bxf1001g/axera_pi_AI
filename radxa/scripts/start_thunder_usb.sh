#!/bin/bash
# Start thunder_server with USB UVC camera (Arducam / webcam on video0).
set -euo pipefail
cd "$(dirname "$0")/.."
USB_DEV="${USB_DEV:-auto}"
STREAM_W="${STREAM_W:-640}"
STREAM_H="${STREAM_H:-480}"

echo "USB camera: $USB_DEV  stream ${STREAM_W}x${STREAM_H}"
echo "Probe first: python3 scripts/camera_probe.py"

exec env PYTHONPATH="$HOME" python3 thunder_server.py \
  --source usb \
  --usb-device "$USB_DEV" \
  --stream-width "$STREAM_W" \
  --stream-height "$STREAM_H" \
  --imgsz 640 \
  --infer-every 2 \
  --conf 0.20 \
  "$@"
