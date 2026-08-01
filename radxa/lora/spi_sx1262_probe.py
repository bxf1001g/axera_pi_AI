#!/usr/bin/env python3
"""Probe Waveshare Core1262 (SX1262) on Radxa Cubie SPI1.

Runs full Waveshare bring-up (TCXO, calibrate, DIO2 RF switch) via sx1262_modem.

GPIO (from radxa/lora/WIRING.md):
  BUSY = header pin 12
  RESET = header pin 15

Usage:
  python3 spi_sx1262_probe.py
  python3 spi_sx1262_probe.py --verbose
  python3 spi_sx1262_probe.py --hz 100000
"""
from __future__ import annotations

import argparse
import os
import sys

try:
    import spidev  # noqa: F401
except ImportError:
    print("Install: pip3 install spidev")
    sys.exit(1)

from gpio_radxa import DEFAULT_BUSY_HEADER_PIN, DEFAULT_RESET_HEADER_PIN, gpio_line_from_header_pin
from sx1262_modem import open_modem


def main() -> None:
    parser = argparse.ArgumentParser(description="SX1262 chip probe (Waveshare Core1262 on Cubie)")
    parser.add_argument("--spi", default="/dev/spidev1.0")
    parser.add_argument("--hz", type=int, default=1_000_000)
    parser.add_argument("--busy-pin", type=int, default=DEFAULT_BUSY_HEADER_PIN)
    parser.add_argument("--reset-pin", type=int, default=DEFAULT_RESET_HEADER_PIN)
    parser.add_argument("--verbose", "-v", action="store_true", help="Print each init step")
    args = parser.parse_args()

    if os.geteuid() != 0:
        print("Tip: run as user 'radxa' (gpio/spidev groups) or use sudo.", file=sys.stderr)

    busy_res = gpio_line_from_header_pin(args.busy_pin)
    reset_res = gpio_line_from_header_pin(args.reset_pin)
    print(f"GPIO BUSY header pin {args.busy_pin} -> {busy_res}")
    print(f"GPIO RESET header pin {args.reset_pin} -> {reset_res}")

    modem, spi, busy_gpio, reset_gpio = open_modem(
        spi_dev=args.spi,
        spi_hz=args.hz,
        busy_pin=args.busy_pin,
        reset_pin=args.reset_pin,
    )

    if args.verbose:
        busy = modem.busy_level()
        print(f"BUSY level before reset: {busy} (expect 0=low when idle)")
        if busy == 1:
            print("  WARNING: BUSY already high — run: python3 gpio_wiring_check.py")

    print(f"SPI open OK: {args.spi} @ {args.hz} Hz")

    try:
        modem.probe_chip(verbose=args.verbose)
        print("SX1262 probe: OK")
    except Exception as exc:
        print(f"SX1262 probe: FAILED — {exc}")
        print("Check: 3.3V, antenna, MOSI/MISO/CLK/CS/BUSY/RESET (see WIRING.md)")
        sys.exit(1)
    finally:
        spi.close()
        if busy_gpio:
            busy_gpio.close()
        if reset_gpio:
            reset_gpio.close()


if __name__ == "__main__":
    main()
