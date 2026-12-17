"""Unit tests for Vision local API (no SPI / hardware)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

# Dev without LoRa hardware
os.environ.setdefault("LORA_MOCK", "1")

from flask import Flask

from vision.bootstrap import register_vision_api
from vision.gun_store import GunStore
from vision.session_manager import SessionManager


class VisionApiTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        self.sent: list[tuple] = []

        def send_lora(cmd, params=None, **kwargs):
            self.sent.append((cmd, params, kwargs))

        app = Flask(__name__)
        register_vision_api(
            app,
            send_lora=send_lora,
            get_armed=lambda: False,
            set_armed=lambda v: None,
            get_detection_snapshot=lambda: {"fps": 10.0, "confirmed_birds": 0, "camera_ok": True},
            get_last_fire_at=lambda: 0.0,
            data_dir=self.data_dir,
        )
        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _pair(self) -> str:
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
        self.assertEqual(r.status_code, 200)
        return r.get_json()["session_token"]

    def test_pair_ticket_is_single_use(self) -> None:
        stolen = self.client.post(
            "/api/pair/complete",
            json={"vision_id": "VN-A3F29C10", "operator_name": "Other"},
        )
        self.assertEqual(stolen.status_code, 403)
        r = self.client.post(
            "/api/pair/validate",
            json={"vision_id": "VN-A3F29C10", "pairing_code": "TXE1-7K2M"},
        )
        ticket = r.get_json()["pair_ticket"]
        first = self.client.post(
            "/api/pair/complete",
            json={
                "vision_id": "VN-A3F29C10",
                "operator_name": "Test",
                "pair_ticket": ticket,
            },
        )
        self.assertEqual(first.status_code, 200)
        second = self.client.post(
            "/api/pair/complete",
            json={
                "vision_id": "VN-A3F29C10",
                "operator_name": "Other",
                "pair_ticket": ticket,
            },
        )
        self.assertEqual(second.status_code, 403)

    def test_pair_and_status(self) -> None:
        token = self._pair()
        r = self.client.get(
            "/api/status",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertIn("armed", body)
        self.assertIn("network", body)

    def test_simulate_hello_and_pair_gun(self) -> None:
        token = self._pair()
        r = self.client.post(
            "/api/dev/simulate-hello?dev=1",
            json={"gun_id": "GN-0042B1A2", "rssi": -60},
        )
        self.assertEqual(r.status_code, 200)
        r = self.client.get(
            "/api/guns/discovered",
            headers={"Authorization": f"Bearer {token}"},
        )
        guns = r.get_json()["guns"]
        self.assertEqual(len(guns), 1)
        self.assertEqual(guns[0]["id"], "GN-0042B1A2")
        r = self.client.post(
            "/api/guns/pair",
            headers={"Authorization": f"Bearer {token}"},
            json={"gun_id": "GN-0042B1A2"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["slot"], 0)
        self.assertTrue(self.sent)
        r = self.client.post(
            "/api/guns/GN-0042B1A2/test-fire",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(r.status_code, 200)


class LoRaProtocolV2Test(unittest.TestCase):
    def test_fire_packet_has_slot(self) -> None:
        from lora_protocol import CMD_FIRE, decrypt_packet, pack_fire_payload, SLOT_BROADCAST

        plain = pack_fire_payload(1, {"pf": 100, "gf": 200, "gp": 3, "gg": 100, "sd": 0, "sk": 500, "sr": 1, "sg": 100, "ex": 1000}, 2)
        self.assertEqual(plain[0], CMD_FIRE)
        self.assertEqual(plain[5], 2)
        from lora_protocol import encrypt_packet

        wire = encrypt_packet(plain)
        back = decrypt_packet(wire)
        self.assertEqual(back[5], 2)


class GunStoreTest(unittest.TestCase):
    def test_persist_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = GunStore(Path(tmp))
            store.pair("GN-0001")
            store2 = GunStore(Path(tmp))
            self.assertIsNotNone(store2.get("GN-0001"))


if __name__ == "__main__":
    unittest.main()
