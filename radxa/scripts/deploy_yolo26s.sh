#!/bin/bash
# Deploy bird_yolo26s_v7 best.pt to Cubie ~/models/
set -euo pipefail

CUBIE_HOST="${CUBIE_HOST:-192.168.137.64}"
CUBIE_USER="${CUBIE_USER:-radxa}"
WEIGHTS="${1:-${HOME}/datasets/birds/runs/bird_yolo26s_v7/weights/best.pt}"

if [[ ! -f "$WEIGHTS" ]]; then
  ALT="${HOME}/datasets/birds/runs/bird_yolo26s/weights/best.pt"
  if [[ -f "$ALT" ]]; then
    WEIGHTS="$ALT"
  else
    echo "Weights not found: $WEIGHTS" >&2
    exit 1
  fi
fi

REMOTE="${CUBIE_USER}@${CUBIE_HOST}"
echo "Copying $WEIGHTS -> ${REMOTE}:~/models/bird_yolo26s_v7_best.pt"
ssh "$REMOTE" "mkdir -p ~/models"
scp "$WEIGHTS" "${REMOTE}:~/models/bird_yolo26s_v7_best.pt"
echo "Done. Restart thunder_server.py on the Cubie."
