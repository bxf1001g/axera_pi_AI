#!/usr/bin/env python3
"""Send encrypted LoRa packets from Radxa Cubie (SX1262) to Makerfabs gun.

Safe first test: --stop (no relay fire, gun prints EMERGENCY STOP EXECUTED).

Usage (on Cubie, repo root or copy radxa/ to home):
  sudo pip3 install spidev pycryptodome
  sudo apt install python3-libgpiod
  sudo python3 radxa/lora/lora_fire_test.py --probe
  sudo python3 radxa/lora/lora_fire_test.py --stop
  sudo python3 radxa/lora/lora_fire_test.py --fire --slot 0

Gun Serial Monitor @ 115200 — expect on --stop:
  Received len=48
  NONCE OK
  EMERGENCY STOP EXECUTED
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lora_protocol import CMD_FIRE, CMD_STOP, WIRE_LEN, build_wire_packet  # noqa: E402

from sx1262_modem import DEFAULT_FREQ_MHZ, LoRaConfig, open_modem  # noqa: E402

NONCE_FILE = Path.home() / ".axonyx_lora_nonce.json"

DEFAULT_FIRE_PARAMS = {
    "pf": 2000,
    "gf": 450,
    "gp": 6,
    "gg": 100,
    "sd": 2500,
    "sk": 500,
    "sr": 3,
    "sg": 250,
    "ex": 15000,
}


def load_nonce() -> int:
    if NONCE_FILE.is_file():
        try:
            data = json.loads(NONCE_FILE.read_text(encoding="utf-8"))
            return int(data.get("nonce", 0))
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    return 0


def save_nonce(value: int) -> None:
    NONCE_FILE.write_text(json.dumps({"nonce": value}, indent=2) + "\n", encoding="utf-8")


def next_nonce() -> int:
    n = load_nonce() + 1
    save_nonce(n)
    return n


def main() -> None:
    parser = argparse.ArgumentParser(description="Cubie SX1262 → Makerfabs gun LoRa test")
    parser.add_argument("--probe", action="store_true", help="Init SX1262 only (no TX)")
    parser.add_argument("--stop", action="store_true", help="Send STOP (safe bench test)")
    parser.add_argument("--fire", action="store_true", help="Send FIRE to --slot (relays will run!)")
    parser.add_argument("--slot", type=int, default=0, help="Target gun slot 0..7")
    parser.add_argument("--freq", type=float, default=DEFAULT_FREQ_MHZ, help="MHz (868.0 or 865.4)")
    parser.add_argument("--spi", default="/dev/spidev1.0")
    parser.add_argument("--repeat", type=int, default=1, help="TX count (STOP only)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Print init steps")
    args = parser.parse_args()

    if not any((args.probe, args.stop, args.fire)):
        parser.error("choose --probe, --stop, or --fire")

    cfg = LoRaConfig(freq_mhz=args.freq)
    modem, spi, busy, reset = open_modem(spi_dev=args.spi, cfg=cfg)
    try:
        print(f"Initializing SX1262 @ {cfg.freq_mhz} MHz BW{cfg.bw_khz} SF{cfg.sf} CR4/{cfg.cr_denom} ...")
        modem.init_lora(verbose=args.verbose)
        print("SX1262 init OK")
        if args.probe:
            return

        if args.stop:
            for i in range(args.repeat):
                nonce = next_nonce()
                wire = build_wire_packet(CMD_STOP, nonce)
                assert len(wire) == WIRE_LEN
                print(f"TX STOP nonce={nonce} ({len(wire)} bytes)")
                modem.transmit(wire)
                if i + 1 < args.repeat:
                    time.sleep(0.5)
            print("Done. Check gun serial for Received len=48 / NONCE OK / EMERGENCY STOP")
            return

        if args.fire:
            nonce = next_nonce()
            wire = build_wire_packet(
                CMD_FIRE,
                nonce,
                DEFAULT_FIRE_PARAMS,
                target_slot=args.slot,
            )
            print(f"TX FIRE nonce={nonce} slot={args.slot} ({len(wire)} bytes)")
            print("WARNING: gun will run gas/spark/exhaust sequence if accepted.")
            modem.transmit(wire)
            print("Done. Check gun serial for ACK TX / SEQUENCE STARTED")
    finally:
        spi.close()
        if busy:
            busy.close()
        if reset:
            reset.close()


if __name__ == "__main__":
    main()
