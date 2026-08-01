# Radxa A733 NPU deploy path

**Verified against:** [Radxa YOLO26 NPU doc](https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/yolo26)

## Pipeline (correct order)

```
bird_yolo26s_v7 best.pt
  → export ONNX (opset 16, simplify, dynamic=False, end2end=False)
  → prune to 6-head ONNX (onnx_extract_bird.py)
  → pegasus_import.sh
  → pegasus_quantize.sh pcq 12   ← 12 = iterations, NOT image count
  → pegasus_export_ovx_nbg.sh a733
  → bird_yolo26s_5_pcq_a733.nb
  → yolo26_demo_a733 (patched: USE_FP_NO_COPY=0, 5 classes)
  → thunder_server.py --backend npu
```

### Critical patches (not in stock Radxa YOLO26)

| Patch | Why |
|-------|-----|
| **`config_yml.py` after import** | Must set `scale=1/255`, `add_preproc_node=true`. Without this the `.nb` sees 0–255 input → 100% false birds. (`pegasus_import` resolves `config_yml.py` wrong after `pushd` and fails silently.) |
| `USE_FP_NO_COPY=0` in `main.cpp` | INT8 `.nb` must use `get_output()` dequant — fp_nocopy → garbage scores |
| `model_config.h` → 5 bird classes | Stock demo is COCO 80 |
| `SCORE_THRESHOLD=0.5` | Reduces low-confidence INT8 spam |
| `CMakeLists.txt` MODEL_ZOO_HOME_DIR | Bird project lives outside `examples/` — fix OpenCV path |

Scripts: `radxa/scripts/npu/patch_bird_demo.sh`

### Calibration

- **Images:** 50–100 from bird val set (`prepare_calibration_list.py --count 80`)
- **List file:** `training/radxa/npu/bird_calib_80.txt`
- **Pegasus 3rd arg:** `12` = quantize **iterations** (Radxa default), not image count

## One-command requantize (WSL2 Torizon)

```bash
# PC: generate 80-image calib list + refresh ONNX
py -3 training/radxa/npu/prepare_calibration_list.py --count 80
py -3 training/export_bird_yolo26s_radxa.py

# WSL: full clean requantize + demo rebuild
bash /mnt/d/Git/AI_bird_repellent/radxa/scripts/npu/phase1_requantize.sh
```

Output: `training/radxa/npu/bird_yolo26s_5_pcq_a733.nb`

## Deploy to Cubie

```powershell
scp D:\Git\AI_bird_repellent\training\radxa\npu\bird_yolo26s_5_pcq_a733.nb radxa@192.168.137.64:~/models/
scp \\wsl$\Torizon\home\bxf1001\axonyx-npu\bird_yolo26s_5\install\yolo26_demo_linux_a733\yolo26_demo_a733 radxa@192.168.137.64:~/npu_demo/
.\radxa\scripts\sync_to_cubie.ps1
```

## Validate before field use

```bash
# On Cubie — test demo on a bird val image (copy one via scp first)
export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH
./npu_demo/yolo26_demo_a733 -nb ~/models/bird_yolo26s_5_pcq_a733.nb -i /tmp/bird_test.jpg 2>&1 | head -20

# Compare ONNX vs NPU on same frame
python3 ~/radxa/scripts/capture_stream_frame.py -o /tmp/stream_frame.jpg
bash ~/radxa/scripts/npu_sanity_check.sh /tmp/stream_frame.jpg
```

**Pass:** ONNX and NPU similar detection counts; NPU confidences vary (not all `100%`).  
**Fail:** NPU spam with `100%` → redeploy patched demo binary (see table above).

## Run thunder_server NPU

```bash
export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH
cd ~/radxa
PYTHONPATH=$HOME/radxa python3 thunder_server.py \
  --backend npu \
  --source imx415 --capture-device /dev/video5 \
  --capture-width 1920 --capture-height 1080 --no-large-mode \
  --capture-fps 15 --warmup-frames 10 \
  --stream-width 1280 --stream-height 720 \
  --imgsz 640 --infer-every 1 --conf 0.50 \
  --confirm-hits 2 --frames 2
```

Use `--conf 0.50–0.60` for NPU (higher than ONNX `--conf 0.35`).

## Accuracy expectations

| Stage | Expected |
|-------|----------|
| FP32 ONNX CPU | ~same as `.pt` |
| INT8 PCQ `.nb` | Small mAP drop if calib is good; garbage if demo unpatched or calib too small |
| Phase 2a subprocess | NPU core ~31 ms; per-frame demo spawn adds overhead |

## References

- [Model Zoo download](https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/model-zoo-download)
- [ACUITY Docker](https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/cubie-acuity-env) — `ubuntu-npu:v2.0.10.2`
- `docs/radxa/PHASE1_STATUS.md`, `docs/radxa/PHASE2_STATUS.md`
