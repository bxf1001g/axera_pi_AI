#!/usr/bin/env bash
# Phase 1 — compile bird_yolo26s_5_pcq_a733.nb inside Radxa ACUITY Docker.
# Prerequisite: docker load -i ubuntu-npu_v2.0.10.2.tar  →  ubuntu-npu:v2.0.10.2
set -euo pipefail

WORK="${HOME}/axonyx-npu"
BIRD="${WORK}/bird_yolo26s_5"
IMAGE="${IMAGE:-ubuntu-npu:v2.0.10.2}"
MODEL="bird_yolo26s_5"
CALIB_LIST="${CALIB_LIST:-/mnt/d/Git/AI_bird_repellent/training/radxa/npu/bird_calib_80.txt}"
CALIB_ITERS="${CALIB_ITERS:-12}"   # pegasus_quantize 3rd arg = iterations (Radxa official)

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "Docker image $IMAGE not found."
  echo "Download from: https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/cubie-acuity-env"
  echo "  unzip docker_images_v2.0.x.zip"
  echo "  docker load -i ubuntu-npu_v2.0.10.2.tar"
  echo "  (or set IMAGE=ubuntu-npu:v2.0.10.1 if using older package)"
  exit 1
fi

if [[ ! -d "$BIRD/convert_model" ]]; then
  echo "Run phase1_setup.sh first"
  exit 1
fi

# Symlink pegasus scripts (idempotent — setup.sh already links; refresh if missing)
if [[ ! -x "$BIRD/convert_model/pegasus_import.sh" ]]; then
  ZOO=$(find "$WORK" -maxdepth 2 -type d -name 'awnpu_model_zoo*' | head -1)
  rm -rf "$WORK/scripts_model_convert"
  cp -a "$ZOO/scripts_model_convert" "$WORK/scripts_model_convert"
  (cd "$BIRD/convert_model" && rm -f pegasus_*.sh && \
    ln -sf ../../scripts_model_convert/pegasus_import.sh . && \
    ln -sf ../../scripts_model_convert/pegasus_inference.sh . && \
    ln -sf ../../scripts_model_convert/pegasus_quantize.sh . && \
    ln -sf ../../scripts_model_convert/pegasus_export_ovx_nbg.sh .)
fi

# Prune ONNX if needed (prefer pre-built artifact from repo; import uses model subdir)
SIXHEAD_REPO="/mnt/d/Git/AI_bird_repellent/training/radxa/npu/bird_yolo26s_5_6head.onnx"
MODEL_DIR="$BIRD/convert_model/${MODEL}"
mkdir -p "$MODEL_DIR"
if [[ -f "$SIXHEAD_REPO" ]]; then
  cp "$SIXHEAD_REPO" "$MODEL_DIR/${MODEL}.onnx"
elif [[ ! -f "$MODEL_DIR/${MODEL}.onnx" ]]; then
  docker run --rm -v "${WORK}:/workspace" "$IMAGE" bash -lc \
    "export ACUITY_PATH=/root/acuity-toolkit-whl-6.30.22/bin && cd /workspace/bird_yolo26s_5/convert_model/python && python3 onnx_extract_bird.py && cp ../bird_yolo26s_5_6head.onnx ../${MODEL}/${MODEL}.onnx"
fi

# Stage calibration images into model subdir (quantize cwd = convert_model/<model>/)
rm -f "$MODEL_DIR"/*.jpg "$MODEL_DIR/dataset.txt"
i=0
while IFS= read -r winpath || [[ -n "$winpath" ]]; do
  winpath="${winpath//$'\r'/}"
  [[ -z "$winpath" ]] && continue
  wslpath=$(echo "$winpath" | sed 's#\\#/#g' | sed 's#^[Dd]:#/mnt/d#')
  if [[ -f "$wslpath" ]]; then
    i=$((i+1))
    cp "$wslpath" "$MODEL_DIR/$(printf '%03d.jpg' "$i")"
  fi
done < "$CALIB_LIST"
echo "Staged $i calibration images from $CALIB_LIST"
{
  for f in "$MODEL_DIR"/*.jpg; do
    [[ -f "$f" ]] || continue
    echo "./$(basename "$f")"
  done
} > "$MODEL_DIR/dataset.txt"

if [[ ! -f "$BIRD/convert_model/${MODEL}/${MODEL}.onnx" ]]; then
  echo "Missing $BIRD/convert_model/${MODEL}/${MODEL}.onnx — run phase1_setup.sh"
  exit 1
fi

mkdir -p "$BIRD/convert_model/model"
docker rm -f axonyx-npu 2>/dev/null || true
docker run --ipc=host -d --name axonyx-npu \
  -v "${WORK}:/workspace" \
  "$IMAGE" tail -f /dev/null

docker exec axonyx-npu bash -lc "
  export ACUITY_PATH=/root/acuity-toolkit-whl-6.30.22/bin
  export VIV_SDK=/root/Vivante_IDE/VivanteIDE5.11.0/cmdtools
  set -e
  cd /workspace/bird_yolo26s_5/convert_model
  if [[ ! -f ${MODEL}/${MODEL}_pcq.quantize ]]; then
    rm -f ${MODEL}/${MODEL}.json ${MODEL}/${MODEL}.data
    ./pegasus_import.sh ${MODEL}
    # pegasus_import's modify_yml_file resolves config_yml.py relative to cwd
    # after pushd and fails silently — run it explicitly (sets scale=1/255,
    # preproc/postproc nodes; without it the .nb sees 0-255 input → garbage).
    (cd ${MODEL} && python3 ../config_yml.py ${MODEL})
    grep -q 'add_preproc_node: true' ${MODEL}/${MODEL}_inputmeta.yml
    grep -q '0.0039216' ${MODEL}/${MODEL}_inputmeta.yml
    ./pegasus_quantize.sh ${MODEL} pcq ${CALIB_ITERS}
    test -f ${MODEL}/${MODEL}_pcq.quantize
  fi
  ./pegasus_export_ovx_nbg.sh ${MODEL} pcq a733
  ls -lh model/*a733*.nb
"

NB=$(find "$BIRD/convert_model/model" -name '*a733*.nb' 2>/dev/null | head -1)
if [[ -z "$NB" ]]; then
  NB=$(find "$BIRD/model" -name '*a733*.nb' 2>/dev/null | head -1)
fi
if [[ -z "$NB" ]]; then
  echo "Compile failed — no .nb in $BIRD/model"
  exit 1
fi
cp "$NB" "/mnt/d/Git/AI_bird_repellent/training/radxa/npu/bird_yolo26s_5_pcq_a733.nb"
echo "=== Phase 1 compile OK ==="
echo "Output: training/radxa/npu/bird_yolo26s_5_pcq_a733.nb"
