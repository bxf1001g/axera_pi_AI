"""Field Bench connect helpers — IP preference, mDNS deprioritization, ownership cmd."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
DIAG = ROOT / "radxa" / "diag_tool"
sys.path.insert(0, str(DIAG))

import cubie_ssh  # noqa: E402


class ResolveHostTests(unittest.TestCase):
    def test_ipv4_and_mdns_helpers(self) -> None:
        self.assertTrue(cubie_ssh._is_ipv4("192.168.137.64"))
        self.assertFalse(cubie_ssh._is_ipv4("radxa-cubie-a7s.local"))
        self.assertTrue(cubie_ssh._is_mdns("radxa-cubie-a7s.local"))
        self.assertFalse(cubie_ssh._is_mdns("192.168.137.64"))

    def test_resolve_prefers_usb_ip_over_mdns(self) -> None:
        order: list[str] = []

        def fake_openssh(host: str, port: int = 22, timeout: float = 3.0) -> bool:
            order.append(host)
            return host == cubie_ssh.USB_ETHERNET_IP

        with mock.patch.object(cubie_ssh, "probe_openssh", side_effect=fake_openssh), mock.patch.object(
            cubie_ssh, "probe_ssh", return_value=False
        ), mock.patch.object(cubie_ssh, "probe_http", return_value=False), mock.patch.object(
            cubie_ssh, "discover_link_local_host", return_value=False
        ), mock.patch.object(cubie_ssh, "scan_lan_cubie", return_value=None):
            host = cubie_ssh.resolve_cubie_host("radxa-cubie-a7s.local")
        self.assertEqual(host, "192.168.137.64")
        # USB IP is probed before mDNS; success short-circuits so .local may never run.
        self.assertEqual(order[0], "192.168.137.64")
        self.assertNotIn("radxa-cubie-a7s.local", order[:1])

    def test_typed_ipv4_tried_first(self) -> None:
        order: list[str] = []

        def fake_openssh(host: str, port: int = 22, timeout: float = 3.0) -> bool:
            order.append(host)
            return host == "192.168.1.43"

        with mock.patch.object(cubie_ssh, "probe_openssh", side_effect=fake_openssh), mock.patch.object(
            cubie_ssh, "probe_ssh", return_value=False
        ), mock.patch.object(cubie_ssh, "probe_http", return_value=False), mock.patch.object(
            cubie_ssh, "discover_link_local_host", return_value=False
        ), mock.patch.object(cubie_ssh, "scan_lan_cubie", return_value=None):
            host = cubie_ssh.resolve_cubie_host("192.168.1.43")
        self.assertEqual(host, "192.168.1.43")
        self.assertEqual(order[0], "192.168.1.43")

    def test_timeout_message_prefers_ip(self) -> None:
        msg = cubie_ssh.format_connect_error(TimeoutError("timed out"), "radxa-cubie-a7s.local")
        self.assertIn("192.168.137.64", msg)
        self.assertIn("not .local", msg)

    def test_permission_message(self) -> None:
        msg = cubie_ssh.format_connect_error(OSError(13, "Permission denied"), "192.168.137.64")
        self.assertIn("permission denied", msg.lower())
        self.assertIn("chown", msg)


class UsbScriptTests(unittest.TestCase):
    def test_fix_script_skips_quectel(self) -> None:
        text = (ROOT / "radxa" / "scripts" / "fix_usb_ethernet_ip.sh").read_text(encoding="utf-8")
        self.assertIn("is_quectel_ecm", text)
        self.assertIn("2c7c", text)
        self.assertIn("192.168.43.", text)
        self.assertIn("eth0", text)

    def test_cellular_files_exist(self) -> None:
        for rel in (
            "radxa/scripts/axonyx_cellular.py",
            "radxa/scripts/recover_quectel_ecm.sh",
            "radxa/scripts/axonyx-cellular.service",
            "docs/radxa/CELLULAR_ECM.md",
        ):
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_manifest_factory_baseline(self) -> None:
        import json

        manifest = json.loads((ROOT / "radxa" / "releases" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "1.2.16")
        releases = (ROOT / "docs" / "agents" / "CUBIE_RELEASES.md").read_text(encoding="utf-8")
        self.assertIn("Factory flash baseline", releases)
        self.assertIn("1.2.16", releases)
        self.assertIn("gas-burst", releases.lower())


class CellularModuleTests(unittest.TestCase):
    def test_axonyx_cellular_loads_without_serial(self) -> None:
        path = ROOT / "radxa" / "scripts" / "axonyx_cellular.py"
        spec = importlib.util.spec_from_file_location("axonyx_cellular", path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        # Loading defines helpers; main() requires pyserial.
        spec.loader.exec_module(mod)
        self.assertTrue(callable(mod.hub_reset))
        self.assertTrue(callable(mod.write_state))


if __name__ == "__main__":
    unittest.main()
