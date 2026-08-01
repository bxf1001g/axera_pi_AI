from __future__ import annotations

import struct
import threading
import time
from dataclasses import dataclass
from typing import Optional

from lora_protocol import CMD_HELLO, decrypt_packet, parse_hello, parse_plaintext

DISCOVERY_TTL_SEC = 30


@dataclass
class DiscoveredGun:
    gun_id: str
    gun_hash: int
    rssi: int
    last_seen: float
    bound: bool
    fw_major: int = 0
    fw_minor: int = 0


class LoRaDiscovery:
    """Tracks HELLO beacons from actuator nodes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, DiscoveredGun] = {}

    def note_hello(
        self,
        gun_id: str,
        gun_hash: int,
        *,
        rssi: int = -70,
        bound: bool = False,
        fw_major: int = 0,
        fw_minor: int = 0,
    ) -> None:
        now = time.time()
        with self._lock:
            self._entries[gun_id] = DiscoveredGun(
                gun_id=gun_id,
                gun_hash=gun_hash,
                rssi=rssi,
                last_seen=now,
                bound=bound,
                fw_major=fw_major,
                fw_minor=fw_minor,
            )

    def ingest_wire_packet(self, wire: bytes, rssi: int, id_resolver) -> None:
        """Parse decrypted LoRa RX blob; id_resolver(hash) -> gun_id string."""
        try:
            plain = decrypt_packet(wire)
            parsed = parse_plaintext(plain)
            if parsed.cmd != CMD_HELLO:
                return
            hello = parse_hello(parsed.payload)
            gun_id = id_resolver(hello.gun_hash)
            self.note_hello(
                gun_id,
                hello.gun_hash,
                rssi=rssi,
                bound=hello.bound,
                fw_major=hello.fw_major,
                fw_minor=hello.fw_minor,
            )
        except (ValueError, struct.error):
            pass

    def list_recent(
        self,
        now: Optional[float] = None,
        bound_ids: Optional[set[str]] = None,
    ) -> list[DiscoveredGun]:
        now = now or time.time()
        bound_ids = bound_ids or set()
        with self._lock:
            out = []
            stale = []
            for gun_id, entry in self._entries.items():
                if now - entry.last_seen > DISCOVERY_TTL_SEC:
                    stale.append(gun_id)
                    continue
                if gun_id in bound_ids:
                    continue
                out.append(entry)
            for gun_id in stale:
                del self._entries[gun_id]
            return sorted(out, key=lambda e: -e.rssi)
