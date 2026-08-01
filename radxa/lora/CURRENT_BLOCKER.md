# LoRa bench — current blocker (Cubie SX1262)

> **RESOLVED (2026-07-28+)** — SX1262 probe and Cubie→gun OTA (`--stop` / `--fire`) verified.  
> **Use:** `radxa/lora/LORA_BENCH_TEST.md` for current procedure.  
> This file is kept for wiring/SPI debug history only — do not treat as an active blocker.

**Date:** 2026-07-25 (historical)  
**Status:** ~~Gun side OK · Cubie SX1262 probe FAILING~~ → **RESOLVED**

---

## Summary

| Side | Hardware | Software | OTA to gun |
|------|----------|----------|------------|
| **Makerfabs gun (V2)** | RFM95W / SX1276 @ 868 MHz | `RFM95W/SX1276 868.0 MHz init ... SUCCESS` | N/A (receiver) |
| **Radxa Cubie** | Waveshare Core1262-868M / SX1262 on SPI1 | `spi_sx1262_probe.py` **FAIL** | Blocked |

We cannot test Cubie → Makerfabs until the SX1262 responds correctly on SPI.

---

## Symptom (reproducible)

```bash
python3 ~/radxa/lora/spi_sx1262_probe.py --verbose
```

All Waveshare init steps complete, then (before fix) probe reported false FAIL on `status=0x22`.

**Update 2026-07-25:** `0x22` = **STBY_XOSC** + cmd_status **1** (OK). Old probe treated any non-zero `cmd_err` as failure — **bug fixed** in `sx1262_modem.py`.

---

## What is working

- Cubie boots, SSH OK (`192.168.137.64` via ICS Ethernet).
- **SPI1 enabled:** `/dev/spidev1.0` exists.
- **SPI bus opens** and returns bytes (`xfer=[162, 162]` → `0xA2`) — not all `0xFF` / `0x00`, so MISO is likely connected.
- **GPIO lookup** resolves header pins 12 (BUSY) and 15 (RESET) on the correct gpiochip lines.
- **Python deps** on board: `spidev`, `gpiod`, `pycryptodome`.
- **Gun firmware** on Makerfabs V2 @ 868 MHz (SX1276 driver fix applied).

---

## What is failing

After hardware reset + `SET_STANDBY`, `GET_STATUS` reports:

| Field | Value | Meaning |
|-------|-------|---------|
| `mode` | `2` | Chip reports a standby-like state (not asleep) |
| `cmd_err` | `1` | **Last SPI command failed** — probe treats this as fatal |

Follow-on tests (`lora_fire_test.py --probe` / `--stop`) either fail with **`BUSY stuck high`** or **`SX1262 TX timeout`** — consistent with the chip not accepting the full init sequence.

---

## Why this is not the same as the old SX1278 “SPI-only” setup

| | Old SX1278 (433 MHz) | Waveshare SX1262 |
|--|----------------------|------------------|
| BUSY pin | Not used | **Required** — must be LOW before every SPI command |
| RESET | Often tied to 3.3 V | **GPIO pulse** at boot (header pin 15) |
| DIO | Optional (polled IRQ) | DIO1 optional for TX-only; DIO2 on-module |
| Idle SPI read | Version reg `0x12` @ 0x42 | Status-based protocol; `0xA2` ≠ “chip OK” |

Skipping BUSY/RESET worked on **SX1278**; **SX1262 will not** run reliably without them.

---

## Likely causes (ordered)

1. **BUSY line not actually reaching the module** — wrong header pin, cold joint, or BUSY read stuck/wrong (probe cannot complete commands → `cmd_err=1`).
2. **RESET pulse not reaching the module** — chip never leaves power-on reset cleanly.
3. **MOSI/MISO swapped** — partial garbage responses (less likely if `0xA2` is stable).
4. **CS on wrong pin** — SPI talks to wrong device or floating bus.
5. **3.3 V power** — module browns out during SPI (measure at module VCC under load).
6. **SPI speed** — try `--hz 100000` (100 kHz).
7. **Wrong SPI bus** — confirm overlay is **SPI1** and module CS → header pin **24** (`/dev/spidev1.0`).
8. **Defective module** — less likely if brand-new, but possible.

---

## Diagnostics to run next (on Cubie)

### 1. Confirm BUSY toggles on reset

```bash
# Install if needed: sudo apt install python3-libgpiod
python3 <<'PY'
import time, gpiod
from gpio_radxa import gpio_line_from_header_pin

chip, off = gpio_line_from_header_pin(12)
busy = gpiod.Chip(chip).get_line(off)
busy.request(consumer="busy_watch", type=gpiod.LINE_REQ_DIR_IN)

chip_r, off_r = gpio_line_from_header_pin(15)
rst = gpiod.Chip(chip_r).get_line(off_r)
rst.request(consumer="rst_pulse", type=gpiod.LINE_REQ_DIR_OUT, default_vals=[1])

print("BUSY before reset:", busy.get_value())
rst.set_value(0); time.sleep(0.02); rst.set_value(1); time.sleep(0.05)
print("BUSY after reset:", busy.get_value())
PY
```

**Expect:** BUSY changes (typically HIGH briefly, then LOW when idle).  
**If always 1 or always 0:** wiring or wrong pin.

