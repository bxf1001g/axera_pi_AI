#!/bin/bash
# Quick IMX415 node test — run on Cubie
set -u
echo "=== devices ==="
v4l2-ctl --list-devices 2>/dev/null || true
echo
for d in /dev/video0 /dev/video1 /dev/video4 /dev/video5; do
  [ -e "$d" ] || continue
  echo "=== $d @ 1920x1080 fps=30 lm=0 ==="
  if timeout 12 sudo gst-launch-1.0 -q \
    v4l2src device="$d" num-buffers=3 en-awisp=1 en-largemode=0 \
    ! video/x-raw,format=NV12,width=1920,height=1080,framerate=30/1 \
    ! fakesink 2>/tmp/gst_test.log; then
    echo "RESULT: OK"
  else
    ec=$?
    if grep -q "event select timeout" /tmp/gst_test.log 2>/dev/null; then
      echo "RESULT: ISP_TIMEOUT (exit=$ec)"
    else
      echo "RESULT: FAIL (exit=$ec)"
      tail -3 /tmp/gst_test.log 2>/dev/null
    fi
  fi
  sudo pkill -9 -f "gst-launch.*$d" 2>/dev/null || true
  sleep 1
done
echo
echo "=== last I2C / vin ==="
echo radxa | sudo -S dmesg 2>/dev/null | grep -iE 'VIN_DEV_I2C|imx415|sensor_s_stream' | tail -12
