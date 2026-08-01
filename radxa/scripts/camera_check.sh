#!/bin/bash
# Print camera-related diagnostics on Radxa Cubie A7S.
set -u

echo "=== OS ==="
uname -a
grep PRETTY_NAME /etc/os-release 2>/dev/null || true

echo
echo "=== Video devices ==="
ls -l /dev/video* 2>/dev/null || echo "(none - enable camera in rsetup and reboot)"

echo
echo "=== v4l2-ctl ==="
if command -v v4l2-ctl >/dev/null 2>&1; then
  v4l2-ctl --list-devices 2>/dev/null || true
else
  echo "v4l2-ctl not installed (sudo apt install v4l-utils)"
fi

echo
echo "=== GStreamer ==="
if command -v gst-launch-1.0 >/dev/null 2>&1; then
  gst-launch-1.0 --version | head -1
  gst-inspect-1.0 omxmjpegvideoenc >/dev/null 2>&1 && echo "omxmjpegvideoenc: OK" || echo "omxmjpegvideoenc: missing (use --software-jpeg)"
else
  echo "gst-launch-1.0 not installed"
fi

echo
echo "=== IQ / tuning files ==="
ls /etc/iqfiles/imx415* 2>/dev/null || echo "(no imx415 iq files yet)"

echo
echo "=== Overlay hint ==="
echo "If no /dev/video*, run: sudo rsetup -> Enable Radxa Camera 4K on CAM1 -> reboot"
