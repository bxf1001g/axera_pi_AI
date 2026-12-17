"""Unit tests for farm-WiFi (STA) provisioning — no nmcli / hardware.

All nmcli/subprocess access in vision.network_status is mocked; AXONYX_DATA_DIR
is pointed at a tmp dir so ~/.axonyx is never touched.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("LORA_MOCK", "1")

import vision.network_status as ns
from vision.network_status import (
    WifiAlreadyConnecting,
    WifiError,
    WifiScanBlocked,
)

try:
    import flask  # noqa: F401

    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False


class WifiScanTest(unittest.TestCase):
    def test_parse_dedupes_sorts_and_flags_security(self) -> None:
        out = "\n".join(
            [
                "FarmWiFi:62:WPA2",
                ":90:WPA2",
                "FarmWiFi:81:WPA2",
                "OpenPond:40:--",
                "Broken",
            ]
        )
        nets = ns._parse_scan_output(out)
        self.assertEqual([n["ssid"] for n in nets], ["FarmWiFi", "OpenPond"])
        self.assertEqual(nets[0]["signal"], 81)
        self.assertTrue(nets[0]["secure"])
        self.assertFalse(nets[1]["secure"])
        self.assertIn("rssi", nets[0])

    def test_scan_without_nmcli_raises(self) -> None:
        with mock.patch.object(ns, "_nmcli_present", return_value=False):
            with self.assertRaises(WifiError):
                ns.wifi_scan()

    def test_scan_blocked_by_ap_offers_manual_entry(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict(os.environ, {"AXONYX_DATA_DIR": tmp}),
            mock.patch.object(ns, "_nmcli_present", return_value=True),
            mock.patch.object(ns, "wifi_iface", return_value="wlan0"),
            mock.patch.object(
                ns, "_nm", return_value=(1, "", "Scanning not allowed in AP mode")
            ),
        ):
            with self.assertRaises(WifiScanBlocked):
                ns.wifi_scan()

    def test_scan_hides_cubie_own_ap(self) -> None:
        out = "axonyx:90:WPA2\nFarmWiFi:60:WPA2\n"
        with (
            mock.patch.dict(os.environ, {"AXONYX_AP_SSID": "axonyx"}),
            mock.patch.object(ns, "_nmcli_present", return_value=True),
            mock.patch.object(ns, "wifi_iface", return_value="wlan0"),
            mock.patch.object(ns, "_nm", return_value=(0, out, "")),
            mock.patch.object(ns, "_write_scan_cache") as cache,
        ):
            nets = ns.wifi_scan()
        self.assertEqual([n["ssid"] for n in nets], ["FarmWiFi"])
        cache.assert_called_once_with(nets)

    def test_scan_blocked_falls_back_to_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "wifi_scan.json").write_text(
                json.dumps(
                    {
                        "updated_at": 1e12,
                        "networks": [{"ssid": "FarmWiFi", "signal": 70}],
                    }
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.dict(os.environ, {"AXONYX_DATA_DIR": tmp}),
                mock.patch.object(ns, "_nmcli_present", return_value=True),
                mock.patch.object(ns, "wifi_iface", return_value="wlan0"),
                mock.patch.object(
                    ns, "_nm", return_value=(1, "", "Device or resource busy")
                ),
                mock.patch.object(ns, "time") as mock_time,
            ):
                mock_time.time.return_value = 1e12
                nets = ns.wifi_scan()
        self.assertEqual(nets[0]["ssid"], "FarmWiFi")


class WifiConnectValidationTest(unittest.TestCase):
    def test_rejects_bad_ssid_and_short_password(self) -> None:
        with self.assertRaises(WifiError):
            ns._validate_sta_credentials("", "longpassword1")
        with self.assertRaises(WifiError):
            ns._validate_sta_credentials("FarmWiFi", "short")

    def test_rejects_when_join_in_flight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "wifi_sta.json").write_text(
                json.dumps(
                    {
                        "state": "connecting",
                        "ssid": "FarmWiFi",
                        "updated_at": 1e12,
                    }
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.dict(os.environ, {"AXONYX_DATA_DIR": tmp}),
                mock.patch.object(ns, "_nmcli_present", return_value=True),
                mock.patch.object(ns.time, "time", return_value=1e12 + 5),
            ):
                with self.assertRaises(WifiAlreadyConnecting):
                    ns.wifi_connect_start("Other", "longpassword1")

    def test_accepts_and_spawns_join_without_psk_in_status(self) -> None:
        seen: dict = {}

        def fake_worker(ssid: str, delay: float) -> None:
            seen["ssid"] = ssid
            seen["delay"] = delay
            ns._write_sta_status({"state": "connected", "ssid": ssid, "ip": "192.168.1.42"})

        class FakeThread:
            def __init__(self, target=None, args=(), **kwargs) -> None:
                self._target = target
                self._args = args

            def start(self) -> None:
                self._target(*self._args)

            def is_alive(self) -> bool:
                return False

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.dict(os.environ, {"AXONYX_DATA_DIR": tmp}),
                mock.patch.object(ns, "_nmcli_present", return_value=True),
                mock.patch.object(ns, "_ensure_sta_profile", return_value=None),
                mock.patch.object(ns, "_join_worker", side_effect=fake_worker),
                mock.patch.object(ns.threading, "Thread", FakeThread),
            ):
                res = ns.wifi_connect_start("FarmWiFi", "s3cr3t-pass", join_delay_s=2.0)
            self.assertTrue(res["accepted"])
            self.assertEqual(seen["ssid"], "FarmWiFi")
            raw = Path(tmp, "wifi_sta.json").read_text(encoding="utf-8")
            self.assertNotIn("s3cr3t-pass", raw)

    def test_sta_profile_failure_redacts_psk(self) -> None:
        with (
            mock.patch.object(ns, "wifi_iface", return_value="wlan0"),
            mock.patch.object(
                ns, "_nm", return_value=(1, "", "psk s3cr3t-pass rejected")
            ),
        ):
            with self.assertRaises(WifiError) as ctx:
                ns._ensure_sta_profile("FarmWiFi", "s3cr3t-pass")
        self.assertNotIn("s3cr3t-pass", str(ctx.exception))


class WifiJoinHintsTest(unittest.TestCase):
    def test_maps_common_nm_failures(self) -> None:
        self.assertIn("not found", ns._join_hint("No network with SSID 'x' found"))
        self.assertIn("password", ns._join_hint("Secrets were required but not provided"))
        self.assertIn("timed out", ns._join_hint("Connection timed out"))


class WifiStatusTest(unittest.TestCase):
    def test_live_sta_lease_wins_over_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.dict(os.environ, {"AXONYX_DATA_DIR": tmp}),
                mock.patch.object(
                    ns, "_ipv4_by_iface", return_value={"wlan0": "192.168.1.42"}
                ),
                mock.patch.object(ns, "_sta_ssid", return_value="FarmWiFi"),
                mock.patch.object(ns, "_ap_active", return_value=False),
            ):
                st = ns.wifi_status()
        self.assertEqual(st["state"], "connected")
        self.assertEqual(st["ip"], "192.168.1.42")
        self.assertFalse(st["ap_active"])

    def test_network_status_has_sta_additive_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.dict(os.environ, {"AXONYX_DATA_DIR": tmp}),
                mock.patch.object(ns, "_ipv4_by_iface", return_value={}),
            ):
                net = ns.get_network_status()
        for key in (
            "sta_connected",
            "sta_ssid",
            "sta_ip",
            "sta_state",
            "sta_error",
            "ap_ssid",
            "ap_active",
            "ap_ip",
        ):
            self.assertIn(key, net)


@unittest.skipUnless(HAS_FLASK, "flask not installed on this host")
class WifiApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"AXONYX_DATA_DIR": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

        from flask import Flask

        from vision.bootstrap import register_vision_api

        app = Flask(__name__)
        register_vision_api(
            app,
            send_lora=lambda *a, **k: None,
            get_armed=lambda: False,
            set_armed=lambda v: None,
            get_detection_snapshot=lambda: {"fps": 1.0, "confirmed_birds": 0, "camera_ok": True},
            get_last_fire_at=lambda: 0.0,
            data_dir=Path(self.tmp.name),
        )
        app.config["TESTING"] = True
        self.client = app.test_client()
        r = self.client.post(
            "/api/pair/validate",
            json={"vision_id": "VN-A3F29C10", "pairing_code": "TXE1-7K2M"},
        )
        self.assertEqual(r.status_code, 200)
        ticket = r.get_json()["pair_ticket"]
        r = self.client.post(
            "/api/pair/complete",
            json={
                "vision_id": "VN-A3F29C10",
                "operator_name": "Test",
                "pair_ticket": ticket,
            },
        )
        self.token = r.get_json()["session_token"]

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def test_scan_returns_networks(self) -> None:
        import vision.api as api_mod

        nets = [{"ssid": "FarmWiFi", "signal": 80, "rssi": -44, "secure": True}]
        with mock.patch.object(api_mod, "wifi_scan", return_value=nets):
            r = self.client.get("/api/wifi/scan", headers=self._auth())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["networks"], nets)

    def test_scan_blocked_is_503_with_manual_entry(self) -> None:
        import vision.api as api_mod

        with mock.patch.object(
            api_mod, "wifi_scan", side_effect=WifiScanBlocked("AP mode")
        ):
            r = self.client.get("/api/wifi/scan", headers=self._auth())
        self.assertEqual(r.status_code, 503)
        self.assertTrue(r.get_json()["manual_entry"])

    def test_connect_validates_then_accepts_202(self) -> None:
        r = self.client.post(
            "/api/wifi/connect", headers=self._auth(), json={"ssid": "", "password": ""}
        )
        self.assertEqual(r.status_code, 400)

        import vision.api as api_mod

        with mock.patch.object(
            api_mod,
            "wifi_connect_start",
            return_value={"accepted": True, "state": "connecting", "ssid": "FarmWiFi"},
        ):
            r = self.client.post(
                "/api/wifi/connect",
                headers=self._auth(),
                json={"ssid": "FarmWiFi", "password": "longpassword1"},
            )
        self.assertEqual(r.status_code, 202)
        self.assertTrue(r.get_json()["accepted"])

    def test_connect_conflict_is_409(self) -> None:
        import vision.api as api_mod

        with mock.patch.object(
            api_mod, "wifi_connect_start", side_effect=WifiAlreadyConnecting("busy")
        ):
            r = self.client.post(
                "/api/wifi/connect",
                headers=self._auth(),
                json={"ssid": "FarmWiFi", "password": "longpassword1"},
            )
        self.assertEqual(r.status_code, 409)

    def test_status_includes_hostname(self) -> None:
        import vision.api as api_mod

        with mock.patch.object(
            api_mod,
            "wifi_status",
            return_value={"state": "connected", "ssid": "FarmWiFi", "ip": "192.168.1.42"},
        ):
            r = self.client.get("/api/wifi/status", headers=self._auth())
        body = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(body["hostname"], "VN-A3F29C10.local")

    def test_forget_restores_ap(self) -> None:
        import vision.api as api_mod

        with mock.patch.object(api_mod, "wifi_forget", return_value={"ap_restored": True}):
            r = self.client.delete("/api/wifi/sta", headers=self._auth())
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["ap_restored"])

    def test_wifi_routes_require_auth(self) -> None:
        self.assertEqual(self.client.get("/api/wifi/scan").status_code, 401)
        self.assertEqual(self.client.get("/api/wifi/status").status_code, 401)
        self.assertEqual(
            self.client.post("/api/wifi/connect", json={}).status_code, 401
        )
        self.assertEqual(self.client.delete("/api/wifi/sta").status_code, 401)


if __name__ == "__main__":
    unittest.main()
