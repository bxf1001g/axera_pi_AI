#!/usr/bin/env python3
"""Minimal SX1262 LoRa TX driver for Waveshare Core1262 on Radxa Cubie A7S.

Matches Makerfabs gun (SX1276 @ 868 MHz, RadioLib 4.0.3):
  868.0 MHz, BW 125 kHz, SF9, CR 4/7, preamble 8, sync word 0x12 (private).
"""
from __future__ import annotations

import time
from dataclasses import dataclass

try:
    import spidev
except ImportError as exc:  # pragma: no cover
    raise SystemExit("pip3 install spidev") from exc

try:
    import gpiod
except ImportError as exc:  # pragma: no cover
    raise SystemExit("sudo apt install python3-libgpiod") from exc


# --- RF link (must match firmware/makerfabs_lora_gun/lora_radio_config.h) ---
DEFAULT_FREQ_MHZ = 868.0
DEFAULT_BW_KHZ = 125.0
DEFAULT_SF = 9
DEFAULT_CR_DENOM = 7  # 4/7
DEFAULT_PREAMBLE = 8
DEFAULT_TX_DBM = 10
# SX1262 register encoding for SX1276 sync word 0x12 (private network).
SYNC_WORD_REG = bytes([0x14, 0x24])


@dataclass
class LoRaConfig:
    freq_mhz: float = DEFAULT_FREQ_MHZ
    bw_khz: float = DEFAULT_BW_KHZ
    sf: int = DEFAULT_SF
    cr_denom: int = DEFAULT_CR_DENOM
    preamble: int = DEFAULT_PREAMBLE
    tx_dbm: int = DEFAULT_TX_DBM


class GpioBit:
    def __init__(self, chip_path: str, offset: int, name: str) -> None:
        self._chip = gpiod.Chip(chip_path)
        self._line = self._chip.get_line(offset)
        self.name = name

    def request_output(self, value: int = 0) -> None:
        self._line.request(consumer="sx1262_modem", type=gpiod.LINE_REQ_DIR_OUT, default_vals=[value])

    def request_input(self) -> None:
        self._line.request(consumer="sx1262_modem", type=gpiod.LINE_REQ_DIR_IN)

    def set(self, value: int) -> None:
        self._line.set_value(value)

    def get(self) -> int:
        return self._line.get_value()

    def close(self) -> None:
        self._line.release()
        self._chip.close()


def gpio_offset_from_name(name: str) -> int | None:
    """Legacy SoC name lookup (PB5) — Radxa images use PIN_N via gpio_radxa."""
    import subprocess

    bank, idx = name[1], int(name[2:])
    needle = f"line  {idx}:"
    out = subprocess.check_output(["gpioinfo"], text=True, stderr=subprocess.STDOUT)
    for block in out.split("\n\n"):
        if f"gpiochip{bank}" in block:
            for line in block.splitlines():
                if needle in line:
                    return int(line.split()[1].rstrip(":"))
    return None


def open_gpio_from_header_pin(pin: int, direction: str, name: str) -> GpioBit | None:
    from gpio_radxa import gpio_line_from_header_pin

    resolved = gpio_line_from_header_pin(pin)
    if resolved is None:
        return None
    chip_path, offset = resolved
    bit = GpioBit(chip_path, offset, name)
    if direction == "in":
        bit.request_input()
    else:
        bit.request_output(1)
    return bit


