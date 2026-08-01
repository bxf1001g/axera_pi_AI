#!/usr/bin/env bash
# Phase 1 — extract Model Zoo and stage bird ONNX for YOLO26 NPU compile.
# Run in WSL2 after allwinner-model-zoo.tar.gz is downloaded.
set -euo pipefail

REPO="/mnt/d/Git/AI_bird_repellent"
TARBALL="${REPO}/training/radxa/downloads/allwinner-model-zoo.tar.gz"
WORK="${HOME}/axonyx-npu"
ONNX_SRC="${REPO}/training/radxa/bird_yolo26s_v7_640.onnx"
MODEL_NAME="bird_yolo26s_5"

echo "=== Phase 1 setup ==="
mkdir -p "$WORK"

if [[ ! -f "$TARBALL" ]]; then
  echo "Missing: $TARBALL"
  echo "Download: curl -L -o \"$TARBALL\" https://dl.radxa.com/cubie/allwinner-model-zoo.tar.gz"
  exit 1
fi

SIZE=$(stat -c%s "$TARBALL" 2>/dev/null || stat -f%z "$TARBALL")
if [[ "$SIZE" -lt 190000000 ]]; then
  echo "Tarball incomplete ($SIZE bytes). Resume download first."
  exit 1
fi

echo "Extracting Model Zoo..."
tar -xzf "$TARBALL" -C "$WORK"
ZOO=$(find "$WORK" -maxdepth 2 -type d -name 'awnpu_model_zoo*' | head -1)
if [[ -z "$ZOO" ]]; then
  echo "Could not find awnpu_model_zoo-* under $WORK"
  exit 1
fi
echo "Model Zoo: $ZOO"

YOLO26="${ZOO}/examples/yolo26"
if [[ ! -d "$YOLO26/convert_model" ]]; then
  echo "YOLO26 example not found at $YOLO26"
  exit 1
fi

BIRD="${WORK}/bird_yolo26s_5"
rm -rf "$BIRD"
cp -a "$YOLO26" "$BIRD"
mkdir -p "$BIRD/convert_model/python"
cp "$ONNX_SRC" "$BIRD/convert_model/python/bird_yolo26s_5.onnx"
cp "${REPO}/training/radxa/npu/onnx_extract_bird.py" "$BIRD/convert_model/python/"

# Pegasus import expects convert_model/<model>/<model>.onnx (6-head pruned)
SIXHEAD="${REPO}/training/radxa/npu/bird_yolo26s_5_6head.onnx"
MODEL_DIR="$BIRD/convert_model/${MODEL_NAME}"
mkdir -p "$MODEL_DIR"
cp "$SIXHEAD" "$MODEL_DIR/${MODEL_NAME}.onnx"

# Calibration list for pegasus quantize (dataset.txt lives in model subdir)
sed -i "s|DATASET = .*|DATASET = 'dataset.txt'|" "$BIRD/convert_model/config_yml.py"
rm -rf "$WORK/scripts_model_convert"
cp -a "$ZOO/scripts_model_convert" "$WORK/scripts_model_convert"
(cd "$BIRD/convert_model" && rm -f pegasus_*.sh && \
  ln -sf ../../scripts_model_convert/pegasus_import.sh . && \
  ln -sf ../../scripts_model_convert/pegasus_inference.sh . && \
  ln -sf ../../scripts_model_convert/pegasus_quantize.sh . && \
  ln -sf ../../scripts_model_convert/pegasus_export_ovx_nbg.sh .)

# 5-class bird model (not COCO 80)
cat > "$BIRD/convert_model/python/bird_yolo26s_5.txt" <<'EOF'
bird
flocks
unwanted_birds
crows
idle_bird
EOF

# Patch postprocess class count when we integrate demo
POST="${BIRD}/yolov26_6_post.cpp"
if [[ -f "$POST" ]]; then
  sed -i 's/num_classes = 80/num_classes = 5/g' "$POST" 2>/dev/null || \
    sed -i '' 's/num_classes = 80/num_classes = 5/g' "$POST" 2>/dev/null || true
fi

bash "${REPO}/radxa/scripts/npu/patch_bird_demo.sh" "$BIRD"

echo "Staged bird project: $BIRD"
echo "Next: load Docker ubuntu-npu:v2.0.10.2 and run phase1_compile_in_docker.sh"
