# Phase 0 — CPU baseline before NPU

Complete every item before downloading the Model Zoo or compiling `.nb` files.
NPU only makes inference faster; it does not fix a broken camera, API, or LoRa path.

## Quick run (on Cubie)

```bash
bash ~/radxa/scripts/phase0_baseline.sh
```

From Windows (diag tool host):

```powershell
ssh radxa@192.168.137.64 "bash ~/radxa/scripts/phase0_baseline.sh"
```

---

## Checklist

### 1. Cubie reachable

| Check | How | Pass |
|-------|-----|------|
| SSH | `ssh radxa@192.168.137.64` | Login OK |
| HTTP API | `curl -s http://192.168.137.64:8080/api/device` | JSON with `vision_id` |
| MJPEG stream | Diag tool live camera panel | Video updating |

### 2. Camera (CSI IMX415)

| Check | How | Pass |
|-------|-----|------|
| CSI nodes | `bash ~/radxa/scripts/imx415_probe.sh` | `/dev/video4` or `video5` shows **OK** at 1080p |
| Colors | Live stream in diag tool | No green/brown cast |
| HUD | Overlay shows `cap X.X infer X.X` | `camera_ok: true` in status |

**Diag tool:** Camera = **CSI IMX415**, Device = **auto** or `/dev/video4` → **Apply camera**

### 3. Detection (CPU ONNX)

| Check | How | Pass |
|-------|-----|------|
| Model on board | `ls -lh ~/models/bird_yolo26s_v7_640.onnx` | File exists (~36 MB) |
| Bird in frame | Play bird video on monitor / pond | Yellow `check` or green `BIRD` boxes |
| HUD infer FPS | Stream overlay | `infer` ≥ 1.5 (2+ typical at imgsz 640) |

Deploy ONNX from PC if missing:

```powershell
.\radxa\scripts\deploy_onnx.ps1
```

### 4. Motion + fire logic (bench)

| Check | How | Pass |
|-------|-----|------|
| Static wall | Point at blank wall | No green `BIRD`, no fire |
| Moving bird | Bird video / real bird | Green `BIRD` after ~3 moving frames |
| ARM + fire | Diag tool ARM on, confirmed bird | LoRa FIRE (or dry-run log) |

**Note:** Fast fly-through birds may miss on CPU (~2 FPS). That is expected — NPU fixes timing.

### 5. LoRa + gun

| Check | How | Pass |
|-------|-----|------|
| Gun paired | Diag tool Status tab | Gun in list |
| Test fire | **Test FIRE** button | Gun actuates |
| STOP | **STOP all** | Gun stops |

### 6. PC artifacts (for later NPU phases)

| Check | How | Pass |
|-------|-----|------|
| ONNX on PC | `training/radxa/bird_yolo26s_v7_640.onnx` | Exists |
| Weights | `D:\datasets\birds\runs\bird_yolo26s_v7\weights\best.pt` | Exists |
| WSL + Docker | `wsl docker --version` | Docker OK |

---

## Phase 0 complete when

- [ ] All sections 1–5 pass on the bench
- [ ] You can run the diag tool end-to-end without manual SSH restarts
- [ ] ONNX deployed to Cubie and detections appear on stream

Then proceed to **Model Zoo download** (see `docs/radxa/NPU_DEPLOY.md`).

---

## Model Zoo + ACUITY SDK (Phase 1 — not needed for Phase 0)

Use **A7S** docs (your board), not A5E (different SoC T527):

| What | A7S link |
|------|----------|
| ACUITY / NPU overview | https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/cubie-acuity-sdk |
| Docker setup (A733) | https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/cubie-acuity-env |
| Model Zoo download | https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/model-zoo-download |
| YOLO26 example | https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/yolo26 |

You need **two** downloads for NPU compile:

1. **Docker image** `ubuntu-npu:v2.0.10.1` — from Allwinner netdisk (see cubie-acuity-env)
2. **Model Zoo** tarball — examples + pegasus scripts

### Model Zoo download (if `dl.radxa.com` fails on PC)

**Do not use PowerShell `wget`** — it is an alias for `Invoke-WebRequest` and breaks on large binaries.

```powershell
# Windows — use curl.exe
curl.exe -L -o $env:USERPROFILE\Downloads\allwinner-model-zoo.tar.gz https://dl.radxa.com/cubie/allwinner-model-zoo.tar.gz
```

Or on **Cubie** (often works when PC network blocks Radxa CDN):

```bash
wget -O ~/allwinner-model-zoo.tar.gz https://dl.radxa.com/cubie/allwinner-model-zoo.tar.gz
```

Fallback: Allwinner customer portal → AI Development SDK → Model Zoo v0.9.0 (linked from model-zoo-download doc).

### Sync Phase 0 script to Cubie

```powershell
.\radxa\scripts\sync_to_cubie.ps1
ssh radxa@192.168.137.64 "bash ~/radxa/scripts/phase0_baseline.sh"
```

If you see `set: pipefail: invalid option name`, the script has Windows CRLF — run `sync_to_cubie.ps1` (it strips `\r`).
