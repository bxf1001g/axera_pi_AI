# LoRa bench test — Radxa Cubie (SX1262) → Makerfabs V2 gun (SX1276)

**Status:** Gun firmware verified @ **868 MHz / RFM95W / SX1276**.  
**Goal:** Prove over-the-air link with Waveshare Core1262-868M on the Cubie.

Both sides use **raw LoRa** (not LoRaWAN), **48-byte AES packets** from `lora_protocol.py` / `lora_crypto.h`.

---

## RF parameters (must match)

| Setting | Gun (`lora_radio_config.h`) | Cubie (`sx1262_modem.py`) |
|---------|------------------------------|---------------------------|
| Frequency | **868.0 MHz** | **868.0 MHz** (or both **865.4** for IN865) |
| Bandwidth | 125 kHz | 125 kHz |
| Spreading factor | 9 | 9 |
| Coding rate | 4/7 | 4/7 |
| Preamble | 8 | 8 |
| Sync word | 0x12 (private) | 0x12 (SX1262 reg 0x1424) |
| TX power | 10 dBm | 10 dBm |
| Packet | 48-byte AES | Same |

Chip families differ (**SX1276** vs **SX1262**) — that is OK for LoRa. Frequency and modulation must match.

---

## Hardware checklist

### Gun (PC + USB-UART)

- [ ] Makerfabs V2 board powered (5 V adapter recommended)
- [ ] **868 MHz antenna** on LoRa module
- [ ] Serial Monitor **115200** — boot shows:
  ```
  [LoRa] RFM95W/SX1276 868.0 MHz init ... SUCCESS
  ```
- [ ] Relays **not** loaded for first test (or use `--stop` only)

### Cubie (SSH)

- [ ] Waveshare Core1262 wired per `WIRING.md`
- [ ] `rsetup` → **Enable spidev on SPI1** → reboot
- [ ] `/dev/spidev1.0` exists
- [ ] **868 MHz antenna** on Waveshare module
- [ ] Boards **1–3 m apart** for first test (same room)

---

## Software setup (Cubie)

```bash
# On the Cubie (SSH)
sudo apt update
sudo apt install -y python3-pip python3-dev python3-libgpiod build-essential
pip3 install spidev pycryptodome

# Copy repo (from PC) or git clone
mkdir -p ~/radxa/lora
# scp -r radxa radxa@radxa-cubie-a7s.local:~/

cd ~
sudo python3 radxa/lora/spi_sx1262_probe.py
# expect: SX1262 probe: OK
```

---

## Test sequence

### Step 1 — SPI / chip probe

```bash
sudo python3 ~/radxa/lora/spi_sx1262_probe.py
```

**Pass:** `SX1262 probe: OK`  
**Fail:** Re-check wiring, 3.3 V, antenna, SPI1 overlay.

### Step 2 — Modem init only

```bash
sudo python3 ~/radxa/lora/lora_fire_test.py --probe
```

**Pass:** `SX1262 init OK`

### Step 3 — Safe STOP packet (recommended first OTA test)

1. Open gun **Serial Monitor** @ 115200.
2. On Cubie:

```bash
sudo python3 ~/radxa/lora/lora_fire_test.py --stop
```

**Pass on gun serial:**

```
Received len=48
NONCE OK
EMERGENCY STOP EXECUTED
```

**Pass on Cubie:** `TX STOP nonce=N (48 bytes)` with no Python error.

### Step 4 — FIRE test (only when STOP works)

⚠️ Gun will run valve/spark/exhaust sequence. Clear the bench.

```bash
sudo python3 ~/radxa/lora/lora_fire_test.py --fire --slot 0
```

**Pass on gun:**

```
Received len=48
NONCE OK
ACK TX nonce=N cmd=0x1 status=0
SEQUENCE STARTED
```

(`slot` must match `GUN_SLOT` in `gun_identity.h`, default **0**.)

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Gun silent, Cubie TX OK | Frequency mismatch (433 vs 868) | Gun `lora_radio_config.h` → 868; both antennas 868 |
| Gun silent | SF/BW/sync mismatch | Re-flash gun; use stock `lora_fire_test.py` |
| `BAD_PACKET` on gun | AES / length wrong | Do not modify `lora_crypto.h` / `lora_protocol.py` keys |
| `IGNORED: FIRE for slot N` | Wrong target slot | `--fire --slot 0` matches `GUN_SLOT` |
| `REPLAY` / no action | Nonce too low | Script auto-increments `~/.axonyx_lora_nonce.json` |
| Cubie `BUSY stuck` | BAD wiring / no 3.3 V | See `WIRING.md` |
| Intermittent RX | USB power on gun | Use 5 V wall adapter; press RESET once |

### India band

If you standardize on **IN865** (e.g. **865.4 MHz**), change **both**:

- Gun: `LORA_FREQ_MHZ_INT 865` in `lora_radio_config.h` (or `-DLORA_FREQ_MHZ_INT=865`)
- Cubie: `sudo python3 lora_fire_test.py --stop --freq 865.4`

---

## Deploy helper (from Windows PC)

```powershell
scp -r radxa/lora radxa@radxa-cubie-a7s.local:~/radxa/
scp lora_protocol.py radxa@radxa-cubie-a7s.local:~/
```

On Cubie, run from home with `PYTHONPATH=~` or keep repo layout as above.

---

## Next after bench pass

1. Integrate SX1262 TX into vision pipeline (bird detect → FIRE).
2. Optional: RX on Cubie for gun ACK packets.
3. Outdoor range test with mounted antennas.
