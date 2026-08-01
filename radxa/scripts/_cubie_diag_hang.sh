#!/bin/bash
set -u
echo "========== TIME / UPTIME =========="
date
uptime
echo
echo "========== TEMPERATURE =========="
if [ -f ~/radxa/scripts/cubie_temp.sh ]; then
  bash ~/radxa/scripts/cubie_temp.sh
else
  for z in /sys/class/thermal/thermal_zone*/temp; do
    t=$(cat "$z" 2>/dev/null || echo 0)
    echo "$z: $(awk "BEGIN{printf \"%.1f\", $t/1000}") C"
  done
fi
echo
echo "========== MEMORY / DISK =========="
free -h
df -h / /dev/shm /tmp 2>/dev/null | head -10
echo
echo "========== THUNDER / NPU / GST PROCESSES =========="
ps aux | grep -E 'thunder_server|yolo26|gst-launch|python3' | grep -v grep || echo "(none)"
echo
echo "========== PROCESS TREE (thunder) =========="
TPID=$(pgrep -f 'python3.*thunder_server' | head -1)
echo "thunder_pid=${TPID:-none}"
if [ -n "${TPID:-}" ]; then
  pstree -p "$TPID" 2>/dev/null || ps -p "$TPID" -o pid,stat,etime,pcpu,pmem,cmd
fi
echo
echo "========== NPU WORKER STATE =========="
YPID=$(pgrep -f 'yolo26_demo_a733.*--server' | head -1)
echo "npu_server_pid=${YPID:-none}"
if [ -n "${YPID:-}" ]; then
  ps -p "$YPID" -o pid,stat,etime,pcpu,pmem,cmd
  echo "--- wchan ---"
  cat /proc/$YPID/wchan 2>/dev/null || true
fi
echo
echo "========== GST PIPELINE =========="
GPID=$(pgrep -f 'gst-launch.*video5' | head -1)
echo "gst_pid=${GPID:-none}"
if [ -n "${GPID:-}" ]; then
  ps -p "$GPID" -o pid,stat,etime,pcpu,pmem,cmd
  echo "--- wchan ---"
  cat /proc/$GPID/wchan 2>/dev/null || true
fi
echo
echo "========== VIDEO DEVICE =========="
ls -la /dev/video* 2>/dev/null | head -15
echo
echo "========== API / STREAM CHECK =========="
curl -s -m 3 http://127.0.0.1:8080/api/device 2>&1 || echo "api/device FAILED"
echo
timeout 8 curl -s -m 8 "http://127.0.0.1:8080/stream?cam=1" -o /tmp/stream_probe.bin 2>&1
SZ=$(stat -c%s /tmp/stream_probe.bin 2>/dev/null || echo 0)
echo "stream_bytes_in_8s=${SZ}"
if [ "$SZ" -gt 1000 ]; then echo "stream: OK (receiving data)"; else echo "stream: STALLED or EMPTY"; fi
echo
echo "========== DMESG (thermal/oom/video) =========="
dmesg -T 2>/dev/null | grep -iE 'thermal|thrott|oom|kill|vip|video|isp|sunxi|out of memory' | tail -25 || dmesg | tail -15
echo
echo "========== JOURNAL axonyx-thunder =========="
journalctl -u axonyx-thunder -n 25 --no-pager 2>&1 | tail -25
echo
echo "========== SHM =========="
ls -la /dev/shm/axonyx* 2>/dev/null || echo "no axonyx shm files"
