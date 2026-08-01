"""Shared LoRa packet format: 32-byte plaintext, AES-128-CBC, 48-byte wire blob."""

from __future__ import annotations

import json
import os
import struct
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from Crypto.Cipher import AES

# 16-byte shared secret (must match firmware/makerfabs_lora_gun/lora_crypto.h)
LORA_AES_KEY = bytes([
    0x41, 0x78, 0x6F, 0x6E, 0x79, 0x78, 0x42, 0x69,
    0x72, 0x64, 0x52, 0x65, 0x70, 0x65, 0x6C, 0x31,
])

CMD_FIRE = 0x01
CMD_STOP = 0x02
CMD_HELLO = 0x10
CMD_BIND = 0x11
CMD_PARAM = 0x12
CMD_ACK = 0x13

SLOT_BROADCAST = 0xFF

PLAINTEXT_LEN = 32
WIRE_LEN = 48  # IV(16) + ciphertext(32)

# Parameter order: purge, gas, pulses, gas_gap, settle, spark, retries, spark_gap, exhaust
PARAM_KEYS = ("pf", "gf", "gp", "gg", "sd", "sk", "sr", "sg", "ex")


class NonceManager:
    """Thread-safe monotonic nonce counter for anti-replay."""

    def __init__(self) -> None:
        self._value = 0
        self._lock = threading.Lock()

    def next(self) -> int:
        with self._lock:
            self._value += 1
            return self._value


DEFAULT_NONCE_FILE = Path.home() / ".axonyx_lora_nonce.json"


