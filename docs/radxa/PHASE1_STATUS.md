# Phase 1 — NPU deployment status

**Goal:** `bird_yolo26s_5_pcq_a733.nb` @ 640 + VIPLite demo on Cubie  
**Updated:** 2026-07-26

## Done

| Step | Status | Location |
|------|--------|----------|
| Model Zoo download | ✅ ~209 MB | `training/radxa/downloads/allwinner-model-zoo.tar.gz` |
| Model Zoo extracted | ✅ | WSL `~/axonyx-npu/awnpu_model_zoo-v0.9.0-20260116-83a67d4b` |
| ACUITY Docker `ubuntu-npu:v2.0.10.2` | ✅ loaded | WSL Docker |
| Bird ONNX @ 640 | ✅ `end2end=False` | `training/radxa/bird_yolo26s_v7_640.onnx` |
| 6-head ONNX prune | ✅ | `training/radxa/npu/bird_yolo26s_5_6head.onnx` |
| Calibration list (12 images) | ✅ | `training/radxa/npu/bird_calib_12.txt` |
| Pegasus import + PCQ quantize + export | ✅ **re-run 2026-07-26** | `training/radxa/npu/bird_yolo26s_5_pcq_a733.nb` (~9.2 MB, **80 cal images**) |
| Compile scripts (fixed) | ✅ | `radxa/scripts/npu/phase1_setup.sh`, `phase1_compile_in_docker.sh` |
| 5-class postprocess patch | ✅ | `num_classes = 5` in staged `yolov26_6_post.cpp` |

## Re-run compile (WSL)

```bash
bash /mnt/d/Git/AI_bird_repellent/radxa/scripts/npu/phase1_setup.sh
sed -i 's/\r$//' /mnt/d/Git/AI_bird_repellent/radxa/scripts/npu/phase1_compile_in_docker.sh
bash /mnt/d/Git/AI_bird_repellent/radxa/scripts/npu/phase1_compile_in_docker.sh
```

Docker image: **`ubuntu-npu:v2.0.10.2`** (from `ubuntu-npu_v2.0.10.2.tar` in `docker_images_v2.0.x.zip`).

Script notes (fixed during this session):
- Pegasus scripts copied into `~/axonyx-npu/scripts_model_convert` (symlinks break inside Docker mount)
- `ACUITY_PATH` + `VIV_SDK` exported in container
- ONNX + calib images staged under `convert_model/bird_yolo26s_5/`
- Export output dir: `convert_model/model/`

## Next — demo build + Cubie smoke test

### 1. Cross-compile toolchain (one-time)

Model Zoo `0-toolchains/` has placeholder `.txt` files only. Download and extract per [YOLO26 README](https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/yolo26):

```bash
cd ~/axonyx-npu/awnpu_model_zoo-*/0-toolchains/
# Download gcc-arm-10.3-2021.07-x86_64-aarch64-none-linux-gnu.tar.xz (see .txt pointer)
tar xf gcc-arm-10.3-2021.07-x86_64-aarch64-none-linux-gnu.tar.xz
```

Also unzip OpenCV aarch64 in `3rdparty/opencv/`.

### 2. Build demo

```bash
cd ~/axonyx-npu/bird_yolo26s_5
../awnpu_model_zoo-*/examples/build_linux.sh -t a733
```

### 3. Deploy to Cubie

```bash
scp training/radxa/npu/bird_yolo26s_5_pcq_a733.nb radxa@192.168.137.64:~/models/
scp -r install/yolo26_demo_linux_a733/* radxa@192.168.137.64:~/npu_demo/
ssh radxa@192.168.137.64
cd ~/npu_demo && ./yolo26_demo_a733 -nb ~/models/bird_yolo26s_5_pcq_a733.nb -i test.jpg
```

## Phase 2 (after .nb smoke test passes)

- Wire `--backend npu` in `thunder_server.py` / `radxa/inference/`
- Target: **imgsz 640**, infer every **1–2**, confirm hits **2–3**, CSI 1080p capture
