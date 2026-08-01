from __future__ import annotations

import os
from typing import Any


def get_network_status() -> dict[str, Any]:
    """Farm WiFi status. STA fields populated when network manager is wired (phase 1b)."""
    return {
        "sta_connected": False,
        "sta_ssid": None,
        "sta_ip": None,
        "ap_ssid": os.environ.get("AXONYX_AP_SSID", "axonyx"),
    }


def wifi_scan_stub() -> list[dict[str, Any]]:
    return []


def wifi_connect_stub(ssid: str, password: str) -> dict[str, str]:
    raise NotImplementedError("Farm WiFi join not implemented on this build — use axonyx hotspot")


def wifi_forget_stub() -> None:
    pass
