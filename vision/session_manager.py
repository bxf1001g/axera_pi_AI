from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Optional


@dataclass
class Session:
    token: str
    operator_name: str
    created_at: float


class SessionManager:
    """Pairing code validation and bearer session tokens."""

    def __init__(self, pairing_code: str) -> None:
        self._pairing_code = pairing_code.strip().upper()
        self._lock = threading.Lock()
        self._sessions: dict[str, Session] = {}
        self._validated = False

    def validate_pairing_code(self, code: str) -> bool:
        ok = code.strip().upper() == self._pairing_code
        if ok:
            with self._lock:
                self._validated = True
        return ok

    def create_session(self, operator_name: str) -> Session:
        with self._lock:
            if not self._validated:
                raise PermissionError("pairing code not validated")
            token = secrets.token_urlsafe(32)
            session = Session(token=token, operator_name=operator_name, created_at=time.time())
            self._sessions[token] = session
            return session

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
