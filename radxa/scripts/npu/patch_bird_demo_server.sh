#!/usr/bin/env bash
# Phase 2b-a — add --server mode to yolo26 demo (load .nb once).
set -euo pipefail

BIRD="${1:-${HOME}/axonyx-npu/bird_yolo26s_5}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

python3 "${SCRIPT_DIR}/patch_bird_demo_server.py" "${BIRD}"
