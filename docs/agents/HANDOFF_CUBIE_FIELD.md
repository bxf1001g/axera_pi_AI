# Handoff — Radxa Cubie A7S field deployment (Jul 2026)

**Read this first.** Active code is **not** the whole repo — legacy paths are in `_archive/` (see `.cursorignore`).

**Pairing with this doc:** `docs/agents/OWNERSHIP.md`, `docs/agents/STATUS.md`, `docs/COMMERCIAL_ARCHITECTURE.md`

---

## 1. Product goal

Axonyx bird repellent: **Cubie vision node** detects birds (YOLO26s on NPU), confirms motion, sends **encrypted LoRa FIRE** to **Makerfabs V2 gun** (SX1276 @ 868 MHz). Operator uses **Windows diag tool** for bench setup; customer unit should **auto-start on power** after **Flash to Cubie**.

---

## 2. Active repo layout (agents edit only these)

| Path | Role |
|------|------|
| `radxa/` | Cubie: `thunder_server.py`, `bird_lora_test.py`, `bird_tracker.py`, `diag_tool/`, `lora/`, `inference/npu_detector.py`, scripts |
| `firmware/makerfabs_lora_gun/` | Gun Arduino firmware |
| `vision/` | REST API (`register_vision_api`) used by thunder_server |
| `lora_protocol.py` | Shared 48-byte AES LoRa wire format (Python; mirrored in firmware C) |
| `training/radxa/` | ONNX/NPU artifacts, calib lists, export script |
| `docs/` | Contracts: `VISION_API.md`, `LORA_PROTOCOL_V2.md`, `radxa/*` |

**Frozen in `_archive/`:** Luckfox, Flutter `app/thunder/`, old training, Axera/Pulsar2 blobs, AgroSense. Do not extend unless user asks.

---

## 3. Hardware bench

| Item | Detail |
|------|--------|
| **Cubie** | Radxa Cubie A7S, user `radxa` / pass `radxa` |
| **Vision ID** | Per device (CRC of `/etc/machine-id`, e.g. bench unit `VN-6B285A4B`) — confirm: `curl -s http://127.0.0.1:8080/api/device` |
| **Pairing code** | `TXE1-7K2M` |
| **Camera** | CSI IMX415 (`/dev/video5` auto), USB UVC optional |
| **LoRa** | Waveshare Core1262-868M on SPI1 → `sx1262_modem.py` |
| **Gun** | Makerfabs V2, default ID `GN-00000001`, slot 0, 868 MHz |
| **PC link** | USB Ethernet: PC `192.168.137.1`, Cubie **`eth0`** → `192.168.137.64` (not `end1`; never Quectel ECM `enx*`) |
| **mDNS** | `radxa-cubie-a7s.local` works intermittently on Windows — **prefer IP** (`192.168.137.64` or farm Wi-Fi IPv4) |
| **Factory baseline** | Non-gas-burst **1.2.16** (`radxa/releases/manifest.json`). Do not flash gas-burst / 1.2.17 FIRE compensation. |
| **4G ECM** | Quectel EG800AK-CN: `docs/radxa/CELLULAR_ECM.md`; recover with `recover_quectel_ecm.sh` / `axonyx_cellular.py` |

### Network fix (repeat after reboot if IP lost)

```bash
# On Cubie (SSH)
sudo ip addr add 192.168.137.64/24 dev eth0
sudo ip link set eth0 up
# Persistent: bash ~/radxa/scripts/setup_usb_ethernet_persistent.sh
```

---

## 4. What is DONE

### NPU pipeline (Phase 1) — verified working

- Model: `bird_yolo26s_5_pcq_a733.nb` (~9.3 MB), 5 bird classes, imgsz 640
- **Critical:** `config_yml.py` must run after import (`scale=1/255`, `add_preproc_node=true`) or `.nb` has scale=1.0 → 100% false birds
- Demo: `~/npu_demo/yolo26_demo_a733` with patches (`USE_FP_NO_COPY=0`, 5 classes, `SCORE_THRESHOLD=0.5`)
- Docs: `docs/radxa/NPU_DEPLOY.md`, `docs/radxa/PHASE1_STATUS.md`
- WSL requantize: `radxa/scripts/npu/phase1_requantize.sh`

### thunder_server (Phase 2a)

