#!/bin/bash
# Diagnose NPU false-positive disasters: compare raw demo vs ONNX on same frame.
set -u

FRAME="${1:-/tmp/stream_frame.jpg}"
NB="${HOME}/models/bird_yolo26s_5_pcq_a733.nb"
DEMO="${HOME}/npu_demo/yolo26_demo_a733"
ONNX="${HOME}/models/bird_yolo26s_v7_640.onnx"

if [[ ! -f "$FRAME" ]]; then
  echo "Missing frame: $FRAME"
  echo "Capture: python3 ~/radxa/scripts/capture_stream_frame.py -o $FRAME"
  exit 1
fi

echo "=== Frame: $FRAME ($(identify -format '%wx%h' "$FRAME" 2>/dev/null || file -b "$FRAME")) ==="

echo
echo "=== ONNX (Ultralytics, conf=0.35) ==="
PYTHONPATH="${HOME}/radxa" python3 - <<PY
import cv2
from ultralytics import YOLO
frame = "$FRAME"
m = YOLO("$ONNX")
r = m.predict(frame, conf=0.35, imgsz=640, verbose=False)[0]
boxes = r.boxes
print(f"count={0 if boxes is None else len(boxes)}")
if boxes is not None:
    for b in boxes[:12]:
        print(f"  cls={int(b.cls[0])} conf={float(b.conf[0]):.3f} box={[int(v) for v in b.xyxy[0].tolist()]}")
PY

echo
echo "=== NPU demo raw stderr (first 15 lines) ==="
export LD_LIBRARY_PATH="${HOME}/npu_demo/lib:${LD_LIBRARY_PATH:-}"
if [[ ! -x "$DEMO" ]]; then
  echo "Missing $DEMO"
  exit 1
fi
"$DEMO" -nb "$NB" -i "$FRAME" 2>&1 | grep -E '^[[:space:]]*[0-9]+:' | head -15

echo
echo "=== Interpretation ==="
echo "If ONNX count is low but NPU lines show many '100%' detections:"
echo "  1) Redeploy patched demo (USE_FP_NO_COPY=0, 5-class model_config.h)"
echo "  2) Re-quantize .nb with 50+ bird val images"
echo "Until fixed, use: --backend onnx"
