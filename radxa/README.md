# Radxa Cubie A7S — vision node bring-up

Hardware target for Axonyx Thunder vision (replacing frozen Luckfox path).

| Part | Model |
|------|-------|
| Board | Radxa Cubie A7S (A733, 6 GB RAM, ~3 TOPS NPU) |
| Camera | Radxa Camera 4K — Sony IMX415 (MIPI CSI) |
| LoRa (phase 2) | Waveshare Core1262-868M / SX1262HF 850–930 MHz |
| OS | `radxa-a733_bullseye_cli` on SD card |

---

## Phase 1 — Camera (now)

Official doc: [Radxa Camera 4K on Cubie A7S](https://docs.radxa.com/en/cubie/a7s/accessories-use/camera-4k)

### 1. Physical connection

1. Power off the Cubie.
2. Use the **31-pin opposite-side FPC cable** (contacts face the PCB on both ends — flip type).
3. Insert into **camera module** first, then **CAM1** on the Cubie.
4. Lock both FPC latches.

### 2. Install GStreamer (CLI image — not preinstalled)

```bash
sudo apt update
sudo apt install -y gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good v4l-utils
```

Optional hardware video encode (OMX):

```bash
sudo apt install -y task-a733-vpu
```

### Fix green/red color rings (IMX415 on A733)

Known issue on early ISP stack. Same fix as [this Radxa video](https://youtube.com/shorts/yKWK1oklRYw):

```bash
sed -i 's/\r$//' ~/radxa/scripts/fix_camera_color.sh
bash ~/radxa/scripts/fix_camera_color.sh
sudo reboot
```

This updates `libcedarc` and creates writable `/mnt` for ISP calibration.


Verify:

```bash
gst-launch-1.0 --version
gst-inspect-1.0 jpegenc
```

### 3. Enable camera overlay (one-time)

SSH into the board:

```bash
ssh radxa@radxa-cubie-a7s.local
```

Run Radxa setup:

```bash
sudo rsetup
```

Navigate:

```
Overlays → Manage overlays → [*] Enable Radxa Camera 4K on CAM1
```

Press **Enter** to save, exit `rsetup`, then reboot:

```bash
sudo reboot
```

### 4. Verify device nodes

After reboot:

```bash
ls -l /dev/video*
v4l2-ctl --list-devices
```

You should see V4L2 nodes (often `/dev/video0` for 1080p path, `/dev/video1` for 4K).

Quick still capture (1080p):

```bash
bash ~/AI_bird_repellent/radxa/scripts/camera_snap.sh
```

### 5. Live MJPEG on your laptop (CLI image — no monitor)

On the **Cubie**:

```bash
cd ~/AI_bird_repellent/radxa
python3 scripts/mjpeg_server.py --device /dev/video0 --width 1920 --height 1080 --fps 15 --port 8080
```

On your **Windows PC** (same Ethernet link):

```
http://radxa-cubie-a7s.local:8080/
```

Or open `http://<cubie-ipv4>:8080/` if mDNS is slow.

Start at **1080p** to confirm the pipeline. Then try 4K:

```bash
python3 scripts/mjpeg_server.py --device /dev/video1 --width 3840 --height 2160 --large-mode --fps 10 --port 8080
```

> 4K MJPEG over Ethernet is heavy. For bird detection we will likely run inference at 640–1280 and keep 4K capture for zoom/crop later.

---

## Phase 2 — LoRa SX1262 (after camera works)

| Doc / script | Purpose |
|--------------|---------|
| `radxa/lora/WIRING.md` | Core1262 ↔ Cubie pinout |
| `radxa/lora/CURRENT_BLOCKER.md` | **Active issue** — SX1262 probe fail on Cubie |
| `radxa/lora/LORA_BENCH_TEST.md` | Full bench procedure (when probe passes) |
| `radxa/lora/spi_sx1262_probe.py` | SPI + chip probe |
| `radxa/lora/lora_fire_test.py` | Send STOP / FIRE (48-byte AES) |


---

## Phase 3 — YOLO26s on Cubie

Training: `bird_yolo26s_v7` on PC (`training/train_bird_yolo26n.py --base yolo26s.pt --name bird_yolo26s_v7`).

**Deploy weights to Cubie:**

```powershell
# From repo root on PC (Cubie on 192.168.137.64)
.\radxa\scripts\deploy_yolo26s.ps1
```

Cubie loads `~/models/bird_yolo26s_v7_best.pt` automatically (`bird_lora_test.py` / `thunder_server.py`).

Later: export ONNX → Radxa A733 NPU runtime (evaluate vs CPU Ultralytics).

---

## Copy scripts to the board

From your PC (repo root):

```powershell
scp -r radxa radxa@radxa-cubie-a7s.local:~/
```

Or clone the full repo on the Cubie if git is available.
