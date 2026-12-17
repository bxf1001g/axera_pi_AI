from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Optional

VALIDATION_TTL_SEC = 60.0


@dataclass
class Session:
    token: str
    operator_name: str
    created_at: float


class SessionManager:
    """Pairing code validation and bearer session tokens.

    ``validate_pairing_code`` returns a one-time ticket. ``create_session``
    accepts only that ticket, so another host on the LAN cannot mint a
    session just because someone else proved the code.
    """

    def __init__(self, pairing_code: str) -> None:
        self._pairing_code = pairing_code.strip().upper()
        self._lock = threading.Lock()
        self._sessions: dict[str, Session] = {}
        self._tickets: dict[str, float] = {}

    def validate_pairing_code(self, code: str) -> Optional[str]:
        candidate = str(code or "").strip().upper()
        ok = bool(self._pairing_code) and hmac.compare_digest(candidate, self._pairing_code)
        if not ok:
            return None
        ticket = secrets.token_urlsafe(32)
        with self._lock:
            now = time.monotonic()
            self._drop_expired_tickets(now)
            self._tickets[ticket] = now
        return ticket

    def create_session(self, operator_name: str, ticket: str) -> Session:
        with self._lock:
            now = time.monotonic()
            self._drop_expired_tickets(now)
            issued = self._tickets.pop(str(ticket or "").strip(), None)
            if issued is None:
                raise PermissionError("pairing code not validated")
            token = secrets.token_urlsafe(32)
            session = Session(token=token, operator_name=operator_name, created_at=time.time())
            self._sessions[token] = session
            return session

    def _drop_expired_tickets(self, now: float) -> None:
        stale = [key for key, issued in self._tickets.items() if (now - issued) > VALIDATION_TTL_SEC]
        for key in stale:
            self._tickets.pop(key, None)

    def is_valid_token(self, token: str) -> bool:
        with self._lock:
            return token in self._sessions

    def require_token(self, auth_header: Optional[str]) -> Optional[str]:
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        token = auth_header[7:].strip()
        if self.is_valid_token(token):
            return token
        return None
