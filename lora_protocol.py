"""Shared LoRa packet format: 32-byte plaintext, AES-128-CBC, 48-byte wire blob."""

from __future__ import annotations

import os
import struct
import threading
from typing import Optional

from Crypto.Cipher import AES

# 16-byte shared secret (must match firmware/makerfabs_lora_gun/lora_crypto.h)
LORA_AES_KEY = bytes([
    0x41, 0x78, 0x6F, 0x6E, 0x79, 0x78, 0x42, 0x69,
    0x72, 0x64, 0x52, 0x65, 0x70, 0x65, 0x6C, 0x31,
])

CMD_FIRE = 0x01
CMD_STOP = 0x02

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


def pack_fire_payload(nonce: int, params: dict) -> bytes:
    """Build 32-byte plaintext for FIRE command."""
    values = tuple(int(params[k]) for k in PARAM_KEYS)
    body = struct.pack("<BI9h", CMD_FIRE, nonce, *values)
    if len(body) > PLAINTEXT_LEN:
        raise ValueError("fire payload exceeds 32 bytes")
    return body + bytes(PLAINTEXT_LEN - len(body))


def pack_stop_payload(nonce: int) -> bytes:
    """Build 32-byte plaintext for STOP command."""
    body = struct.pack("<BI9h", CMD_STOP, nonce, *([0] * 9))
    return body + bytes(PLAINTEXT_LEN - len(body))


def encrypt_packet(plaintext32: bytes) -> bytes:
    """AES-128-CBC encrypt; returns IV(16) + ciphertext(32). No PKCS7 (input is block-aligned)."""
    if len(plaintext32) != PLAINTEXT_LEN:
        raise ValueError(f"plaintext must be {PLAINTEXT_LEN} bytes")
    iv = os.urandom(16)
    cipher = AES.new(LORA_AES_KEY, AES.MODE_CBC, iv)
    ciphertext = cipher.encrypt(plaintext32)
    return iv + ciphertext


def build_wire_packet(cmd: int, nonce: int, params: Optional[dict] = None) -> bytes:
    """Pack and encrypt a command into the 48-byte LoRa wire format."""
    if cmd == CMD_FIRE:
        if params is None:
            raise ValueError("FIRE requires params")
        plain = pack_fire_payload(nonce, params)
    elif cmd == CMD_STOP:
        plain = pack_stop_payload(nonce)
    else:
        raise ValueError(f"unknown cmd 0x{cmd:02x}")
    return encrypt_packet(plain)