### 2. Slower SPI probe

```bash
sudo python3 ~/radxa/lora/spi_sx1262_probe.py --hz 100000
```

### 3. SPI loopback sanity (optional)

Disconnect module, short MOSI↔MISO on the **Cubie header** only — `xfer` should echo written byte. Reconnect module after.

### 4. Multimeter

- **3.3 V** at Waveshare `3V3` pin (not 5 V header).
- **GND** common between Cubie and module.

---

## What is blocked until this is fixed

- `lora_fire_test.py --stop` / `--fire` (Cubie TX → gun RX)
- End-to-end Axonyx vision → gun LoRa path on Cubie
- Range / ACK testing

---

## Related files

| File | Role |
|------|------|
| `WIRING.md` | Pin table Cubie ↔ Core1262 |
| `LORA_BENCH_TEST.md` | Full bench procedure (when probe passes) |
| `spi_sx1262_probe.py` | Minimal chip detect |
| `sx1262_modem.py` / `lora_fire_test.py` | TX driver + encrypted packets |
| `firmware/makerfabs_lora_gun/` | Gun RX @ 868 MHz (**working**) |

---

## Agent / session notes

- Remote SSH tests from dev PC (2026-07-25) reproduced the same `cmd_err=1` failure.
- GPIO naming on Radxa uses `PIN_N` labels; `gpio_radxa.py` maps header pins 12/15.
- Gun ↔ Cubie link is **not** a frequency/driver mismatch on the gun side — the blocker is **Cubie SX1262 SPI init only**.

---

## Reference: Waveshare / pico-lorawan init vs our probe

Compared against:

- [Waveshare Core1262-868M wiki](https://www.waveshare.com/wiki/Core1262-868M) — BUSY mandatory, RESET pulse ≥100 µs, SPI ≤18 MHz
- [Waveshare Pico-LoRa-SX1262-868M](https://www.waveshare.com/wiki/Pico-LoRa-SX1262-868M) — same SX1262, pins on Pico HAT
- [siuwahzhong/lorawan-library-for-pico](https://github.com/siuwahzhong/lorawan-library-for-pico) `ws_dev` branch — `sx126x-board.c` + `board-config.h` for Waveshare SX1262

### What Waveshare reference firmware does (that our probe skips)

| Step | Waveshare / Semtech `sx126x-board.c` | Our `spi_sx1262_probe.py` |
|------|--------------------------------------|---------------------------|
| RESET pulse | LOW 20 ms → release (analog / pull-up) | LOW 10 ms → drive HIGH ✓ (similar) |
| **Wait on BUSY** before every SPI cmd | `while (BUSY==1)` | ✓ implemented |
| **Wakeup** | `GET_STATUS` over SPI with NSS toggle | ✗ not done |
| **TCXO on DIO3** | `SetDio3AsTcxoCtrl(1.7V)` + delay | ✗ **probe skips** (modem has it) |
| **Calibrate** | `Calibrate(0x7F)` after TCXO | ✗ **probe skips** |
| **DIO2 RF switch** | `SetDio2AsRfSwitchCtrl(true)` | ✗ **probe skips** (on-module RF switch) |
| **Image calibrate** | band-specific (868 MHz) | ✗ **probe skips** |
| DIO1 IRQ | initialized for TX/RX done | optional for TX-only |
| Protocol | **LoRaWAN** (TTN) | **Raw LoRa** AES packets to Makerfabs gun |

The Core1262 **schematic** shows **TCXO on DIO3** and **RF switch on DIO2** — these are configured by **SPI commands**, not extra wires. Skipping them can cause `cmd_err=1` even when MOSI/MISO/CS/BUSY/RESET are wired.

### Pin map (Pico HAT vs Cubie — different MCU, same radio rules)

| Signal | Waveshare Pico board (`board-config.h`) | Cubie (`WIRING.md`) |
|--------|----------------------------------------|---------------------|
| NSS/CS | GP3 | Header pin **24** |
| BUSY | GP2 | Header pin **12** |
| RESET | GP15 | Header pin **15** |
| DIO1 | GP20 | Header pin **13** (optional for probe) |
| MOSI/MISO/SCK | GP11/12/10 | Pins **19/21/23** |

### Likely software gap (not just wiring)

Our **probe is too minimal** — it only does RESET + `SET_STANDBY` + `GET_STATUS`.  
Waveshare’s driver always runs **TCXO + calibrate + DIO2 RF switch** before the chip is considered ready.

Full init lives in `sx1262_modem.py` (used by `lora_fire_test.py`), but probe must be updated to match before we trust pass/fail.

### Important: LoRaWAN ≠ our use case

The GitHub repo targets **LoRaWAN → TTN**. We need **raw LoRa** @ 868 MHz to match the Makerfabs gun (`lora_protocol.py`). Reuse the **radio HAL init** from `sx126x-board.c`, not the LoRaWAN join logic.

### Next code fix (planned)

1. ~~Upgrade `spi_sx1262_probe.py` to run the same init chain as `sx1262_modem.py`~~ **Done 2026-07-25** — shared `init_radio_hw()` / `probe_chip()`.
2. Re-test on Cubie; only then run `lora_fire_test.py --stop` toward the gun.
