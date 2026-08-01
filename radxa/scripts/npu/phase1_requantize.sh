#!/usr/bin/env bash
# Force fresh PCQ quantize + .nb export (80 bird val images).
# Run in WSL2 after phase1_setup.sh.
set -euo pipefail

REPO="/mnt/d/Git/AI_bird_repellent"
WORK="${HOME}/axonyx-npu"
BIRD="${WORK}/bird_yolo26s_5"
MODEL="bird_yolo26s_5"
CALIB_LIST="${REPO}/training/radxa/npu/bird_calib_80.txt"
CALIB_ITERS=12   # pegasus_quantize 3rd arg = iterations (Radxa official), NOT image count

echo "=== Phase 1 requantize (clean PCQ, 80 cal images) ==="

if [[ ! -f "$CALIB_LIST" ]]; then
  echo "Missing $CALIB_LIST — run on PC:"
  echo "  py -3 training/radxa/npu/prepare_calibration_list.py --count 80"
  exit 1
fi

# Refresh bird project + demo patches
bash "${REPO}/radxa/scripts/npu/phase1_setup.sh"
ZOO=$(find "$WORK" -maxdepth 2 -type d -name 'awnpu_model_zoo*' | head -1)
bash "${REPO}/radxa/scripts/npu/patch_bird_demo.sh" "$BIRD" "$ZOO"

MODEL_DIR="$BIRD/convert_model/${MODEL}"
SIXHEAD="${REPO}/training/radxa/npu/bird_yolo26s_5_6head.onnx"
mkdir -p "$MODEL_DIR"
cp "$SIXHEAD" "$MODEL_DIR/${MODEL}.onnx"

# Stage calibration images
rm -f "$MODEL_DIR"/*.jpg "$MODEL_DIR/dataset.txt"
i=0
while IFS= read -r winpath || [[ -n "$winpath" ]]; do
  winpath="${winpath//$'\r'/}"
  [[ -z "$winpath" ]] && continue
  wslpath=$(echo "$winpath" | sed 's#\\#/#g' | sed 's#^[Dd]:#/mnt/d#')
  if [[ -f "$wslpath" ]]; then
    i=$((i+1))
    cp "$wslpath" "$MODEL_DIR/$(printf '%03d.jpg' "$i")"
  else
    echo "WARN: missing calib image: $wslpath"
  fi
done < "$CALIB_LIST"
if [[ "$i" -lt 20 ]]; then
  echo "Too few calibration images staged ($i) — need at least 20"
  exit 1
fi
{
  for f in "$MODEL_DIR"/*.jpg; do
    [[ -f "$f" ]] || continue
    echo "./$(basename "$f")"
  done
} > "$MODEL_DIR/dataset.txt"
echo "Staged $i calibration images"

# Wipe prior import/quantize so pegasus rebuilds from scratch
rm -f "$MODEL_DIR/${MODEL}.json" "$MODEL_DIR/${MODEL}.data" \
  "$MODEL_DIR/${MODEL}_inputmeta.yml" "$MODEL_DIR/${MODEL}_postprocess_file.yml" \
  "$MODEL_DIR/${MODEL}_pcq.quantize" "$BIRD/convert_model/model/"*a733*.nb

CALIB_LIST="$CALIB_LIST" CALIB_ITERS="$CALIB_ITERS" bash "${REPO}/radxa/scripts/npu/phase1_compile_in_docker.sh"

echo
echo "=== Rebuild demo (debian11 / patched postprocess) ==="
bash "${REPO}/radxa/scripts/npu/phase1_build_demo.sh"

echo
echo "=== Deploy to Cubie ==="
echo "  scp ${REPO}/training/radxa/npu/bird_yolo26s_5_pcq_a733.nb radxa@192.168.137.64:~/models/"
echo "  scp ${BIRD}/install/yolo26_demo_linux_a733/yolo26_demo_a733 radxa@192.168.137.64:~/npu_demo/"
echo "  ssh radxa@192.168.137.64 'bash ~/radxa/scripts/npu_sanity_check.sh /tmp/stream_frame.jpg'"
