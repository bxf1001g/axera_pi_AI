#!/bin/bash
# Find which sunxi-vin /dev/videoN supports IMX415 on Cubie A7S.
# Run on board: bash ~/radxa/scripts/imx415_probe.sh
set -u

echo "=== v4l2 devices ==="
v4l2-ctl --list-devices 2>/dev/null || true

try_gst() {
  local dev="$1" w="$2" h="$3" lm="$4"
  echo -n "  gst $dev ${w}x${h} largemode=$lm: "
  if sudo gst-launch-1.0 -q \
    v4l2src device="$dev" num-buffers=5 en-awisp=1 "en-largemode=$lm" \
    ! "video/x-raw,format=NV12,width=${w},height=${h},framerate=15/1" \
    ! fakesink 2>/dev/null; then
    echo "OK"
    return 0
  fi
  echo "FAIL"
  return 1
}

echo
echo "=== GStreamer probe (sunxi-vin nodes) ==="
for n in 2 3 4 5; do
  dev="/dev/video$n"
  [[ -e "$dev" ]] || continue
  echo "--- $dev ---"
  fmts=$(v4l2-ctl -d "$dev" --list-formats-ext 2>/dev/null | head -8)
  echo "$fmts"
  if echo "$fmts" | grep -q MJPG; then
    echo "  (skip: MJPEG node — not IMX415 ISP; likely wrong device for en-awisp)"
    continue
  fi
  try_gst "$dev" 1920 1080 0 || true
  try_gst "$dev" 1920 1080 1 || true
  try_gst "$dev" 3840 2160 1 || true
done

echo
echo "=== media1 topology (CSI sensor links) ==="
media-ctl -d /dev/media1 -p 2>/dev/null | head -40 || echo "media-ctl not available"

echo
echo "=== kernel IMX415 / CSI messages ==="
dmesg 2>/dev/null | grep -iE 'imx415|imx|sunxi.*vin|camera' | tail -15 || true

echo
echo "=== Suggested bird_lora_test (use device that showed OK above) ==="
echo "sudo PYTHONPATH=\$HOME python3 ~/radxa/bird_lora_test.py --dry-run --debug \\"
echo "  --source imx415 --capture-device /dev/video4 \\"
echo "  --capture-width 1920 --capture-height 1080 --no-large-mode \\"
echo "  --stream-width 1920 --stream-height 1080 --imgsz 640 --infer-every 3 --conf 0.20 --stream-port 8082"
