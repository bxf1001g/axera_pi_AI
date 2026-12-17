"""Phone billing routes require a Firebase user. Cubie lease pull stays open."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cloud.billing.lease_store import LeaseStore
from cloud.billing.phone_auth import device_owned_by
import cloud.billing.server as billing_server


UID = "022d3fcf-d9e7-4c42-b9fb-3731467a03ce"
FIREBASE_UID = "firebase-user-1"
CODE = "59Z8-8EBX"


class PhoneBillingAuthTests(unittest.TestCase):
    def test_placeholder_customer_is_not_ownership(self) -> None:
        self.assertFalse(
            device_owned_by(
                uid=FIREBASE_UID,
                pairing_code="",
                lease={"customer_uid": "ops-app", "vision_id": "VN-34DCEAE0"},
                registry_code=CODE,
                vision_id="VN-34DCEAE0",
            )
        )
        self.assertTrue(
            device_owned_by(
                uid=FIREBASE_UID,
                pairing_code=CODE,
                lease={"customer_uid": "ops-app", "vision_id": "VN-34DCEAE0"},
                registry_code=CODE,
                vision_id="VN-34DCEAE0",
            )
        )
        self.assertFalse(
            device_owned_by(
                uid="someone-else",
                pairing_code=CODE,
                lease={"customer_uid": FIREBASE_UID, "vision_id": "VN-34DCEAE0"},
                registry_code=CODE,
                vision_id="VN-34DCEAE0",
            )
        )

    def test_create_order_rejects_missing_token_before_razorpay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = billing_server.LeaseApp(LeaseStore(Path(tmp) / "leases.json"))
            status, raw = app.handle(
                "POST",
                "/billing/create-order",
                json.dumps(
                    {
                        "device_uid": UID,
                        "vision_id": "VN-34DCEAE0",
                        "customer_uid": "ops-app",
                        "months": 3,
                    }
                ).encode(),
                auth="",
                client_ip="203.0.113.10",
            )
            self.assertEqual(status, 401)
            body = json.loads(raw.decode())
            self.assertEqual(body["error"], "unauthorized")

    def test_cubie_lease_pull_has_no_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LeaseStore(Path(tmp) / "leases.json")
            store.create(
                device_uid=UID,
                vision_id="VN-34DCEAE0",
                customer_uid=FIREBASE_UID,
                customer_name="Buyer",
                customer_city="Vijayawada",
                months=3,
            )
            app = billing_server.LeaseApp(store)
            status, raw = app.handle(
                "GET",
                f"/billing/lease/{UID}",
                b"",
                auth="",
                client_ip="198.51.100.8",
            )
            self.assertEqual(status, 200)
            body = json.loads(raw.decode())
            self.assertTrue(body["enrolled"])
            cubie = body["lease"]["cubie"]
            self.assertEqual(cubie["device_uid"], UID)
            self.assertIn("paid_until", cubie)
            self.assertNotIn("receipts", body["lease"])
            self.assertNotIn("receipts", cubie)
            self.assertNotIn("customer_name", json.dumps(body))
            self.assertNotIn("invoice_url", json.dumps(body))

    def test_phone_lease_requires_ownership(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = root / "devices.json"
            reg.write_text(
                json.dumps(
                    {
                        "devices": [
                            {
                                "vision_id": "VN-34DCEAE0",
                                "device_uid": UID,
                                "pairing_code": CODE,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            store = LeaseStore(root / "leases.json")
            store.create(
                device_uid=UID,
                vision_id="VN-34DCEAE0",
                customer_uid="ops-app",
                months=1,
            )
            app = billing_server.LeaseApp(store)

            def fake_user(token: str) -> dict:
                if token != "good-token":
                    raise ValueError("unauthorized")
                return {
                    "user_id": FIREBASE_UID,
                    "email": "farmer@example.com",
                    "email_verified": True,
                }

            with mock.patch.dict(os.environ, {"DEVICE_REGISTRY": str(reg)}), mock.patch(
                "cloud.billing.admin_auth.verify_firebase_user_token", fake_user
            ):
                denied, raw = app.handle(
                    "GET",
                    f"/billing/lease/{UID}",
                    b"",
                    auth="Bearer good-token",
                    client_ip="203.0.113.11",
                )
                self.assertEqual(denied, 403)

                status, raw = app.handle(
                    "GET",
                    f"/billing/lease/{UID}",
                    b"",
                    auth="Bearer good-token",
                    client_ip="203.0.113.11",
                    pairing_code=CODE,
                )
                self.assertEqual(status, 200)
                body = json.loads(raw.decode())
                self.assertIn("receipts", body["lease"])
                self.assertEqual(body["lease"]["device_uid"], UID)


if __name__ == "__main__":
    unittest.main()
