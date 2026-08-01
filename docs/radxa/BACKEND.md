# Axonyx Thunder — Cubie backend (vision + LoRa + gun store)

## Goal

```
Camera → YOLO detect → (armed) LoRa FIRE → Makerfabs gun
                ↑
         Gun params saved on Cubie + pushed via LoRa PARAM
```

Mobile app and Windows diag tool come **after** this loop is reliable in the field.

## Inference backends

| Backend | Artifact | Where it runs | Status |
|---------|----------|---------------|--------|
| `pt` | `bird_yolo26s_v7_best.pt` | Cubie CPU (Ultralytics) | **Working** |
| `onnx` | `bird_yolo26s_v7_640.onnx` | Cubie CPU (ONNX Runtime) | **Ready to test** |
| `npu` | `bird_yolo26s_pcq_a733.nb` | Cubie VIPLite NPU | **Toolchain docs** — integrate after ORT validated |

### ONNX accuracy

- **FP32 ONNX** ≈ same accuracy as `.pt` (negligible difference).
- **NPU INT8/PCQ** — small mAP drop possible; re-validate after quantize.

## One-time Cubie setup

```bash
bash ~/radxa/scripts/setup_cubie_backend.sh
```

Installs Python deps + creates `~/models/`, `~/axonyx-data/`.

## Deploy models from PC

```powershell
# PyTorch
.\radxa\scripts\deploy_yolo26s.ps1

# ONNX (after export on PC)
.\radxa\scripts\deploy_onnx.ps1
```

## Run backend (bench)

**IMX415 CSI:**
```bash
cd ~/radxa
PYTHONPATH=$HOME python3 thunder_server.py \
  --backend onnx \
  --source imx415 --capture-device /dev/video4 \
  --capture-width 1920 --capture-height 1080 --no-large-mode \
  --stream-width 1280 --stream-height 720 \
  --imgsz 640 --infer-every 2 --conf 0.25
```

**USB camera (your bench — usually video1):**
```bash
PYTHONPATH=$HOME python3 thunder_server.py \
  --backend onnx \
  --source usb --usb-device auto \
  --stream-width 640 --stream-height 480 \
  --imgsz 640 --infer-every 2 --conf 0.25
```

**Dry-run (no LoRa TX):**
```bash
PYTHONPATH=$HOME python3 bird_lora_test.py --dry-run --backend onnx \
  --source usb --usb-device auto --stream-port 8082
```

## Gun parameters

Stored in `~/axonyx-data/guns.json` (persists across reboot).

- API: `POST /api/guns/{id}/params` → saves + sends LoRa **PARAM**
- Test fire: `POST /api/guns/{id}/test-fire` → LoRa **FIRE**
- Arm auto-fire: `POST /api/arm` `{"v": true}`

Bench without mobile: use `curl` or wait for diag tool (later).

## NPU toolchain (PC — WSL2 Linux)

Radxa requires **Linux x86** + Docker `ubuntu-npu:v2.0.10.1`.

See: `radxa/scripts/npu/README.md`

Flow: `.pt` → ONNX (opset 16) → prune → Pegasus quantize → `.nb` → VIPLite on Cubie.

## Systemd (optional, field deploy)

```bash
sudo bash ~/radxa/scripts/install_thunder_service.sh
```

## Done checklist

- [ ] `setup_cubie_backend.sh` on Cubie
- [ ] Models deployed (`best.pt` and/or `.onnx`)
- [ ] `thunder_server.py --backend onnx` — stream + detections in HUD
- [ ] Bird in frame → detection count increases
- [ ] Gun paired in `guns.json`
- [ ] Params saved + LoRa PARAM received on gun
- [ ] Armed + bird → LoRa FIRE (12V on gun terminals)
- [ ] NPU `.nb` compiled (WSL Docker) — performance sprint
