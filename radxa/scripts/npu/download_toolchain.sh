#!/usr/bin/env bash
# Download Radxa Allwinner Model Zoo (run in WSL2 Ubuntu x86_64).
# Docs: https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/model-zoo-download
set -euo pipefail

DEST="${AXONYX_NPU_DIR:-$HOME/axonyx-npu}"
URL="https://dl.radxa.com/cubie/allwinner-model-zoo.tar.gz"
TARBALL="$DEST/allwinner-model-zoo.tar.gz"

echo "=== Radxa Model Zoo download ==="
echo "Destination: $DEST"
mkdir -p "$DEST"

if [[ -f "$TARBALL" ]]; then
  echo "Tarball already exists: $TARBALL"
  echo "Delete it to re-download, or extract manually."
else
  echo "Downloading (may take several minutes)..."
  if command -v wget >/dev/null; then
    wget -O "$TARBALL" "$URL"
  elif command -v curl >/dev/null; then
    curl -L -o "$TARBALL" "$URL"
  else
    echo "Install wget or curl in WSL"
    exit 1
  fi
fi

echo
echo "Extracting..."
tar -xzf "$TARBALL" -C "$DEST"

echo
echo "=== Done ==="
ZOO=$(find "$DEST" -maxdepth 2 -type d -name 'awnpu_model_zoo*' 2>/dev/null | head -1)
if [[ -n "$ZOO" ]]; then
  echo "Model Zoo: $ZOO"
  echo "YOLO26 example: $ZOO/examples/yolo26"
else
  echo "Extracted under $DEST — locate awnpu_model_zoo-* manually"
fi
echo
echo "Next steps:"
echo "  1. Download Docker image ubuntu-npu:v2.0.10.1 (A733) from Radxa doc page"
echo "     https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/model-zoo-download"
echo "  2. docker load -i ubuntu-npu_v2.0.10.1.tar"
echo "  3. docker run --ipc=host -d -v \${ZOO}:/workspace --name model-zoo ubuntu-npu:v2.0.10.1 tail -f /dev/null"
echo "  4. Copy bird ONNX: cp /mnt/d/Git/AI_bird_repellent/training/radxa/bird_yolo26s_v7_640.onnx \$DEST/models/"
