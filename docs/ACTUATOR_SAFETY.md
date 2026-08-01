# Actuator gun — human safety (mmWave)

**Problem:** After combustion, exhaust and pressure from the barrel are dangerous within several feet of the muzzle. A **10 ft pole** moves the hazard zone away but increases BOM and install cost.

**Solution:** Mount a **[Waveshare HMMD mmWave Sensor](https://www.waveshare.com/wiki/HMMD_mmWave_Sensor)** on each **actuator node** (gun). The gun **refuses FIRE** and **aborts an active sequence** if a person is in the configured danger zone.

The vision node does **not** run human detection for firing — safety is **local and fail-safe** on the gun MCU.

---

## Hardware

| Part | Role |
|------|------|
| [Makerfabs 4-Ch LoRa Relay](https://www.makerfabs.com/4-channel-lora-relay-10a.html) | Gun MCU + SX1278 + 3 relays (valve, spark, exhaust) |
| Waveshare HMMD mmWave | Human presence in front of barrel |
| Optional: RELAY 4 | Factory wiring interlock (see below) |

### HMMD wiring (gun node) — read before soldering

**Two common ways HMMD modules are destroyed on Makerfabs:**

| Mistake | Result |
|---------|--------|
| HMMD **3V3** on **5 V / 12 V** relay supply | Module dies instantly |
| **OT2** on **D5 (STATUS LED)** without care | MCU can drive **5 V** into 3.3 V OT2 → burned IO |

**Safe wiring:**

| HMMD pin | Connect to |
|----------|------------|
| 3V3 | **3U3** pad only — **measure 3.0–3.6 V** with multimeter before plugging sensor |
| GND | **GND** pad (programming header) |
| **OT2** | **A2** (MCU pin for relay CH4, unused) **through 4.7 kΩ resistor** |

```
HMMD OT2 ----[ 4.7 kΩ ]---- ATmega A2 (solder near Q4, MCU side)
HMMD 3V3 ----------------- 3U3 header pad
HMMD GND ----------------- GND header pad
```

**Do not use on the gun (after firmware is flashed):**

| Pin | Why |
|-----|-----|
| **RX, TX** | Same as USB-Serial debug @ 115200 — not for HMMD |
| **DTR** | USB auto-reset, not a sensor pin |
| **D5** | STATUS LED net — **5 V** risk; two field failures reported — **do not use** |
| Relay screw terminals | **240 V AC** |

Configure range gates with USB-TTL on a **bench setup** (HMMD TX/RX to adapter only). On the deployed gun use **OT2 + 3V3 + GND only** — no HMMD UART to Makerfabs.

OT2 behavior (Waveshare):

- **HIGH** = human present (motion / micro-motion / stationary body in zone)
- **LOW** = clear

### Relay mapping (current firmware)

| Relay | Pin | Function |
|-------|-----|----------|
| CH1 | 4 | Gas valve |
| CH2 | 3 | Spark |
| CH3 | A3 | Exhaust pump |
| CH4 | A2 | *Unused in sequence — optional safety interlock* |
| HMMD OT2 | **A2** | Relay CH4 MCU pin (`SAFETY_PIN`) — solder near **Q4**; relay CH4 not used in fire sequence |

**Silkscreen “D5” near relays is a diode part label, not a GPIO pad.** Do not use UART header RX, TX, or DTR for OT2.

### Recommended mechanical install

1. Mount HMMD on the gun housing, **aimed along the barrel bore** (wall-mount style).
2. Factory-configure **maximum distance gate** so detection covers ~2–4 m in front of the muzzle (not the whole field). Use Waveshare host software @ 115200 before sealing the enclosure.
3. Set **target disappearance delay** ≥ 2 s so brief glitches do not arm fire during a clear window.
4. Label: **“Do not stand in front of barrel when armed.”**

---

## Software behavior (firmware)

Implemented in `firmware/makerfabs_lora_gun/`:

| Event | Action |
|-------|--------|
| LoRa **FIRE** received, OT2 HIGH | **Ignore** — log `BLOCKED: human in safety zone` |
| Sequence running, OT2 goes HIGH | **Emergency STOP** — all relays off, log `ABORT: human entered zone` |
| LoRa **STOP** | Emergency stop (unchanged) |
| Periodic status | Serial line every 2 s: `SAFETY: CLEAR` or `SAFETY: HUMAN` |

No change to vision/Luckfox bird detection — birds still trigger LoRa FIRE; the **gun** is the final safety gate.

---

## Bench test without HMMD

Default firmware ships with **`SAFETY_ENABLE 0`** so LoRa FIRE works like before. After wiring OT2 to **A1** (or another `SAFETY_PIN`), set `#define SAFETY_ENABLE 1` in `hmmd_safety.h` and re-flash.

If safety is on but OT2 is not connected, the input pin may float HIGH → every FIRE logs `BLOCKED: human in safety zone` and relays never move (LoRa still works).

---

For extra safety, wire **RELAY 4** in series with spark or valve power so OT2 (or relay firmware) must allow energize. Firmware does not drive RELAY 4 today; document for a future hardware revision.

---

## LoRa protocol (future)

HELLO / ACK may report safety state for the mobile dashboard:

| HELLO byte | Value |
|------------|-------|
| `state` extension | bit1 = `human_present` |

Proposed ACK status: `3 = SAFETY_BLOCKED`. See `docs/LORA_PROTOCOL_V2.md` when Vision implements gun status UI.

---

## Testing procedure

1. Flash `makerfabs_lora_gun.ino` with `SAFETY_ENABLE 1`.
2. Open Serial @ 115200 — confirm `SAFETY: CLEAR` when nobody in front.
3. Stand in beam — `SAFETY: HUMAN`, send test FIRE → `BLOCKED`.
4. Start manual test sequence (short purge only in bench setup), walk into zone → `ABORT`.
5. Record gate settings in manufacturing log per gun serial.

---

## Comparison

| Approach | Pros | Cons |
|----------|------|------|
| 10 ft pole | Physical standoff | Cost, mechanics, aim |
| mmWave on gun | Low cost, local fail-safe | Must aim + tune gates; not a substitute for training |
| Vision-side human detect | Central | Latency, camera FOV, not fail-safe if link down |

**mmWave on the actuator is the chosen production path** for v1 safety without the pole.