class PersistentNonceManager:
    """Monotonic nonce persisted across thunder_server restarts (gun EEPROM tracks floor)."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or DEFAULT_NONCE_FILE
        self._lock = threading.Lock()
        self._value = self._load()

    def _load(self) -> int:
        if self._path.is_file():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                return max(0, int(data.get("nonce", 0)))
            except (json.JSONDecodeError, OSError, TypeError, ValueError):
                pass
        return 0

    def _save(self, value: int) -> None:
        self._path.write_text(
            json.dumps({"nonce": value}, indent=2) + "\n",
            encoding="utf-8",
        )

    def next(self) -> int:
        with self._lock:
            self._value += 1
            self._save(self._value)
            return self._value

    def peek(self) -> int:
        with self._lock:
            return self._value


def device_id_hash(device_id: str) -> int:
    """CRC32 of device id string (GN- / VN-), unsigned 32-bit."""
    return zlib.crc32(device_id.strip().upper().encode("utf-8")) & 0xFFFFFFFF


def _pad32(body: bytes) -> bytes:
    if len(body) > PLAINTEXT_LEN:
        raise ValueError(f"payload exceeds {PLAINTEXT_LEN} bytes")
    return body + bytes(PLAINTEXT_LEN - len(body))


def _param_values(params: dict) -> tuple[int, ...]:
    return tuple(int(params[k]) for k in PARAM_KEYS)


def pack_fire_payload(nonce: int, params: dict, target_slot: int = SLOT_BROADCAST) -> bytes:
    """Build 32-byte plaintext for FIRE command (v2 with target slot)."""
    values = _param_values(params)
    body = struct.pack("<BI B 9h", CMD_FIRE, nonce, target_slot & 0xFF, *values)
    return _pad32(body)


def pack_stop_payload(nonce: int) -> bytes:
    """Build 32-byte plaintext for STOP command (broadcast)."""
    body = struct.pack("<BI B 9h", CMD_STOP, nonce, SLOT_BROADCAST, *([0] * 9))
    return _pad32(body)


def pack_param_payload(nonce: int, target_slot: int, params: dict) -> bytes:
    values = _param_values(params)
    body = struct.pack("<BI B 9h", CMD_PARAM, nonce, target_slot & 0xFF, *values)
    return _pad32(body)


def pack_bind_payload(
    nonce: int,
    target_slot: int,
    gun_id: str,
    vision_id: str,
) -> bytes:
    gun_h = device_id_hash(gun_id)
    vision_h = device_id_hash(vision_id)
    body = struct.pack(
        "<BI B II",
        CMD_BIND,
        nonce,
        target_slot & 0xFF,
        gun_h,
        vision_h,
    )
    return _pad32(body)


def encrypt_packet(plaintext32: bytes) -> bytes:
    """AES-128-CBC encrypt; returns IV(16) + ciphertext(32)."""
    if len(plaintext32) != PLAINTEXT_LEN:
        raise ValueError(f"plaintext must be {PLAINTEXT_LEN} bytes")
    iv = os.urandom(16)
    cipher = AES.new(LORA_AES_KEY, AES.MODE_CBC, iv)
    ciphertext = cipher.encrypt(plaintext32)
    return iv + ciphertext


def decrypt_packet(wire48: bytes) -> bytes:
    if len(wire48) != WIRE_LEN:
        raise ValueError(f"wire packet must be {WIRE_LEN} bytes")
    iv, ciphertext = wire48[:16], wire48[16:]
    cipher = AES.new(LORA_AES_KEY, AES.MODE_CBC, iv)
    return cipher.decrypt(ciphertext)


@dataclass
class ParsedPacket:
    cmd: int
    nonce: int
    target_slot: int
    payload: bytes


@dataclass
class ParsedHello:
    gun_hash: int
    fw_major: int
    fw_minor: int
    bound: bool
    slot: int


def parse_plaintext(plain32: bytes) -> ParsedPacket:
    if len(plain32) != PLAINTEXT_LEN:
        raise ValueError(f"plaintext must be {PLAINTEXT_LEN} bytes")
    cmd = plain32[0]
    nonce = struct.unpack_from("<I", plain32, 1)[0]
    target_slot = plain32[5]
    payload = plain32[6:24]
    return ParsedPacket(cmd=cmd, nonce=nonce, target_slot=target_slot, payload=payload)


def parse_hello(payload: bytes) -> ParsedHello:
    if len(payload) < 8:
        raise ValueError("HELLO payload too short")
    gun_hash = struct.unpack_from("<I", payload, 0)[0]
    fw_major = payload[4]
    fw_minor = payload[5]
    state = payload[6]
    slot = payload[7]
    return ParsedHello(
        gun_hash=gun_hash,
        fw_major=fw_major,
        fw_minor=fw_minor,
        bound=state == 1,
        slot=slot if slot != SLOT_BROADCAST else -1,
    )


def build_wire_packet(
    cmd: int,
    nonce: int,
    params: Optional[dict] = None,
    *,
    target_slot: int = SLOT_BROADCAST,
    gun_id: Optional[str] = None,
    vision_id: Optional[str] = None,
) -> bytes:
    """Pack and encrypt a command into the 48-byte LoRa wire format."""
    if cmd == CMD_FIRE:
        if params is None:
            raise ValueError("FIRE requires params")
        plain = pack_fire_payload(nonce, params, target_slot)
    elif cmd == CMD_STOP:
        plain = pack_stop_payload(nonce)
    elif cmd == CMD_PARAM:
        if params is None:
            raise ValueError("PARAM requires params")
        plain = pack_param_payload(nonce, target_slot, params)
    elif cmd == CMD_BIND:
        if gun_id is None or vision_id is None:
            raise ValueError("BIND requires gun_id and vision_id")
        plain = pack_bind_payload(nonce, target_slot, gun_id, vision_id)
    else:
        raise ValueError(f"unknown cmd 0x{cmd:02x}")
    return encrypt_packet(plain)


def gun_id_from_hash(gun_hash: int, registry: Optional[dict[int, str]] = None) -> str:
    """Resolve display id from hash; registry maps hash -> GN- id from admin/pairing."""
    if registry and gun_hash in registry:
        return registry[gun_hash]
    return f"GN-{gun_hash & 0xFFFFFFFF:08X}"