class SX1262Modem:
    CMD_SET_STANDBY = 0x80
    CMD_SET_PACKETTYPE = 0x8A
    CMD_SET_RFFREQUENCY = 0x86
    CMD_SET_MODULATIONPARAMS = 0x8B
    CMD_SET_PACKETPARAMS = 0x8C
    CMD_SET_TXPARAMS = 0x8E
    CMD_SET_PACONFIG = 0x95
    CMD_SET_REGULATORMODE = 0x96
    CMD_CALIBRATE = 0x89
    CMD_CALIBRATE_IMAGE = 0x98
    CMD_SET_DIO2_AS_RFSWITCH = 0x9D
    CMD_SET_DIO3_AS_TCXO = 0x97
    CMD_SET_BUFFERBASEADDRESS = 0x8F
    CMD_WRITE_BUFFER = 0x0E
    CMD_SET_TX = 0x83
    CMD_SET_DIOIRQPARAMS = 0x08
    CMD_GET_IRQSTATUS = 0x12
    CMD_CLR_IRQSTATUS = 0x02
    CMD_GET_STATUS = 0xC0

    # Command status is bits 3:1 of the status byte (Semtech GET_STATUS).
    CMD_STATUS_BUSY = {0, 1, 2}
    CMD_STATUS_ERROR = {3, 4, 5}  # timeout, processing error, failure to execute

    CHIP_MODE_NAMES = {
        0: "UNKNOWN",
        1: "STBY_RC",
        2: "STBY_XOSC",
        3: "FS",
        4: "RX",
        5: "TX",
    }

    STDBY_RC = 0x00
    STDBY_XOSC = 0x01
    PACKET_LORA = 0x01
    REGULATOR_DC_DC = 0x01
    TCXO_CTRL_1_8V = 0x02
    TCXO_WAKEUP_MS = 50
    INIT_SPI_HZ = 500_000
    HEADER_EXPLICIT = 0x00
    CRC_ON = 0x01
    IQ_STANDARD = 0x00
    IRQ_TX_DONE = 0x0001
    IRQ_RX_DONE = 0x0002
    IRQ_TIMEOUT = 0x0200

    REG_LORA_SYNC_WORD = 0x0740
    REG_TX_CLAMP = 0x08D8

    def __init__(
        self,
        spi: spidev.SpiDev,
        busy: GpioBit | None,
        reset: GpioBit | None,
        cfg: LoRaConfig | None = None,
    ) -> None:
        self.spi = spi
        self.busy = busy
        self.reset = reset
        self.cfg = cfg or LoRaConfig()

    def wait_busy(self, timeout: float = 1.0) -> None:
        if self.busy is None:
            time.sleep(0.001)
            return
        deadline = time.time() + timeout
        while self.busy.get() == 1:
            if time.time() > deadline:
                raise TimeoutError(f"{self.busy.name} BUSY stuck high")
            time.sleep(0.0005)

    def busy_level(self) -> int | None:
        return self.busy.get() if self.busy is not None else None

    def spi_xfer(self, data: list[int] | bytes, *, post_busy_timeout: float = 1.0) -> bytes:
        """Full-duplex SPI exchange (spidev asserts CS)."""
        self.wait_busy()
        rx = bytes(self.spi.xfer2(list(data)))
        self.wait_busy(timeout=post_busy_timeout)
        return rx

    def command(self, cmd: bytes, response_len: int = 0, *, post_busy_timeout: float = 1.0) -> bytes:
        tx = bytearray(cmd)
        if response_len:
            tx.extend([0x00] * response_len)
        rx = self.spi_xfer(tx, post_busy_timeout=post_busy_timeout)
        if response_len:
            return rx[len(cmd) :]
        return b""

    def wakeup(self) -> None:
        """Semtech / Waveshare wake-up: GET_STATUS after reset."""
        self.spi_xfer([self.CMD_GET_STATUS, 0x00])

    def get_status(self) -> tuple[int, int, int]:
        """Return (chip_mode, cmd_status, raw_status_byte)."""
        rx = self.spi_xfer([self.CMD_GET_STATUS, 0x00])
        status = rx[1] if len(rx) >= 2 else 0
        mode = (status >> 4) & 0x07
        cmd_status = (status >> 1) & 0x07
        return mode, cmd_status, status

    @classmethod
    def cmd_status_ok(cls, cmd_status: int) -> bool:
        return cmd_status not in cls.CMD_STATUS_ERROR

    def write_register(self, address: int, data: bytes) -> None:
        self.command(bytes([0x0D]) + address.to_bytes(2, "big") + data)

    def read_register(self, address: int, length: int = 1) -> bytes:
        tx = bytes([0x1D]) + address.to_bytes(2, "big") + bytes([0x00] * (1 + length))
        rx = self.spi_xfer(tx)
        return rx[4 : 4 + length]

    def read_irq(self) -> int:
        rx = self.spi_xfer([self.CMD_GET_IRQSTATUS, 0x00, 0x00, 0x00])
        if len(rx) < 4:
            return 0
        return (rx[2] << 8) | rx[3]

    def last_cmd_status(self, rx: bytes) -> int:
        if not rx:
            return 0
        return (rx[0] >> 1) & 0x07

    def command_checked(self, cmd: bytes, *, post_busy_timeout: float = 1.0) -> None:
        self.spi_xfer(cmd, post_busy_timeout=post_busy_timeout)
        _, cmd_status, raw = self.get_status()
        if not self.cmd_status_ok(cmd_status):
            raise RuntimeError(
                f"SX1262 command 0x{cmd[0]:02X} failed (cmd_status={cmd_status}, status=0x{raw:02X})"
            )

    def clear_irq(self, mask: int = 0xFFFF) -> None:
        self.command(bytes([self.CMD_CLR_IRQSTATUS]) + mask.to_bytes(2, "big"))

    def hard_reset(self) -> None:
        """Waveshare sx126x-board.c timing: 10 ms settle, 20 ms low, release, wait BUSY."""
        if self.reset is None:
            return
        time.sleep(0.01)
        self.reset.set(0)
        time.sleep(0.02)
        self.reset.set(1)
        time.sleep(0.01)
        self.wait_busy(timeout=1.0)

    def _tcxo_timeout_bytes(self) -> bytes:
        # Semtech timeout units: 15.625 us per tick; Waveshare uses 5 ms.
        ticks = int(self.TCXO_WAKEUP_MS * 1000 / 15.625)
        return ticks.to_bytes(3, "big")

    def init_radio_hw(self, *, verbose: bool = False, retries: int = 5) -> None:
        """Core1262 bring-up per Waveshare sx126x-board.c (TCXO, calibrate, RF switch)."""
        last_err: Exception | None = None
        saved_hz = self.spi.max_speed_hz
        self.spi.max_speed_hz = self.INIT_SPI_HZ
        try:
            for attempt in range(1, retries + 1):
                try:
                    self._init_radio_hw_once(verbose=verbose, attempt=attempt, retries=retries)
                    return
                except TimeoutError as exc:
                    last_err = exc
                    if attempt < retries:
                        if verbose:
                            print(f"  retry {attempt}/{retries - 1} after {exc}")
                        time.sleep(0.1 * attempt)
            if last_err:
                raise last_err
        finally:
            self.spi.max_speed_hz = saved_hz

    def _init_radio_hw_once(self, *, verbose: bool = False, attempt: int = 1, retries: int = 1) -> None:
        def step(msg: str) -> None:
            if verbose:
                prefix = f"[{attempt}/{retries}] " if retries > 1 else ""
                print(f"{prefix}{msg}")

        step("RESET ...")
        self.hard_reset()
        step("WAKEUP (GET_STATUS) ...")
        self.wakeup()
        step("SET_STANDBY ...")
        self.command(bytes([self.CMD_SET_STANDBY, self.STDBY_RC]))
        step("SET_REGULATOR_MODE (DC-DC) ...")
        self.command(bytes([self.CMD_SET_REGULATORMODE, self.REGULATOR_DC_DC]))
        step("SET_DIO2_AS_RFSWITCH ...")
        self.command(bytes([self.CMD_SET_DIO2_AS_RFSWITCH, 0x01]))
        tcxo = bytes([self.CMD_SET_DIO3_AS_TCXO, self.TCXO_CTRL_1_8V]) + self._tcxo_timeout_bytes()
        step("SET_DIO3_AS_TCXO (1.8V) ...")
        self.command(tcxo, post_busy_timeout=10.0)
        time.sleep(0.01)
        step("CALIBRATE (0x7F) ...")
        self.command(bytes([self.CMD_CALIBRATE, 0x7F]), post_busy_timeout=10.0)
        time.sleep(0.01)
        step("CALIBRATE_IMAGE (868 MHz) ...")
        self.command(bytes([self.CMD_CALIBRATE_IMAGE, 0xD7, 0xDB]), post_busy_timeout=10.0)
        step("SET_PACKET_TYPE (LoRa) ...")
        self.command(bytes([self.CMD_SET_PACKETTYPE, self.PACKET_LORA]))
        # Semtech datasheet: fix PA clamping before TX.
        clamp = self.read_register(self.REG_TX_CLAMP, 1)[0] | 0x1E
        self.write_register(self.REG_TX_CLAMP, bytes([clamp]))
        self.clear_irq()
        mode, cmd_status, raw = self.get_status()
        mode_name = self.CHIP_MODE_NAMES.get(mode, f"MODE_{mode}")
        step(f"STATUS {mode_name} cmd_status={cmd_status} raw=0x{raw:02X}")
        if not self.cmd_status_ok(cmd_status):
            raise RuntimeError(
                f"SX1262 command error after init (cmd_status={cmd_status}, status=0x{raw:02X})"
            )

    def probe_chip(self, *, verbose: bool = False) -> None:
        """Health check: full Waveshare HW init + clean status."""
        self.init_radio_hw(verbose=verbose)
        mode, cmd_status, raw = self.get_status()
        mode_name = self.CHIP_MODE_NAMES.get(mode, f"MODE_{mode}")
        print(f"SX1262 status: {mode_name} cmd_status={cmd_status} raw=0x{raw:02X}")
        if not self.cmd_status_ok(cmd_status):
            raise RuntimeError("SX1262 command error — check wiring (MOSI/MISO/CS/BUSY/RESET)")

    @staticmethod
    def _bw_param(bw_khz: float) -> int:
        table = {
            7.8: 0x00,
            10.4: 0x08,
            15.6: 0x01,
            20.8: 0x09,
            31.25: 0x02,
            41.7: 0x0A,
            62.5: 0x03,
            125.0: 0x04,
            250.0: 0x05,
            500.0: 0x06,
        }
        for k, v in table.items():
            if abs(bw_khz - k) < 0.5:
                return v
        raise ValueError(f"unsupported BW {bw_khz} kHz")

    @staticmethod
    def _cr_param(cr_denom: int) -> int:
        mapping = {5: 0x01, 6: 0x02, 7: 0x03, 8: 0x04}
        if cr_denom not in mapping:
            raise ValueError(f"unsupported CR 4/{cr_denom}")
        return mapping[cr_denom]

    def init_lora(self, *, verbose: bool = False) -> None:
        cfg = self.cfg
        self.init_radio_hw(verbose=verbose)

        freq_hz = int(cfg.freq_mhz * 1_000_000)
        freq_reg = int(freq_hz / 32_000_000 * (1 << 25))
        self.command(bytes([self.CMD_SET_RFFREQUENCY]) + freq_reg.to_bytes(4, "big"))

        self.command(bytes([self.CMD_SET_PACONFIG, 0x04, 0x07, 0x00, 0x01]))
        self.command(bytes([self.CMD_SET_TXPARAMS, cfg.tx_dbm & 0xFF, 0x04]))

        ldro = 0x01 if cfg.sf >= 11 else 0x00
        mod = bytes(
            [
                self.CMD_SET_MODULATIONPARAMS,
                cfg.sf,
                self._bw_param(cfg.bw_khz),
                self._cr_param(cfg.cr_denom),
                ldro,
            ]
        )
        self.command(mod)

        pkt = bytes(
            [
                self.CMD_SET_PACKETPARAMS,
                (cfg.preamble >> 8) & 0xFF,
                cfg.preamble & 0xFF,
                self.HEADER_EXPLICIT,
                0xFF,
                self.CRC_ON,
                self.IQ_STANDARD,
            ]
        )
        self.command(pkt)
        self.write_register(self.REG_LORA_SYNC_WORD, SYNC_WORD_REG)
        self.command(bytes([self.CMD_SET_BUFFERBASEADDRESS, 0x00, 0x00]))

        irq_mask = (self.IRQ_TX_DONE | self.IRQ_TIMEOUT).to_bytes(2, "big")
        dio1_mask = self.IRQ_TX_DONE.to_bytes(2, "big")
        self.command(bytes([self.CMD_SET_DIOIRQPARAMS]) + irq_mask + dio1_mask + b"\x00\x00\x00\x00")
        self.clear_irq()

    def transmit(self, payload: bytes, timeout_ms: int = 5000) -> None:
        if not payload or len(payload) > 255:
            raise ValueError("payload length must be 1..255")
        cfg = self.cfg
        self.command(
            bytes(
                [
                    self.CMD_SET_PACKETPARAMS,
                    (cfg.preamble >> 8) & 0xFF,
                    cfg.preamble & 0xFF,
                    self.HEADER_EXPLICIT,
                    len(payload),
                    self.CRC_ON,
                    self.IQ_STANDARD,
                ]
            )
        )
        self.command(bytes([self.CMD_SET_BUFFERBASEADDRESS, 0x00, 0x00]))
        self.command(bytes([self.CMD_WRITE_BUFFER, 0x00]) + payload)
        self.clear_irq()
        self.command(bytes([self.CMD_SET_STANDBY, self.STDBY_XOSC]))
        tx_ticks = max(1, int(timeout_ms * 1000 / 15.625))
        self.command_checked(bytes([self.CMD_SET_TX]) + tx_ticks.to_bytes(3, "big"), post_busy_timeout=2.0)

        deadline = time.time() + (timeout_ms / 1000.0)
        last_irq = 0
        while time.time() < deadline:
            irq = self.read_irq()
            last_irq = irq
            if irq & self.IRQ_TX_DONE:
                self.clear_irq(irq)
                self.command(bytes([self.CMD_SET_STANDBY, self.STDBY_RC]))
                return
            time.sleep(0.005)
        self.clear_irq()
        mode, _, raw = self.get_status()
        raise TimeoutError(
            f"SX1262 TX did not complete (irq=0x{last_irq:04X} mode={self.CHIP_MODE_NAMES.get(mode, mode)} status=0x{raw:02X})"
        )


