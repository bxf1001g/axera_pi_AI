#!/usr/bin/env python3
"""Detect swapped BUSY/RESET on Waveshare Core1262 ↔ Cubie header.

If Cubie pin 15 (RESET out) is wired to the module BUSY pad, driving RESET
high holds the chip BUSY line high and every probe fails with "BUSY stuck high".

Usage:
  python3 gpio_wiring_check.py
"""
from __future__ import annotations

import sys
import time

from gpio_radxa import DEFAULT_BUSY_HEADER_PIN, DEFAULT_RESET_HEADER_PIN, gpio_line_from_header_pin
from sx1262_modem import GpioBit


def main() -> int:
    busy_res = gpio_line_from_header_pin(DEFAULT_BUSY_HEADER_PIN)
    reset_res = gpio_line_from_header_pin(DEFAULT_RESET_HEADER_PIN)
    if not busy_res or not reset_res:
        print("GPIO lookup failed — run gpioinfo")
        return 1

    busy = GpioBit(*busy_res, f"PIN_{DEFAULT_BUSY_HEADER_PIN}")
    reset = GpioBit(*reset_res, f"PIN_{DEFAULT_RESET_HEADER_PIN}")
    busy.request_input()
    reset.request_output(1)

    b0 = busy.get()
    print(f"Header pin {DEFAULT_BUSY_HEADER_PIN} (BUSY in):  level={b0}")
    print(f"Header pin {DEFAULT_RESET_HEADER_PIN} (RESET out): level=1 (released)")

    reset.set(0)
    time.sleep(0.02)
    b1 = busy.get()
    print(f"After RESET driven LOW:  BUSY reads {b1}")

    reset.set(1)
    time.sleep(0.02)
    b2 = busy.get()
    print(f"After RESET driven HIGH: BUSY reads {b2}")

    busy.close()
    reset.close()

    if b0 == 1 and b1 == b2 == 1:
        print()
        print("FAIL: BUSY stuck high even with RESET low.")
        print("  → Most likely RESET and BUSY are swapped on the module.")
        print("  → Module left column bottom two pads:")
        print("       7th pad = RESET  → Cubie pin 15")
        print("       8th pad = BUSY   → Cubie pin 12")
        print("  See radxa/lora/WIRING.md")
        return 1

    if b0 == b1 == b2:
        print()
        print("WARN: BUSY level does not change when RESET toggles.")
        print("  → BUSY wire may be disconnected or on wrong header pin.")
        return 1

    print()
    print("OK: BUSY input responds independently of RESET — wiring looks plausible.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
