from __future__ import annotations

import json
import os
import threading
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

DEFAULT_GUN_PARAMS: dict[str, int] = {
    "pf": 15000,
    "gf": 350,
    "gp": 6,
    "gg": 100,
    "sd": 0,
    "sk": 500,
    "sr": 3,
    "sg": 300,
    "ex": 15000,
    "cd": 5000,
}

MAX_GUNS = 8


@dataclass
class GunRecord:
    id: str
    slot: int
    locked: bool = False
    tested: bool = False
    params: dict[str, int] = field(default_factory=lambda: deepcopy(DEFAULT_GUN_PARAMS))
    gun_hash: Optional[int] = None
    last_seen: float = 0.0
    rssi: int = -999

    def to_api_dict(self, now: float) -> dict[str, Any]:
        last_sec = max(0, int(now - self.last_seen)) if self.last_seen else 999
        return {
            "id": self.id,
            "slot": self.slot,
            "locked": self.locked,
            "tested": self.tested,
            "rssi": self.rssi,
            "last_seen_sec": last_sec,
            "params": dict(self.params),
        }


class GunStore:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "guns.json"
        self._lock = threading.Lock()
        self._guns: dict[str, GunRecord] = {}
        self._hash_registry: dict[int, str] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            for item in raw.get("guns", []):
                g = GunRecord(
                    id=item["id"],
                    slot=int(item["slot"]),
                    locked=bool(item.get("locked", False)),
                    tested=bool(item.get("tested", False)),
                    params={**DEFAULT_GUN_PARAMS, **item.get("params", {})},
                    gun_hash=item.get("gun_hash"),
                    last_seen=float(item.get("last_seen", 0)),
                    rssi=int(item.get("rssi", -999)),
                )
                self._guns[g.id] = g
                if g.gun_hash is not None:
                    self._hash_registry[g.gun_hash] = g.id
            for k, v in raw.get("hash_registry", {}).items():
                self._hash_registry[int(k)] = v
        except (json.JSONDecodeError, KeyError, TypeError):
            pass

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "guns": [
                {
                    "id": g.id,
                    "slot": g.slot,
                    "locked": g.locked,
                    "tested": g.tested,
                    "params": g.params,
                    "gun_hash": g.gun_hash,
                    "last_seen": g.last_seen,
                    "rssi": g.rssi,
                }
                for g in sorted(self._guns.values(), key=lambda x: x.slot)
            ],
            "hash_registry": {str(k): v for k, v in self._hash_registry.items()},
        }
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def register_hash(self, gun_id: str, gun_hash: int) -> None:
        with self._lock:
            self._hash_registry[gun_hash] = gun_id
            if gun_id in self._guns:
                self._guns[gun_id].gun_hash = gun_hash
            self._save()

    def resolve_id(self, gun_hash: int) -> str:
        with self._lock:
            return self._hash_registry.get(gun_hash, f"GN-{gun_hash:08X}")

    def list_bound(self) -> list[GunRecord]:
        with self._lock:
            return sorted(self._guns.values(), key=lambda g: g.slot)

    def get(self, gun_id: str) -> Optional[GunRecord]:
        with self._lock:
            return self._guns.get(gun_id)

    def _next_free_slot_unlocked(self) -> Optional[int]:
        used = {g.slot for g in self._guns.values()}
        for slot in range(MAX_GUNS):
            if slot not in used:
                return slot
        return None

    def next_free_slot(self) -> Optional[int]:
        with self._lock:
            return self._next_free_slot_unlocked()

    def pair(self, gun_id: str, gun_hash: Optional[int] = None) -> GunRecord:
        with self._lock:
            if gun_id in self._guns:
                return self._guns[gun_id]
            slot = self._next_free_slot_unlocked()
            if slot is None:
                raise ValueError("maximum 8 guns per vision node")
            g = GunRecord(id=gun_id, slot=slot, gun_hash=gun_hash)
            self._guns[gun_id] = g
            if gun_hash is not None:
                self._hash_registry[gun_hash] = gun_id
            self._save()
            return g

    def unpair(self, gun_id: str) -> bool:
        with self._lock:
            if gun_id not in self._guns:
                return False
            g = self._guns.pop(gun_id)
            if g.gun_hash is not None and self._hash_registry.get(g.gun_hash) == gun_id:
                del self._hash_registry[g.gun_hash]
            self._save()
            return True

    def update_params(self, gun_id: str, params: dict[str, int]) -> GunRecord:
        with self._lock:
            g = self._guns[gun_id]
            if g.locked:
                raise PermissionError("gun parameters are locked")
            for k, v in params.items():
                if k in DEFAULT_GUN_PARAMS:
                    g.params[k] = int(v)
            self._save()
            return g

    def set_locked(self, gun_id: str, locked: bool) -> GunRecord:
        with self._lock:
            g = self._guns[gun_id]
            g.locked = locked
            self._save()
            return g

    def set_tested(self, gun_id: str, tested: bool = True) -> GunRecord:
        with self._lock:
            g = self._guns[gun_id]
            g.tested = tested
            self._save()
            return g

    def touch_discovery(
        self,
        gun_id: str,
        *,
        rssi: int = -70,
        gun_hash: Optional[int] = None,
    ) -> None:
        import time

        with self._lock:
            now = time.time()
            if gun_hash is not None:
                self._hash_registry[gun_hash] = gun_id
            if gun_id in self._guns:
                g = self._guns[gun_id]
                g.last_seen = now
                g.rssi = rssi
                if gun_hash is not None:
                    g.gun_hash = gun_hash
            self._save()
