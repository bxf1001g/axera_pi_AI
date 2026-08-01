#!/bin/bash
# Quick IMX415 still capture - run on Cubie after camera overlay is enabled.
set -euo pipefail

DEVICE="${1:-/dev/video0}"
OUT="${2:-/tmp/cubie_cam_test.jpg}"
WIDTH="${3:-1920}"
HEIGHT="${4:-1080}"
BUFFERS="${5:-60}"
LARGE=0

if [[ "$WIDTH" -ge 3840 ]]; then
  LARGE=1
  DEVICE="/dev/video1"
fi

echo "Device: $DEVICE  ${WIDTH}x${HEIGHT}  large_mode=$LARGE  buffers=$BUFFERS"

sudo gst-launch-1.0 -e \
  v4l2src device="$DEVICE" num-buffers="$BUFFERS" en-awisp=1 "en-largemode=$LARGE" \
  ! "video/x-raw,format=NV12,width=${WIDTH},height=${HEIGHT},framerate=30/1" \
  ! identity drop-allocation=true \
  ! videoconvert \
  ! jpegenc quality=95 \
  ! multifilesink location="${OUT%.jpg}_%05d.jpg"

LAST=$(ls -1 "${OUT%.jpg}"_*.jpg 2>/dev/null | tail -1)
if [[ -n "$LAST" ]]; then
  cp "$LAST" "$OUT"
  echo "Saved: $OUT (from $LAST)"
  ls -lh "$OUT"
fi
