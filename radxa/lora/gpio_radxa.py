"""GPIO helpers for Radxa Cubie A7S 30-pin header (PIN_N labels in gpioinfo)."""
from __future__ import annotations

import re
import subprocess


def gpio_line_from_header_pin(pin: int) -> tuple[str, int] | None:
    """Map header pin number (e.g. 12 for BUSY) to (gpiochip path, line offset)."""
    # Radxa Cubie A7S + Waveshare Core1262 (verified via gpioinfo on board)
    CUBIE_A7S_PINS: dict[int, tuple[str, int]] = {
        12: ("/dev/gpiochip0", 37),  # header pin 12 — BUSY
        15: ("/dev/gpiochip1", 7),   # header pin 15 — RESET
    }
    if pin in CUBIE_A7S_PINS:
        return CUBIE_A7S_PINS[pin]

    pattern = re.compile(rf'"PIN_{pin}"')
    out = subprocess.check_output(["gpioinfo"], text=True, stderr=subprocess.STDOUT)
    chip_path: str | None = None
    for block in out.split("\n\n"):
        if not block.strip():
            continue
        first = block.splitlines()[0]
        if first.startswith("gpiochip"):
            chip_idx = int(first.split()[0].replace("gpiochip", ""))
            chip_path = f"/dev/gpiochip{chip_idx}"
        for line in block.splitlines():
            if pattern.search(line) and line.strip().startswith("line"):
                offset = int(line.split()[1].rstrip(":"))
                if chip_path:
                    return chip_path, offset
    return None


# Waveshare Core1262 wiring on Cubie A7S (radxa/lora/WIRING.md)
DEFAULT_BUSY_HEADER_PIN = 12
DEFAULT_RESET_HEADER_PIN = 15
