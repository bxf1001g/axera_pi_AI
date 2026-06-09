# Phase 1 Hardware Test Checklist

## Prerequisites

### Makerfabs gun node (ATmega328P)
- Board: **Arduino Uno** in Arduino IDE
- Libraries: **RadioLib 4.0.3** (not latest), **AESLib**
- Sketch: `firmware/makerfabs_lora_gun/makerfabs_lora_gun.ino`
- USB-UART wiring: 3V3, GND, RX↔TXD, TX↔RXD, DTR
- Serial monitor: **115200 baud**

### Axera Pi master
```bash
pip install -r requirements.txt
sudo python3 axera_pi_sample.py   # port 80 may need root
```
- SX1278 LoRa module on SPI bus 1, device 0
- Frequency: **433 MHz** (must match gun `radio.begin(433.0, ...)`)

## Test matrix

| # | Test | Steps | Pass criteria |
|---|------|-------|---------------|
| 1 | Pi boots | Start `axera_pi_sample.py` via electerm | Flask UI loads on `:80` |
| 2 | Manual FIRE | Press FIRE in UI | Gun serial: `NONCE OK`, `SEQUENCE STARTED`, relays cycle |
| 3 | Replay attack | Capture 48-byte packet, re-send same bytes | Gun: `REPLAY_REJECTED`, no fire |
| 4 | Emergency STOP | FIRE then STOP during sequence | All relays off, `EMERGENCY STOP EXECUTED` |
| 5 | Simulated YOLO | Wait 30 s without UI click | Pi: `[YOLO_SIM] bird detected`, gun fires |
| 6 | Nonce monotonicity | Two rapid FIRE clicks | Both accepted if gun idle; Pi nonce increments |
| 7 | Busy reject | FIRE while gun busy | `IGNORED: Gun is currently busy.` |
| 8 | EEPROM wear | 50+ accepts (or nonce hits gate) | One `EEPROM_CHKPT` line; reboot rejects old nonces |

## Debug

- **Pi log:** `[LoRa TX] cmd=0x01 nonce=N len=48` (no plaintext)
- **Gun log:** `NONCE boot floor=X gate=Y` on startup; on RX: `RX pkt len=48` then `NONCE OK`
- **RadioLib note:** `receive()` / `readData()` return `ERR_NONE` (0) on success — not the packet length
- **No RX:** verify sync word, bandwidth (125 kHz), SF (9), CR (7), freq (433 MHz), preamble (8)

## Local protocol smoke test (no hardware)

```bash
python -c "from lora_protocol import *; n=NonceManager(); p=build_wire_packet(CMD_FIRE,n.next(),{'pf':15000,'gf':350,'gp':6,'gg':100,'sd':0,'sk':500,'sr':3,'sg':300,'ex':15000}); assert len(p)==48"
```
