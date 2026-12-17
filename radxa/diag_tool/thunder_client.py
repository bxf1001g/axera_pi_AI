"""HTTP client for Axonyx Thunder vision API (docs/VISION_API.md)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from camera_config import DEFAULT_CUBIE_HOST

DEFAULT_HOST = DEFAULT_CUBIE_HOST
DEFAULT_PORT = 8080
DEFAULT_PAIRING_CODE = "TXE1-7K2M"
DEFAULT_OPERATOR = "FieldTest"
SESSION_FILE = Path.home() / ".axonyx_thunder_diag.json"


class ThunderClient:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
        self.host = host.strip()
        self.port = port
        self.session_token: str | None = None
        self.vision_id: str | None = None
        self.pairing_code: str = DEFAULT_PAIRING_CODE

    def _load_prefs_file(self) -> dict[str, Any]:
        if not SESSION_FILE.is_file():
            return {}
        try:
            data = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}

    def _write_prefs_file(self, updates: dict[str, Any]) -> None:
        data = self._load_prefs_file()
        data.update(updates)
        SESSION_FILE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def stream_url(self, cam: int = 1) -> str:
        return f"{self.base_url}/stream?cam={cam}"

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        auth: bool = True,
        timeout: float = 15,
        retry_auth: bool = True,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if auth and self.session_token:
            headers["Authorization"] = f"Bearer {self.session_token}"
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                if not raw:
                    return {}
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {"data": parsed}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                err = json.loads(detail).get("error", detail)
            except json.JSONDecodeError:
                err = detail or exc.reason
            if exc.code == 401 and auth and retry_auth and self.vision_id:
                self.session_token = None
                self.pair(self.vision_id, self.pairing_code)
                return self._request(
                    method, path, body, auth=auth, timeout=timeout, retry_auth=False
                )
            raise RuntimeError(f"HTTP {exc.code}: {err}") from exc
        except urllib.error.URLError as exc:
            reason = str(exc.reason or exc)
            low = reason.lower()
            if "timed out" in low:
                raise RuntimeError(
                    f"HTTP timed out reaching {self.host}:{self.port}.\n\n"
                    "thunder_server may still be starting (CSI + NPU can take ~2 min).\n"
                    "Wait, then click Connect again — or check auto-start SSH settings."
                ) from exc
            if "10061" in reason or "refused" in low:
                raise RuntimeError(
                    f"Cannot reach {self.host}:{self.port} — is thunder_server.py running on the Cubie?"
                ) from exc
            raise RuntimeError(reason) from exc

    def ping(self, timeout: float = 5) -> bool:
        try:
            self.status() if self.session_token else self.device_info(auth=False)
            return True
        except RuntimeError:
            return False

    def device_info(self, *, auth: bool = False) -> dict[str, Any]:
        return self._request("GET", "/api/device", auth=auth)

    def pair(self, vision_id: str, pairing_code: str, operator: str = DEFAULT_OPERATOR) -> None:
        self.vision_id = vision_id.upper()
        validated = self._request(
            "POST",
            "/api/pair/validate",
            {"vision_id": self.vision_id, "pairing_code": pairing_code.strip().upper()},
            auth=False,
        )
        res = self._request(
            "POST",
            "/api/pair/complete",
            {
                "vision_id": self.vision_id,
                "operator_name": operator,
                "pair_ticket": str(validated.get("pair_ticket") or ""),
            },
            auth=False,
        )
        token = res.get("session_token")
        if not token:
            raise RuntimeError("pairing did not return session_token")
        self.session_token = str(token)
        self._save_session()

    def connect(self, pairing_code: str = DEFAULT_PAIRING_CODE, *, force_pair: bool = False) -> dict[str, Any]:
        self.pairing_code = pairing_code.strip().upper()
        info = self.device_info(auth=False)
        vid = str(info.get("vision_id", ""))
        if not vid:
            raise RuntimeError("Cubie did not return vision_id")
        self.vision_id = vid

        if not force_pair and self._load_session(vid):
            if self.ping():
                return info
            self.session_token = None

        self.pair(vid, self.pairing_code)
        return info

    def _save_session(self) -> None:
        if not self.session_token or not self.vision_id:
            return
        self._write_prefs_file(
            {
                "host": self.host,
                "port": self.port,
                "vision_id": self.vision_id,
                "session_token": self.session_token,
            }
        )

    def _load_session(self, vision_id: str) -> bool:
        data = self._load_prefs_file()
        if data.get("host") != self.host or data.get("vision_id") != vision_id:
            return False
        token = data.get("session_token")
        if not token:
            return False
        self.session_token = str(token)
        return True

    def status(self) -> dict[str, Any]:
        return self._request("GET", "/api/status")

    def list_guns(self) -> list[dict[str, Any]]:
        res = self._request("GET", "/api/guns")
        return list(res.get("guns") or [])

    def discovered_guns(self) -> list[dict[str, Any]]:
        res = self._request("GET", "/api/guns/discovered")
        return list(res.get("guns") or [])

    def pair_gun(self, gun_id: str) -> dict[str, Any]:
        return self._request("POST", "/api/guns/pair", {"gun_id": gun_id.upper()})

    def save_gun_params(self, gun_id: str, params: dict[str, int]) -> dict[str, Any]:
        return self._request("POST", f"/api/guns/{gun_id.upper()}/params", params)

    def test_fire(self, gun_id: str) -> str:
        res = self._request("POST", f"/api/guns/{gun_id.upper()}/test-fire")
        return str(res.get("message", "OK"))

    def set_armed(self, armed: bool) -> None:
        self._request("POST", "/api/arm", {"v": armed})

    def stop(self) -> None:
        self._request("POST", "/api/stop")

    def events(self, limit: int = 80) -> list[str]:
        res = self._request("GET", f"/api/events?limit={limit}")
        raw = res.get("events") or []
        lines: list[str] = []
        for ev in raw:
            lines.append(str(ev))
        return lines


def probe_host(host: str, port: int = DEFAULT_PORT) -> bool:
    try:
        ThunderClient(host, port).device_info(auth=False)
        return True
    except RuntimeError:
        return False
