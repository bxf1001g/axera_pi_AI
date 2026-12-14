"""Pond5 selection and the small-bird fire switch."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "radxa" / "scripts"))
sys.path.insert(0, str(REPO / "radxa"))
sys.path.insert(0, str(REPO))

from cloud.billing.lease_store import LeaseStore
from cloud.billing.ota_store import OtaStore
import cloud.billing.server as billing_server
import npu_model_switch
from bird_tracker import is_target_label
import vision.camera_sweep as camera_sweep


POND5 = "/home/radxa/npu_models/bird_yolov8s_5p5_1280x736_split_pcq_a733.nb"
UNIT = """[Service]
ExecStart=/usr/bin/python3 /home/radxa/radxa/thunder_server.py \\
  --backend=npu \\
  --weights=/home/radxa/npu_models/bird_yolov8s_5p3_1920x1088_split_pcq_a733.nb
[Install]
WantedBy=multi-user.target
"""


class Pond5SwitchTests(unittest.TestCase):
    def test_manifest_names_pond5_and_rejects_a_path(self) -> None:
        spec = npu_model_switch.parse_npu_model(
            {
                "npu_model": {
                    "id": "pond5-1280",
                    "file": "bird_yolov8s_5p5_1280x736_split_pcq_a733.nb",
                    "sha256": "c4b9f5519c359663f12570c1797dc85e5a2a474751775ce6978b59f0a911f1bb",
                }
            }
        )
        self.assertEqual(spec["id"], "pond5-1280")
        self.assertIsNone(npu_model_switch.parse_npu_model({"version": "1.2.5"}))
        with self.assertRaises(RuntimeError):
            npu_model_switch.parse_npu_model(
                {"npu_model": {"id": "pond5-1280", "file": "../sealed.nb", "sha256": "a" * 64}}
            )

    def test_weights_line_replaces_the_1920_selection(self) -> None:
        text = npu_model_switch.rewrite_thunder_weights(UNIT, POND5)
        self.assertIn(f"--weights={POND5}", text)
        self.assertNotIn("1920x1088", text)
        self.assertIn("[Install]", text)
        appended = npu_model_switch.rewrite_thunder_weights(
            UNIT.replace(" \\\n  --weights=/home/radxa/npu_models/bird_yolov8s_5p3_1920x1088_split_pcq_a733.nb", ""),
            POND5,
        )
        self.assertIn(f"--weights={POND5}", appended)
        self.assertIn("[Install]", appended)

    def test_field_config_switches_to_pond5_and_can_restore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "field_config.json"
            path.write_text(
                json.dumps(
                    {
                        "npu_model": "pond3-1920",
                        "npu_weights": "/home/radxa/npu_models/bird_yolov8s_5p3_1920x1088_split_pcq_a733.nb",
                        "camera_source": "hikvision",
                    }
                ),
                encoding="utf-8",
            )
            prev = npu_model_switch.point_field_config(path, "pond5-1280", POND5)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["npu_model"], "pond5-1280")
            self.assertEqual(data["npu_weights"], POND5)
            self.assertEqual(data["camera_source"], "hikvision")
            self.assertEqual(prev["npu_model"], "pond3-1920")
            npu_model_switch.restore_field_config(path, prev)
            restored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(restored["npu_model"], "pond3-1920")
            missing = Path(tmp) / "absent.json"
            self.assertEqual(npu_model_switch.point_field_config(missing, "pond5-1280", POND5), {})
            self.assertFalse(missing.exists())

    def test_model_file_must_match_the_signed_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "part"
            src.write_bytes(b"x" * npu_model_switch.MIN_MODEL_BYTES)
            digest = hashlib.sha256(src.read_bytes()).hexdigest()
            dest = npu_model_switch.install_checked_model(
                src, Path(tmp) / "npu_models", "bird_yolov8s_5p5_1280x736_split_pcq_a733.nb", digest
            )
            self.assertEqual(dest.name, "bird_yolov8s_5p5_1280x736_split_pcq_a733.nb")
            self.assertTrue(npu_model_switch.model_file_matches(dest, digest))
            self.assertFalse(npu_model_switch.model_file_matches(dest, "a" * 64))
            with self.assertRaises(RuntimeError):
                npu_model_switch.install_checked_model(src, Path(tmp) / "out", "bird.nb", "a" * 64)

    def test_small_bird_class_is_not_a_target_until_the_switch_is_on(self) -> None:
        self.assertTrue(is_target_label("bird", "bird"))
        self.assertFalse(is_target_label("unwanted_birds", "bird"))
        self.assertFalse(is_target_label("bird", "unwanted_birds"))
        labels = {"bird", "unwanted_birds"}
        self.assertTrue(is_target_label("unwanted_birds", labels))
        self.assertFalse(is_target_label("crows", labels))

    def test_switch_defaults_off_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "sweep.json"
            with mock.patch.object(camera_sweep, "_CONFIG", cfg):
                sweep = camera_sweep.CameraSweep()
                self.assertFalse(sweep.small_birds_enabled())
                self.assertEqual(sweep.small_birds_sensitivity(), "medium")
                self.assertEqual(sweep.small_birds_cooldown_sec(), 5 * 60)
                snap = sweep.configure(20, False, False)
                self.assertFalse(snap["target_small_birds"])
                self.assertEqual(snap["small_birds_sensitivity"], "medium")
                self.assertTrue(snap["motion_track"])
                self.assertTrue(sweep.motion_enabled(False))
                snap = sweep.configure(20, True, True)
                self.assertTrue(snap["target_small_birds"])
                again = camera_sweep.CameraSweep()
                self.assertTrue(again.small_birds_enabled())
                kept = again.configure(10, None, None)
                self.assertTrue(kept["target_small_birds"])
                self.assertEqual(kept["dwell_sec"], 10)
                self.assertEqual(kept["small_birds_sensitivity"], "medium")

    def test_small_birds_sensitivity_levels_and_persist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "sweep.json"
            with mock.patch.object(camera_sweep, "_CONFIG", cfg):
                sweep = camera_sweep.CameraSweep()
                low = sweep.configure(20, True, True, "low")
                self.assertEqual(low["small_birds_sensitivity"], "low")
                self.assertEqual(sweep.small_birds_cooldown_sec(), 10 * 60)
                high = sweep.configure(20, None, None, "high")
                self.assertEqual(high["small_birds_sensitivity"], "high")
                self.assertEqual(sweep.small_birds_cooldown_sec(), 2 * 60)
                again = camera_sweep.CameraSweep()
                self.assertEqual(again.small_birds_sensitivity(), "high")
                self.assertEqual(again.small_birds_cooldown_sec(), 2 * 60)
                kept = again.configure(20, None, None, None)
                self.assertEqual(kept["small_birds_sensitivity"], "high")
                with self.assertRaises(ValueError):
                    again.configure(20, None, None, "extreme")

    def test_billing_serves_the_registered_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = OtaStore(root / "ota")
            blob = b"pond5-network"
            path = store.model_path("pond5-1280")
            path.parent.mkdir(parents=True)
            path.write_bytes(blob)
            digest = hashlib.sha256(blob).hexdigest()
            with mock.patch.dict(os.environ, {"LEASE_ADMIN_TOKEN": "tok"}, clear=False), mock.patch.object(
                billing_server, "TOKEN", "tok"
            ):
                app = billing_server.LeaseApp(LeaseStore(root / "leases.json"), ota_store=store)
                st, raw = app.handle(
                    "POST",
                    "/ota/models",
                    json.dumps({"id": "pond5-1280", "sha256": digest}).encode(),
                    auth="",
                    client_ip="127.0.0.1",
                )
                self.assertEqual(st, 401)
                st, raw = app.handle(
                    "POST",
                    "/ota/models",
                    json.dumps({"id": "pond5-1280", "sha256": digest}).encode(),
                    auth="Bearer tok",
                    client_ip="127.0.0.1",
                )
                self.assertEqual(st, 201, raw.decode())
                st, body = app.handle(
                    "GET", "/ota/device/model/pond5-1280", b"", auth="", client_ip="127.0.0.1"
                )
                self.assertEqual(st, 200)
                self.assertEqual(body, blob)


if __name__ == "__main__":
    unittest.main()
