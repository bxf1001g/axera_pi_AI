#!/usr/bin/env bash
# Phase 0 baseline checks — run on Cubie before NPU work.
# Usage: bash ~/radxa/scripts/phase0_baseline.sh
set -euo pipefail

PASS=0
FAIL=0
WARN=0

ok()   { echo "  [PASS] $*"; PASS=$((PASS + 1)); }
bad()  { echo "  [FAIL] $*"; FAIL=$((FAIL + 1)); }
warn() { echo "  [WARN] $*"; WARN=$((WARN + 1)); }

echo "=== Axonyx Phase 0 baseline (Cubie) ==="
echo

# --- 1. thunder_server HTTP ---
echo "1. thunder_server API"
PAIR_CODE="${AXONYX_PAIRING_CODE:-TXE1-7K2M}"
if curl -sf --max-time 5 http://127.0.0.1:8080/api/device >/tmp/phase0_device.json 2>/dev/null; then
  vid=$(python3 -c "import json; print(json.load(open('/tmp/phase0_device.json')).get('vision_id','?'))" 2>/dev/null || echo "?")
  ok "GET /api/device — vision_id=$vid"
else
  bad "thunder_server not responding on :8080 — start via diag tool Connect or:"
  echo "       cd ~/radxa && PYTHONPATH=\$HOME python3 thunder_server.py --backend onnx ..."
  vid=""
fi

if [[ -n "$vid" ]]; then
  curl -sf --max-time 5 -X POST http://127.0.0.1:8080/api/pair/validate \
    -H "Content-Type: application/json" \
    -d "{\"pairing_code\":\"$PAIR_CODE\",\"vision_id\":\"$vid\"}" >/tmp/phase0_pair_val.json 2>/dev/null || true
  ticket=$(python3 -c "import json; print(json.load(open('/tmp/phase0_pair_val.json')).get('pair_ticket',''))" 2>/dev/null || true)
  curl -sf --max-time 5 -X POST http://127.0.0.1:8080/api/pair/complete \
    -H "Content-Type: application/json" \
    -d "{\"vision_id\":\"$vid\",\"operator_name\":\"phase0\",\"pair_ticket\":\"${ticket:-}\"}" >/tmp/phase0_pair.json 2>/dev/null || true
  TOKEN=$(python3 -c "import json; print(json.load(open('/tmp/phase0_pair.json')).get('session_token',''))" 2>/dev/null || true)
fi

if [[ -n "${TOKEN:-}" ]] && curl -sf --max-time 5 \
    -H "Authorization: Bearer $TOKEN" \
    http://127.0.0.1:8080/api/status >/tmp/phase0_status.json 2>/dev/null; then
  python3 - <<'PY'
import json
st = json.load(open("/tmp/phase0_status.json"))
cam = st.get("camera_ok")
fps = st.get("fps")
det = st.get("detections")
armed = st.get("armed")
print(f"       status: camera_ok={cam} fps={fps} detections={det} armed={armed}")
PY
  cam_ok=$(python3 -c "import json; print(json.load(open('/tmp/phase0_status.json')).get('camera_ok'))")
  if [[ "$cam_ok" == "True" ]]; then
    ok "camera_ok=true"
  else
    warn "camera_ok=false — check CSI/USB and Apply camera in diag tool"
  fi
else
  bad "GET /api/status failed (pairing code $PAIR_CODE?)"
fi

if curl -sf --max-time 3 -o /dev/null "http://127.0.0.1:8080/stream?cam=1" 2>/dev/null; then
  ok "GET /stream?cam=1 — MJPEG responding"
else
  warn "stream not responding — camera may still be warming up"
fi
echo

# --- 2. Models ---
echo "2. Model files"
for f in \
  "$HOME/models/bird_yolo26s_v7_best.pt" \
  "$HOME/models/bird_yolo26s_v7_640.onnx"; do
  if [[ -f "$f" ]]; then
    ok "$(basename "$f") ($(du -h "$f" | cut -f1))"
  else
    warn "missing $f — deploy from PC (deploy_yolo26s.ps1 / deploy_onnx.ps1)"
  fi
done
echo

# --- 3. CSI nodes ---
echo "3. CSI / V4L2"
if ls /dev/video4 /dev/video5 &>/dev/null; then
  ok "sunxi-vin nodes present (/dev/video4, /dev/video5)"
else
  warn "no /dev/video4 or /dev/video5 — USB-only or CSI not loaded"
fi
if pgrep -f gst-launch >/dev/null || pgrep -f thunder_server >/dev/null; then
  ok "vision process running ($(pgrep -af 'thunder_server|gst-launch' | head -1 | cut -c1-80))"
else
  warn "no thunder_server / gst-launch process"
fi
echo

# --- 4. LoRa / data ---
echo "4. Gun store + LoRa nonce"
GUNS_FILE=""
for candidate in "$HOME/.axonyx/guns.json" "$HOME/axonyx-data/guns.json"; do
  if [[ -f "$candidate" ]]; then
    GUNS_FILE="$candidate"
    break
  fi
done
if [[ -n "$GUNS_FILE" ]]; then
  n=$(python3 -c "import json; print(len(json.load(open('$GUNS_FILE')).get('guns',[])))" 2>/dev/null || echo 0)
  if [[ "$n" -gt 0 ]]; then
    ok "guns.json — $n gun(s) at $GUNS_FILE"
  else
    warn "guns.json exists but empty — pair in diag tool (Quick pair GN-00000001)"
  fi
else
  warn "no guns.json — pair gun in diag tool"
fi
if [[ -f "$HOME/.axonyx_lora_nonce.json" ]]; then
  ok "LoRa nonce file present"
else
  warn "no LoRa nonce yet — fires will start nonce at 0"
fi
echo

# --- 5. NPU readiness (informational) ---
echo "5. NPU hardware (Phase 1+)"
if [[ -e /dev/vipcore ]]; then
  ok "/dev/vipcore exists"
  ls -l /dev/vipcore 2>/dev/null | sed 's/^/       /'
else
  warn "/dev/vipcore missing — NPU driver may need Radxa image update"
fi
if [[ -d "$HOME/npu_demo" ]]; then
  ok "~/npu_demo present"
else
  warn "~/npu_demo not deployed yet (after Model Zoo compile)"
fi
echo

# --- 6. Recent log ---
echo "6. thunder_server log (last 5 lines)"
if [[ -f /tmp/thunder_server.log ]]; then
  tail -5 /tmp/thunder_server.log | sed 's/^/       /'
else
  warn "no /tmp/thunder_server.log"
fi
echo

echo "=== Summary: $PASS passed, $WARN warnings, $FAIL failed ==="
if [[ $FAIL -gt 0 ]]; then
  echo "Fix FAIL items before NPU. See docs/radxa/PHASE0_CHECKLIST.md"
  exit 1
fi
echo "Phase 0 automated checks PASSED."
if [[ $WARN -gt 0 ]]; then
  echo "Resolve warnings (pair gun, Model Zoo later) before field deploy."
fi
echo "Manual: bird boxes on stream + Test FIRE in diag tool."
