#!/usr/bin/env bash
# Patch Radxa YOLO26 demo for Axonyx 5-class bird .nb (INT8 PCQ).
# Run after copying examples/yolo26 → bird_yolo26s_5 (phase1_setup.sh).
set -euo pipefail

BIRD="${1:-${HOME}/axonyx-npu/bird_yolo26s_5}"
ZOO="${2:-$(find "${HOME}/axonyx-npu" -maxdepth 1 -type d -name 'awnpu_model_zoo*' | head -1)}"

if [[ ! -f "${BIRD}/main.cpp" ]]; then
  echo "Missing ${BIRD}/main.cpp — run phase1_setup.sh first"
  exit 1
fi
if [[ -z "$ZOO" || ! -d "$ZOO/3rdparty/opencv" ]]; then
  echo "Model Zoo not found under ~/axonyx-npu"
  exit 1
fi

echo "Patching bird demo in ${BIRD} (zoo=${ZOO}) …"

# INT8 .nb needs dequantized get_output(), not fp_nocopy raw pointers.
sed -i 's/#define USE_FP_NO_COPY      1/#define USE_FP_NO_COPY      0/' "${BIRD}/main.cpp" 2>/dev/null || \
  sed -i '' 's/#define USE_FP_NO_COPY      1/#define USE_FP_NO_COPY      0/' "${BIRD}/main.cpp" 2>/dev/null || true

# bird_yolo26s_5 lives outside examples/ — fix OpenCV/toolchain paths for cross-compile.
python3 - <<PY
from pathlib import Path
bird = Path("${BIRD}")
zoo = Path("${ZOO}")
text = (bird / "CMakeLists.txt").read_text()
needle = "set(MODEL_ZOO_HOME_DIR \${CMAKE_SOURCE_DIR}/../..)"
replacement = f'set(MODEL_ZOO_HOME_DIR "{zoo.as_posix()}")'
if needle in text:
    text = text.replace(needle, replacement)
else:
    import re
    text = re.sub(
        r'set\(MODEL_ZOO_HOME_DIR[^\n]+\)',
        replacement,
        text,
        count=1,
    )
(bird / "CMakeLists.txt").write_text(text)
print("CMakeLists MODEL_ZOO_HOME_DIR ->", zoo)
PY

cat > "${BIRD}/model_config.h" <<'EOF'
/****************************************************************************
*  model config header file — Axonyx bird YOLO26s (5 classes @ 640)
****************************************************************************/
#ifndef _MODEL_CONFIG_H_
#define _MODEL_CONFIG_H_

#include <iostream>
#include <vector>

#define COCO    0

#if COCO
#define CLASS_NUM           80
#define LETTERBOX_ROWS      640
#define LETTERBOX_COLS      640
#define SCORE_THRESHOLD     0.4f
#define NMS_THRESHOLD       0.45f
const std::vector<std::string> g_classes_name{ "person" };
#elif 1
// Axonyx bird model — INT8 PCQ needs higher demo threshold than FP32 ONNX.
#define CLASS_NUM           5
#define LETTERBOX_ROWS      640
#define LETTERBOX_COLS      640
#define SCORE_THRESHOLD     0.5f
#define NMS_THRESHOLD       0.45f
const std::vector<std::string> g_classes_name{
    "bird", "flocks", "unwanted_birds", "crows", "idle_bird"
};
#else
#define CLASS_NUM           1
#define LETTERBOX_ROWS      640
#define LETTERBOX_COLS      640
#define SCORE_THRESHOLD     0.4f
#define NMS_THRESHOLD       0.45f
const std::vector<std::string> g_classes_name{ "plant" };
#endif

#endif
EOF

echo "Patched USE_FP_NO_COPY=0, model_config.h (5 bird classes, SCORE_THRESHOLD=0.5)"