def open_modem(
    spi_dev: str = "/dev/spidev1.0",
    spi_hz: int = 1_000_000,
    busy_pin: int = 12,
    reset_pin: int = 15,
    cfg: LoRaConfig | None = None,
) -> tuple[SX1262Modem, spidev.SpiDev, GpioBit | None, GpioBit | None]:
    bus, dev = 1, 0
    if spi_dev.startswith("/dev/spidev"):
        parts = spi_dev.replace("/dev/spidev", "").split(".")
        bus, dev = int(parts[0]), int(parts[1])

    spi = spidev.SpiDev()
    spi.open(bus, dev)
    spi.mode = 0
    spi.bits_per_word = 8
    spi.max_speed_hz = spi_hz

    busy_gpio = open_gpio_from_header_pin(busy_pin, "in", f"PIN_{busy_pin}")
    reset_gpio = open_gpio_from_header_pin(reset_pin, "out", f"PIN_{reset_pin}")
    if busy_gpio is None or reset_gpio is None:
        raise RuntimeError(
            f"GPIO not found for BUSY pin {busy_pin} / RESET pin {reset_pin} — run gpioinfo"
        )

    modem = SX1262Modem(spi, busy_gpio, reset_gpio, cfg)
    return modem, spi, busy_gpio, reset_gpio