- `--backend npu|onnx|pt` integrated via `radxa/inference/npu_detector.py` (subprocess bridge to demo)
- CSI capture: GStreamer `jpegenc` path (raw BGR fdsink fails on A7S)
- Motion + track: `radxa/bird_tracker.py` (confirm moving birds before FIRE)
- REST + MJPEG on port **8080**, LoRa TX via SX1262
- Guns persisted: `~/.axonyx/guns.json`
- **armed_on_boot** reads `~/.axonyx/field_config.json` after flash

### Windows diag tool (`radxa/diag_tool/`)

- PyQt6 field bench: Connect, live MJPEG, Vision settings, gun params, ARM, test FIRE
- **Backend** selector (default NPU), CSI vs USB device lists (CSI = video1/4/5, USB = video0/1)
- **Flash to Cubie** — writes `field_config.json` + systemd `axonyx-thunder.service` for boot auto-start
- Flash uploads a **minimal bundle only** (5 files via SFTP): `field_config.py`, `thunder_server.py`, `install_thunder_from_config.py`, `flash_field_config.sh`, `fix_usb_ethernet_ip.sh`
- Flash does **not** deploy `vision/`, `lora/`, `lora_protocol.py`, `bird_tracker.py`, `inference/`, or NPU artifacts — see **First-time Cubie setup** below
- Connect fixes: skip restart if HTTP up, IPv6/fe80 URL bug fixed, SSH timeout, `eth0` USB IP inline fix
- User prefs: `%USERPROFILE%\.axonyx_thunder_diag.json`

### LoRa bench

- Cubie TX → gun RX verified with `radxa/lora/lora_fire_test.py --stop` / `--fire`
- Procedure: `radxa/lora/LORA_BENCH_TEST.md`

### Tracker / vision tuning (latest)

- NPU conf no longer forced to 0.50 in Vision dialog (user can set 0.25+)
- Faster crossers: `track_max_distance` 70px, `confirm_hits` default 2
- Customer bench settings (example): conf **0.25**, confirm **2**, fire after **2**, NPU, CSI auto, ARMED on flash

### Workspace cleanup (2026-07-30)

- Legacy moved to `_archive/`, `.cursorignore` added, agent rules updated

---

## 5. What is NOT done / remaining balance

### P0 — Customer field unit (tomorrow / handoff)

| Task | Notes |
|------|--------|
| **Power-cycle validation** | After Flash: unplug power → boot → wait ~2 min NPU warmup → birds fire when ARMED |
| **Confirm flash succeeded** | `systemctl status axonyx-thunder` on Cubie; `journalctl -u axonyx-thunder -f` |
| **Real birds field test** | Not screen/ceiling — tune conf if false fires |
| **USB Ethernet persistent** | Run `setup_usb_ethernet_persistent.sh` on `eth0` so IP survives reboot |
| **Gun params saved** | Diag → Gun/Fire → Save to Cubie before Flash (stored in `guns.json`) |

### P1 — Vision / product

| Task | Notes |
|------|--------|
| **Phase 2b NPU** | Persistent VIPLite session (no per-frame demo spawn); native postprocess — see `docs/radxa/PHASE2_STATUS.md` |
| **LoRa RX / HELLO** | Gun discover over air not implemented; diag uses Pair by ID |
| **Fast crossing birds** | May need confirm_hits=1, frames=1; trade-off vs false fires |
| **Discover guns API** | `GET /api/guns/discovered` — simulate only, no hardware RX loop |
| **Farm WiFi** | Optional; not started on Cubie |
| **systemd checklist item** | Mark done in STATUS.md after customer flash verified |

### P2 — Mobile / admin (frozen in `_archive/app/thunder/`)

| Task | Notes |
|------|--------|
| Flutter app on real Cubie | HttpThunderApi exists in archive; needs reactivation if product returns to phone UI |
| Admin QR / registry | Not started |

### P3 — Firmware

| Task | Notes |
|------|--------|
| HELLO beacon from gun | Not implemented |
| Dynamic BIND provisioning | Not implemented |
| HMMD safety | `SAFETY_ENABLE` default 0 until wired — see `docs/ACTUATOR_SAFETY.md` |

### Known issues

| Issue | Workaround |
|-------|------------|
| Cubie loses IPv4 on `eth0` after reboot | `fix_usb_ethernet_ip.sh` or persistent network unit |
| Windows `.local` unreliable | Use `192.168.137.64` in diag Host |
| NPU warmup ~2–3 min on CSI | Normal; don't click Connect repeatedly |
| Diag infer ~5 FPS | NPU demo subprocess overhead (Phase 2b) |
| Low conf (0.25) on NPU | More false positives; 0.40–0.50 recommended for production |

---

## 6. Key commands

