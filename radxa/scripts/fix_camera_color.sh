#!/bin/bash
# Fix IMX415 green/red color rings on Radxa Cubie A7S (A733).
# Source: https://github.com/radxa-build/radxa-a733/issues/3
# Video: https://youtube.com/shorts/yKWK1oklRYw
set -euo pipefail

echo "=== 1. ISP context directory (/mnt) ==="
sudo mkdir -p /mnt
sudo chmod 777 /mnt

echo
echo "=== 2. Update libcedarc (fixes ISP color on r6 images) ==="
cd /tmp
wget -q --show-progress \
  "https://github.com/radxa/allwininer-debian/raw/7f592b79a85cb7b5ef86dabaf2016013b85a8d4d/packages/arm64/libcedarc/libcedarc-dev_2.0.0_arm64.deb" \
  -O libcedarc-dev_2.0.0_arm64.deb
sudo dpkg -i libcedarc-dev_2.0.0_arm64.deb || sudo apt -f install -y
sudo ldconfig
dpkg -l | grep cedarc || true

echo
echo "=== 4. Warm-up capture tests ==="
echo "Try 4K first (IMX415 tuning is often 4K-only on A733)."

CSI_DEV="${CSI_DEVICE:-/dev/video4}"
echo "CSI device: $CSI_DEV (override with CSI_DEVICE=/dev/videoN)"

sudo rm -f /mnt/isp0_* /mnt/isp1_* 2>/dev/null || true

if command -v gst-launch-1.0 >/dev/null 2>&1; then
  echo "4K warm-up (90 frames) on $CSI_DEV ..."
  sudo gst-launch-1.0 -e \
    v4l2src device="$CSI_DEV" num-buffers=90 en-awisp=1 en-largemode=1 \
    ! video/x-raw,format=NV12,width=3840,height=2160,framerate=10/1 \
    ! identity drop-allocation=true \
    ! videoconvert \
    ! jpegenc quality=95 \
    ! multifilesink location=/tmp/4k_%05d.jpg || true
  ls -lh /tmp/4k_*.jpg 2>/dev/null | tail -3 || true
  echo "Check last frame colors: ls -lh /tmp/4k_*.jpg | tail -1"
fi

