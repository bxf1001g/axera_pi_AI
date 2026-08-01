# Agent status board

Update this file at the **start** and **end** of each agent session.  
Format: `YYYY-MM-DD · [Agent] · message`

---

## Current phase

**Hardware pivot:** Luckfox Pico Pro Max path **frozen**. Luna SL 1680 deemed too costly.  
**Active vision platform:** **Radxa Cubie A7S** + IMX415 4K camera + SX1262 LoRa (868 MHz).  
**Handoff doc:** `docs/agents/HANDOFF_CUBIE_FIELD.md` ← start here  
**Phase:** NPU deployed; field flash + customer power-on test pending

---

## Blockers

| Track | Blocked by | Notes |
|-------|------------|-------|
| Vision (Cubie) | None (bench) | LoRa + gun FIRE verified; YOLOv8s detect→FIRE via `radxa/bird_lora_test.py` |
| Mobile | Vision API on Cubie | HttpThunderApi ready; need `radxa/thunder_server.py` on board |
| Firmware | None for FIRE v2 | HELLO/BIND still pending |
| Admin | None | Can start independently |
| Luckfox | **Frozen** | Reference only — do not extend unless user asks |

---

## Log

| Date | Agent | Update |
|------|-------|--------|
| 2026-07-26 | Vision | Backend focus: `--backend onnx|pt`, setup scripts, BACKEND.md, NPU WSL toolchain doc |
| 2026-07-26 | Vision | Cubie field bench ready: `radxa/diag_tool/` — PyQt6, MJPEG, pair/guns/arm/fire, session cache |
| 2026-07-26 | Vision | Cubie field bench: `radxa/diag_tool/` (deferred until backend stable) |
| 2026-07-26 | Vision | YOLO26s v7 default on Cubie: `bird_yolo26s_v7_best.pt`, `deploy_yolo26s.ps1` |
| 2026-07-25 | Vision | Phase 1: `radxa/thunder_server.py` — REST API + MJPEG + YOLO detect + LoRa on Cubie |
| 2026-07-25 | Mobile | Phase 1: HttpThunderApi, connection settings, LoRa discover guns, pairing flow |
| 2026-07-25 | Vision | Cubie bird→LoRa bench: `radxa/bird_lora_test.py` (YOLOv8s temp until yolo26s done); LoRa+gun FIRE/STOP verified |
| 2026-07-25 | Vision | Cubie→gun LoRa bench: `radxa/lora/LORA_BENCH_TEST.md`, `sx1262_modem.py`, `lora_fire_test.py` (SX1262 TX @ 868 MHz, matches gun) |
| 2026-07-25 | Firmware | Makerfabs V2 868 MHz (RFM95W/SX1276): `lora_radio_config.h`, SX1276 driver + manual RST; default 868 MHz (433 via `-DLORA_FREQ_MHZ=433`) |
| 2026-07-25 | Vision | Radxa Cubie A7S bring-up started: `radxa/` camera scripts (IMX415 MJPEG server, snap, check) |
| 2026-07-21 | Vision | Luna handoff updated: Torizon OS install notes; LoRa → 868 MHz Waveshare Core1262-868M (SX1262); 433 MHz deprecated for new work |
| 2026-07-21 | Vision | Session handoff: Luckfox frozen; v6 5-class RKNN + 640 build on PC; LoRa v2 working; model/class mismatch root-caused; Luna SL 1680 chosen — see `HANDOFF_LUNA_SL1680.md` |
| 2026-07-17 | Vision/Luckfox | Restored production camera source to onboard SC3336 MIPI (`source=v4l2`); CP Plus IP path remains optional/dormant |
| 2026-07-16 | Vision/Luckfox | CP Plus IP camera: HTTP JPEG snapshot path in C++ bird app (opencv-mobile has no RTSP); camera.ini + build |
| 2026-06-22 | Firmware | Gun LoRa debug: non-blocking RX (`setDio0Action` + `startReceive`), `SAFETY_ENABLE` default 0 until HMMD wired; LORA_TEST + ACTUATOR_SAFETY troubleshooting |
| 2026-06-22 | Vision | Luckfox bird_v5 YOLOv8s: fixed rknn_yolov8_demo segfault (single-output `[1,6,2100]` postprocess patch), deployed to board — `out.png` on still image works. |
| 2026-06-22 | Vision | Luckfox live MJPEG: fixed empty logs — wrong RKNN output layout (anchor-major `[2100,6]` not channel-major), `hostname -I` in start script, `bird_detections.log` created at startup; deployed to `172.32.0.93`. |
| 2026-06-22 | Vision | Luckfox bird_v5 live **working**: split RKNN (boxes/scores), letterbox 320, conf 0.25; cleaned `luckfox/` layout + `FIELD_TEST.md` for pond deploy. |
| 2026-06-22 | Vision | Luckfox LoRa bench: `luckfox/cpp/lora_test_fire` (C SPI + AES FIRE/STOP), `LORA_TEST.md` wiring for SPI0 pins 12–16. |
| 2026-06-22 | Vision | LoRa gun link verified; `gun_params.default.ini`, auto-fire hook in bird live `main.cc`, `GUN_SEQUENCE.md`. |
| 2026-06-22 | Vision | Luckfox motion+track filter (Jetson parity): `bird_tracker.cc`, `detection.default.ini`, fire only on confirmed flying birds. |
| 2026-06-22 | Vision | Diag tool upgraded to **PyQt6**: embedded MJPEG live stream panel, Axonyx dark theme, thread-safe SSH workers (`luckfox/diag_tool/`). |
| 2026-06-22 | Vision | Runtime `conf_threshold` / `nms_threshold` in `detection.ini` + diagnostic **Bird detection** tab (bird app must be rebuilt once). |
| 2026-06-22 | Firmware | Actuator human safety: HMMD mmWave OT2 interlock on gun (`hmmd_safety.h`, `docs/ACTUATOR_SAFETY.md`). |
| 2026-07-07 | Vision | AgroSense v2 track: `docs/AGROSENSE_ARCHITECTURE.md`, `firmware/agrosense/`, `luckfox/agrosense/`, `luckfox/e32/` — LoRaWAN vs E32 mismatch documented; HMMD → INA_1; M0/M1 → GND. |
| 2026-07-26 | Vision | Cubie CSI IMX415 stuck on ISP warm-up: fixed GStreamer capture — raw BGR `fdsink` fails on A7S; switched to `jpegenc` + `cv2.imdecode`. Camera opens before ONNX warmup; preview during ISP discard; stronger gst orphan cleanup. Deployed to Cubie `192.168.137.64`. |
| 2026-07-26 | Vision | Cubie `bird_tracker.py`: motion mask + centroid tracking (Luckfox parity). FIRE only on confirmed moving birds; static wall false positives ignored. |
| 2026-07-26 | Vision | Cubie diag tool **Vision…** dialog: conf, imgsz, infer-every, stream/capture resolution; persisted in `~/.axonyx_thunder_diag.json`, pushed via SSH on Apply. |
| 2026-07-26 | Vision | Phase 1 NPU prep: Model Zoo downloaded/extracted; bird ONNX 6-head prune; calib list; `phase1_setup.sh` / `phase1_compile_in_docker.sh`. **Blocked:** `ubuntu-npu:v2.0.10.1` Docker (Allwinner portal). See `docs/radxa/PHASE1_STATUS.md`. |
| 2026-07-28 | Vision | Diag tool Connect timeout fix: skip CSI restart when HTTP up; SSH 30s; NPU `LD_LIBRARY_PATH` in auto-start; backend selector (default npu); clearer timeout errors; no auto-connect on launch. |
| 2026-07-30 | Vision | Workspace cleanup: legacy paths moved to `_archive/` (Luckfox, Flutter app, old training, root ONNX/PT); `.cursorignore` added; active scope = `radxa/`, `firmware/makerfabs_lora_gun/`, `vision/`, `training/radxa/`. |
| 2026-07-30 | Vision | **Handoff:** `docs/agents/HANDOFF_CUBIE_FIELD.md` — NPU working, diag Flash-to-Cubie, eth0 network notes, field-test checklist. |
| 2026-07-30 | Vision | Handoff review fixes: Flash scope clarified, sync_to_cubie includes vision/lora, CURRENT_BLOCKER marked resolved. |
| 2026-07-30 | Vision | **Phase 2b-a:** persistent NPU `--server` demo patch + `npu_persistent.py`; production `tile_2x2` default (conf 0.40, 1080p@25fps); see `docs/radxa/PHASE2B_STATUS.md`. WSL demo rebuilt — deploy `~/npu_demo/yolo26_demo_a733` before pond test. |

---

## Done checklist

- [x] Vision: pairing + session token (`POST /api/pair/*`)
- [x] Vision: gun store + `/api/guns/*` (pair, lock, test-fire)
- [x] Vision: `GET /api/guns/discovered` + dev simulate HELLO
- [x] Vision: `GET /api/status`, `/api/events`, `/api/arm`, `/api/stop`
- [ ] Vision: LoRa RX loop (hardware HELLO ingest)
- [ ] Vision: farm WiFi scan/connect (optional)
- [x] Mobile: `HttpThunderApi` + connection settings (mock toggle, LAN/hotspot URL)
- [ ] Mobile: discover guns UI wired on device with real Cubie
- [ ] Vision: deploy `thunder_server.py` on Cubie + systemd — **Flash to Cubie in diag tool; verify power-cycle**
- [ ] Firmware: HELLO beacon
- [x] Firmware: compile-time slot-filtered FIRE + ACK/deduplication
- [ ] Firmware: dynamic BIND provisioning
- [ ] Admin: device registry + QR label PDF
