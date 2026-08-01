#!/bin/bash
# One-time Cubie setup for Axonyx Thunder backend.
set -euo pipefail

echo "=== Axonyx Thunder Cubie backend setup ==="

sudo apt-get update
sudo apt-get install -y python3-pip python3-opencv gstreamer1.0-tools \
  gstreamer1.0-plugins-base gstreamer1.0-plugins-good v4l-utils \
  libgpiod2 python3-libgpiod 2>/dev/null || true

pip3 install --user -U ultralytics opencv-python-headless onnxruntime onnx spidev pycryptodome flask

mkdir -p ~/models ~/axonyx-data

if [[ ! -f ~/models/bird_yolo26s_v7_best.pt && ! -f ~/models/bird_yolo26s_v7_640.onnx ]]; then
  echo "WARN: No model in ~/models — run deploy_yolo26s.ps1 / deploy_onnx.ps1 from PC"
fi

echo ""
echo "OK. Test:"
echo "  cd ~/radxa && PYTHONPATH=\$HOME python3 thunder_server.py --backend onnx --source usb --usb-device auto"
