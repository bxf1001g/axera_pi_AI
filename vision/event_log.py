from __future__ import annotations

import threading
import time
from collections import deque
from typing import Deque


class EventLog:
    def __init__(self, capacity: int = 100) -> None:
        self._lock = threading.Lock()
        self._events: Deque[str] = deque(maxlen=capacity)

    def add(self, message: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {message}"
        with self._lock:
            self._events.appendleft(line)

    def list_events(self, limit: int = 50) -> list[str]:
        with self._lock:
            return list(self._events)[:limit]