### First-time Cubie setup (before Flash works end-to-end)

Flash assumes the board already has a full deploy. On a **fresh** Cubie, run from PC:

```powershell
cd D:\Git\AI_bird_repellent
.\radxa\scripts\sync_to_cubie.ps1 -CubieHost 192.168.137.64
.\radxa\scripts\deploy_npu.ps1 -CubieHost 192.168.137.64   # if using NPU backend
```

`sync_to_cubie.ps1` copies `radxa/`, `vision/`, `lora_protocol.py`, and `lora/`.  
NPU still needs `~/models/bird_yolo26s_5_pcq_a733.nb` and `~/npu_demo/` on device — see `docs/radxa/NPU_DEPLOY.md`.

Then use diag tool: pair gun → Save to Cubie → Flash.

### PC — diag tool

```bat
radxa\diag_tool\run_diag_tool.bat
```

### PC — sync code to Cubie

```powershell
cd D:\Git\AI_bird_repellent
.\radxa\scripts\sync_to_cubie.ps1 -CubieHost 192.168.137.64
```

Copies `radxa/`, `vision/`, `lora_protocol.py`, `lora/`, inference module, and flash scripts. **Not** a substitute for NPU model/demo deploy.

### Cubie — manual NPU run (debug only; prefer systemd after Flash)

Same env vars as `axonyx-thunder.service`:

```bash
cd ~/radxa
export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH
export PYTHONPATH=$HOME/radxa:$HOME
export AXONYX_SUDO_PW=radxa
python3 thunder_server.py \
  --backend npu --source imx415 --capture-device auto \
  --capture-width 1920 --capture-height 1080 --no-large-mode \
  --capture-fps 15 --warmup-frames 10 \
  --stream-width 960 --stream-height 540 \
  --imgsz 640 --infer-every 1 --conf 0.25 \
  --confirm-hits 2 --frames 2
```

### Cubie — LoRa manual test

```bash
sudo python3 ~/radxa/lora/lora_fire_test.py --probe
sudo python3 ~/radxa/lora/lora_fire_test.py --stop
sudo python3 ~/radxa/lora/lora_fire_test.py --fire --slot 0
```

### Cubie — after Flash

```bash
sudo systemctl status axonyx-thunder
journalctl -u axonyx-thunder -f
curl -s http://127.0.0.1:8080/api/device
```

---

## 7. Customer handoff workflow (operator)

1. Connect diag tool → pair gun → **Save to Cubie** (gun params)
2. Tune **Vision…** (conf, confirm hits, stream)
3. Set **ARMED** if auto-fire desired
4. Click **Flash to Cubie** (boot config + 5 core scripts; full stack must already be on Cubie)
5. Power-cycle test without PC
6. Document site-specific Host IP if not using USB tether

**Flash stores:** `~/.axonyx/field_config.json` (vision, camera, armed_on_boot)  
**Guns already on Cubie:** `~/.axonyx/guns.json` (from Save to Cubie)

---

## 8. Cubie file map (on device)

| Path | Purpose |
|------|---------|
| `~/radxa/thunder_server.py` | Main server |
| `~/radxa/field_config.py` | Boot config builder |
| `~/radxa/scripts/flash_field_config.sh` | Flash installer |
| `~/models/bird_yolo26s_5_pcq_a733.nb` | NPU weights |
| `~/npu_demo/yolo26_demo_a733` | NPU demo binary |
| `~/.axonyx/guns.json` | Paired guns + params |
| `~/.axonyx/field_config.json` | Flashed vision/camera/armed |
| `/tmp/thunder_server.log` | Runtime log |
| `/etc/systemd/system/axonyx-thunder.service` | Boot service |

---

## 9. Git / commit state

Large swath of work is **uncommitted** (diag tool, NPU, flash, archive move). User has not requested commit yet. Before PR: review `_archive/` size (includes ~950 MB `ax_pulsar2*.tar.gz` in `root_artifacts`).

---

## 10. Suggested next agent actions

1. Verify customer unit: Flash → power-cycle → field test with real birds
2. Fix `eth0` persistent IP on shipped Cubies
3. Update `docs/agents/STATUS.md` checklist (systemd deploy, field test result)
4. If false fires: raise conf to 0.40–0.50, confirm_hits=2
5. Phase 2b NPU only if infer FPS insufficient for production
6. Do **not** expand `_archive/` paths unless user asks

---

*Handoff written: 2026-07-30. Prior Luna/Luckfox context: `_archive/docs_legacy/HANDOFF_LUNA_SL1680.md`*
