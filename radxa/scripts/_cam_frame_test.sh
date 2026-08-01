#!/bin/bash
# Decisive IMX415 test: does the sensor actually deliver frames?
# Writes JPEGs to a file and reports byte count per node.
set -u
PW=radxa

echo "$PW" | sudo -S pkill -9 -f gst-launch 2>/dev/null
sleep 1

for d in /dev/video0 /dev/video5 /dev/video4 /dev/video1; do
  [ -e "$d" ] || continue
  out="/tmp/cam_$(basename "$d").jpg"
  rm -f "$out"
  echo "=== $d  1920x1080 lm=0 -> $out ==="
  echo "$PW" | sudo -S timeout -s KILL 20 gst-launch-1.0 -q \
    v4l2src device="$d" num-buffers=10 en-awisp=1 en-largemode=0 \
    ! video/x-raw,format=NV12,width=1920,height=1080,framerate=15/1 \
    ! videoconvert ! jpegenc quality=80 ! filesink location="$out" \
    >/tmp/cam_gst.log 2>&1
  sz=$(stat -c%s "$out" 2>/dev/null || echo 0)
  echo "bytes=$sz"
  if [ "$sz" -gt 20000 ]; then
    echo "RESULT: FRAMES_OK  <-- use this node"
  else
    echo "RESULT: NO_FRAMES"
    grep -iE 'error|timeout|nil|buffer' /tmp/cam_gst.log 2>/dev/null | tail -3
  fi
  echo "$PW" | sudo -S pkill -9 -f gst-launch 2>/dev/null
  sleep 2
done

echo
echo "=== kernel vin/imx415 (last 20) ==="
echo "$PW" | sudo -S dmesg 2>/dev/null | grep -iE 'imx415|vin:|mipi|csi' | tail -20
