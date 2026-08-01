# Waveshare Core1262-HF / 868M → Radxa Cubie A7S wiring

Module: [Waveshare Core1262-868M](https://www.waveshare.com/wiki/Core1262-868M) (SX1262, 850–930 MHz HF variant uses same pinout).

Cubie header: **30-pin GPIO** — see [Radxa A7S hardware info](https://docs.radxa.com/en/cubie/a7s/hardware-use/hardware-info).

---

## 1. Wire table (recommended bench setup)

Use the **30-pin header** on the Cubie. **3.3 V only** on the LoRa module.

| Core1262 pin | → | Cubie A7S (30-pin) | SoC signal | Role |
|--------------|---|-------------------|------------|------|
| **3V3** | → | **Pin 1** or **17** | +3.3V | Power |
| **GND** | → | **Pin 6**, **14**, **20**, **25**, or **30** | GND | Ground |
| **MOSI** | → | **Pin 19** | PD12 | SPI1-MOSI |
| **MISO** | → | **Pin 21** | PD13 | SPI1-MISO |
| **CLK** | → | **Pin 23** | PD11 | SPI1-CLK |
| **CS** (NSS) | → | **Pin 24** | PD10 | SPI1-CS0 |
| **BUSY** | → | **Pin 12** | PB5 | Must read before SPI |
| **RESET** | → | **Pin 15** | PL7 | Active-low reset |
| **DIO1** | → | **Pin 13** | PL6 | IRQ (optional for TX-only) |
| **RXEN / TXEN** | — | *not wired* | — | RF switch on module PCB |
| **DIO2** | — | *not wired* | — | RF switch (enabled via SPI) |
| **DIO3** | — | *not wired* | — | TCXO (enabled via SPI) |

### Core1262 module pins (your board — top view, USB/antenna away from you)

Read labels on the **blue PCB**. Two rows of 8 pads:

```
LEFT column (top→bottom)     RIGHT column (top→bottom)
  ANT                          GND
  GND                          GND
  CS  ──────────────► Cubie pin 24 (SPI CS)
  CLK ──────────────► Cubie pin 23
  MOSI ─────────────► Cubie pin 19
  MISO ─────────────► Cubie pin 21
  RESET ────────────► Cubie pin 15   ← NOT the same as BUSY
  BUSY ─────────────► Cubie pin 12   ← bottom-left pad on module

  (right side bottom)  3V3 ──► Cubie pin 1 or 17
                       GND ──► Cubie pin 6 (any GND)
```

**Common wiring mistake:** RESET and BUSY are the **two bottom pads on the left** — easy to swap.

**Do not wire:** RXEN, TXEN, DIO1, DIO2 (handled on-module or via SPI commands).

### ASCII (30-pin header, top view, pins 1 top-left odd column)

```
     ODD (left)          EVEN (right)
  1  3.3V ─────────────  2  5V  (do NOT use for LoRa)
  3  PJ23               4  5V
  5  PJ22               6  GND ◄── LoRa GND
  7  PB0                8  PB9
  9  GND                10 PB10
 11  PB1                12 PB5 ◄── LoRa BUSY
 13  PL6 ◄── LoRa DIO1  14 GND
 15  PL7 ◄── LoRa RESET 16 PJ24
 17  3.3V ◄── LoRa VCC  18 PJ25
 19  PD12 ◄── MOSI      20 GND
 21  PD13 ◄── MISO      22 PL5
 23  PD11 ◄── CLK       24 PD10 ◄── CS
 25  GND                26 PD14
 27  PD17               28 PD16
 29  PB2                30 GND
```

---

## 2. Before powering on

1. **Antenna connected** — never transmit without an antenna (damages PA).
2. **3.3 V only** — Core1262 is **not** 5 V tolerant.
3. **Short wires** (<15 cm for first bench test).
4. **Common ground** between Cubie and module.

---

## 3. Enable SPI in software (one-time)

```bash
sudo rsetup
```

`Overlays` → `Manage overlays` → **`[*] Enable spidev on SPI1`**

Reboot:

```bash
sudo reboot
```

Verify:

```bash
ls -l /dev/spidev*
# expect: /dev/spidev1.0  (SPI1, chip select 0)
```

---

## 4. Software GPIO map (for driver later)

| Signal | Linux name | Header pin |
|--------|------------|------------|
| SPI bus | `/dev/spidev1.0` | MOSI/MISO/CLK/CS |
| BUSY | `PB5` | 12 |
| RESET | `PL7` | 15 |
| DIO1 | `PL6` | 13 |

Use `libgpiod` or sysfs to export these GPIOs in the test script.

---

## 5. RF notes (India)

| Setting | Value |
|---------|--------|
| Module | Core1262-**HF** 850–930 MHz |
| Suggested band | **IN865** (e.g. 865.4 MHz) — verify local rules |
| Protocol | `docs/LORA_PROTOCOL_V2.md` (unchanged AES packets) |

**Makerfabs V2 guns** use **RFM95W / SX1276 @ 868 MHz** — they **can** hear this radio when RF params match (`LORA_BENCH_TEST.md`). Legacy **433 MHz SX1278** guns will not.

---

## 6. Next step after wiring

SPI smoke test (after overlay + reboot):

```bash
# install if needed: sudo apt install python3-spidev
python3 -c "
import spidev
s=spidev.SpiDev(); s.open(1,0); s.max_speed_hz=1000000
print('SPI1 OK, xfer:', s.xfer2([0x00,0x00]))
s.close()
"
```

Then we add `radxa/lora/spi_ping.py` for SX1262 register read (chip version).
