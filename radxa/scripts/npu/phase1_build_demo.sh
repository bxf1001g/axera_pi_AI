#!/usr/bin/env bash
# Phase 1b — cross-compile yolo26 VIPLite demo for A733 (Cubie A7S).
# Run in WSL2 after phase1_compile_in_docker.sh produced the .nb file.
set -euo pipefail

REPO="/mnt/d/Git/AI_bird_repellent"
WORK="${HOME}/axonyx-npu"
ZOO=$(find "$WORK" -maxdepth 1 -type d -name 'awnpu_model_zoo*' | head -1)
BIRD="${WORK}/bird_yolo26s_5"
TC="${ZOO}/0-toolchains"
GCC_DIR="gcc-arm-10.2-2020.11-x86_64-aarch64-none-linux-gnu"
GCC_TAR="${GCC_DIR}.tar.xz"
GCC_URL="https://developer.arm.com/-/media/Files/downloads/gnu-a/10.2-2020.11/binrel/${GCC_TAR}"

echo "=== Phase 1b — build yolo26_demo_a733 ==="

if ! command -v cmake >/dev/null; then
  echo "Installing cmake (IPv4 apt)..."
  echo "${SUDO_PASSWORD:-}" | sudo -S apt-get install -y -o Acquire::ForceIPv4=true cmake make unzip curl
fi

if [[ ! -d "${TC}/${GCC_DIR}" ]]; then
  echo "Downloading aarch64 toolchain..."
  (cd "$TC" && curl -4 -L --retry 3 -C - -o "$GCC_TAR" "$GCC_URL" && tar xf "$GCC_TAR")
fi

OPENCV_ZIP="${ZOO}/3rdparty/opencv/opencv-4.9.0-aarch64-linux-sunxi-glibc.zip"
if [[ ! -d "${ZOO}/3rdparty/opencv/opencv-4.9.0-aarch64-linux-sunxi-glibc" ]]; then
  echo "Extracting OpenCV aarch64..."
  (cd "${ZOO}/3rdparty/opencv" && unzip -q "$(basename "$OPENCV_ZIP")")
fi

ln -sfn "$BIRD" "${ZOO}/examples/bird_yolo26s_5"
rm -rf "${BIRD}/build_linux_aarch64"

bash "${REPO}/radxa/scripts/npu/patch_bird_demo.sh" "$BIRD" "$ZOO"
bash "${REPO}/radxa/scripts/npu/patch_bird_demo_server.sh" "$BIRD"

cd "${ZOO}/examples"
# Cubie A7S ships older glibc — use debian11 toolchain (gcc 10.2), not default 10.3
./build_linux.sh -t a733 -s debian11 -p bird_yolo26s_5

INSTALL="${BIRD}/install/yolo26_demo_linux_a733"
if [[ ! -x "${INSTALL}/yolo26_demo_a733" ]]; then
  echo "Build failed — missing ${INSTALL}/yolo26_demo_a733"
  exit 1
fi

echo "=== Build OK ==="
echo "Demo: ${INSTALL}"
echo
echo "Deploy to Cubie:"
echo "  scp -r ${INSTALL}/* radxa@192.168.137.64:~/npu_demo/"
echo "  scp ${REPO}/training/radxa/npu/bird_yolo26s_5_pcq_a733.nb radxa@192.168.137.64:~/models/"
