# AGENTS.md

## Cursor Cloud specific instructions

### What this repo is
Axonyx bird-repellent system for the **Axera Pi** SBC. Components:
- `axera_pi_sample.py` — Flask web UI + LoRa transmitter bridge (main app, port **80**).
- `bird_detector.py` — RTSP + YOLO (ultralytics/OpenCV) detection loop with LoRa auto-fire.
- `lora_protocol.py` — pure-Python AES-128-CBC 48-byte LoRa packet protocol (hardware-independent).
- `firmware/makerfabs_lora_gun/` — Arduino/ATmega328P gun-node sketch (build in Arduino IDE, not here).
- `training/` — YOLO training/export scripts with a **separate** `training/requirements-train.txt` (torch/torchvision, not installed by the default setup).

### Environment
- A Python venv is created at `.venv` by the update script. Activate with `source .venv/bin/activate` or call `.venv/bin/python` directly.
- `spidev` is a C extension and needs `python3-dev` + `build-essential` to compile; the update script installs these. It installs fine but only *functions* on real Pi SPI hardware.

### Hardware limitation (important)
`axera_pi_sample.py` calls `init_lora()` at import time, which talks to the SX1278 LoRa module over SPI (`/dev/spidev1.0`). On any non-Pi machine (including this VM) this raises `OSError: [Errno 9] Bad file descriptor`, so **the Flask web server cannot be started here** without the Pi hardware. Do not "fix" this by editing the app — it is expected off-hardware.
`bird_detector.py` additionally needs an RTSP camera and a trained `.pt` model (git-ignored, absent here).

### What you CAN run/verify off-hardware
- Compile check: `.venv/bin/python -m py_compile axera_pi_sample.py bird_detector.py lora_protocol.py training/*.py`
- Import check: `bird_detector` and `lora_protocol` import cleanly; `axera_pi_sample` does not (hardware, see above).
- Documented LoRa smoke test (no hardware) — see `docs/PHASE1_TEST.md` ("Local protocol smoke test").
- Detection stack sanity: `YOLO('yolo11n.pt').predict(...)` on a synthetic frame validates torch + ultralytics + OpenCV.

### Lint / test
There is **no** configured linter or test framework in this repo (no ruff/flake8/pytest config). Use `py_compile` for a syntax check and the `docs/PHASE1_TEST.md` smoke test for protocol validation.
