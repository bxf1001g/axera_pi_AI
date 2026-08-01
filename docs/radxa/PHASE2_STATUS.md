# Phase 2 — NPU in thunder_server

**Goal:** Run `bird_yolo26s_5_pcq_a733.nb` through the same Thunder pipeline as `.pt` / ONNX (stream, HUD, motion confirm).

## Architecture (Phase 2a)

```
Camera → thunder_server → inference.load_detector("npu")
                              → subprocess yolo26_demo_a733 (per frame)
                              → parse boxes → bird_tracker → LoRa
```

NPU core infer ~**31 ms**; demo reload + JPEG adds overhead (~100–200 ms/frame) until we add a persistent VIPLite binding (Phase 2b).

## Deploy

```powershell
# Code + inference module
.\radxa\scripts\sync_to_cubie.ps1

# .nb (if not already on Cubie)
.\radxa\scripts\deploy_npu.ps1
```

Cubie must have:
- `~/models/bird_yolo26s_5_pcq_a733.nb`
- `~/npu_demo/yolo26_demo_a733` (debian11 build)
- `~/npu_demo/lib/libNBGlinker.so`, `libVIPhal.so`
- `sudo chmod 666 /dev/vipcore`

## Run NPU backend

**USB bench:**
```bash
cd ~/radxa
export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH
PYTHONPATH=$HOME/radxa python3 thunder_server.py \
  --backend npu \
  --source usb --usb-device auto \
  --stream-width 640 --stream-height 480 \
  --imgsz 640 --infer-every 1 --conf 0.35 \
  --confirm-hits 2 --frames 2
```

**CSI:**
```bash
PYTHONPATH=$HOME/radxa python3 thunder_server.py \
  --backend npu \
  --source imx415 --capture-device /dev/video4 \
  --capture-width 1920 --capture-height 1080 --no-large-mode \
  --stream-width 1280 --stream-height 720 \
  --imgsz 640 --infer-every 1 --conf 0.35
```

Watch HUD: `cap X infer Y` — compare **infer** to ONNX (`--backend onnx` same imgsz).

## Side-by-side benchmark (one image)

```bash
cd ~/radxa
PYTHONPATH=$HOME/radxa python3 scripts/compare_backends.py \
  --image ~/npu_demo/model/dog.jpg \
  --backends onnx,npu --imgsz 640 --runs 5
```

Use a **bird** val image for meaningful detection counts.

## vs yolo26s.pt / ONNX

| | `.pt` / ONNX CPU | NPU `.nb` (Phase 2a) |
|--|------------------|----------------------|
| Weights | Same training run | Same (quantized INT8) |
| imgsz | 320–640 configurable | **640 fixed** |
| Classes | 5 bird | 5 bird |
| Accuracy | Baseline | Small INT8 drop possible — **use `--conf 0.55+` on NPU** (0.35 is too low) |
| Speed @ 640 | ~0.5–2 FPS CPU | ~31 ms NPU core; demo wrapper slower |

## Phase 2b (later)

- Persistent VIPLite session in C++/ctypes (no per-frame demo spawn)
- Native postprocess in Python (no stderr parse)
- `--backend npu` in diag tool UI toggle
