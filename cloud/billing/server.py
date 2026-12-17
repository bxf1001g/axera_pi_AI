#!/usr/bin/env python3
"""Lease + Razorpay billing HTTP API.

Admin routes need Authorization: Bearer <LEASE_ADMIN_TOKEN>.
Phone billing routes need a Firebase ID token plus device ownership.
GET /billing/lease/{uid} without a token stays the Cubie pull (signed envelope only).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .admin_auth import authorize_admin
from .capture_jobs import CaptureJobStore
from .firestore_mirror import load_all_from_firestore, mirror_all, mirror_status
from .invoices import (
    SELLER_DETAILS,
    build_invoice_data,
    find_payment,
    list_all_payments,
    render_invoice_html,
    verify_invoice_token,
)
from .lease_store import (
    COMMERCIAL_PURCHASE,
    LeaseStore,
    _lookup_device_pairing_code,
    cubie_lease_payload,
    lookup_device_row,
    normalize_commercial_mode,
    phone_lease_view,
)
from .phone_auth import device_owned_by, require_phone_user
from .wg_hub import WgHub
from .mqtt_push import push_cubie_command, push_lease_update, push_ota_update
from .ota_fleet import FleetPresence
from .ota_store import OtaStore
from .payments import apply_razorpay_payment, quote_for_customer
from .sim_alerts import scan_alerts
from .pricing import (
    HANDOVER_MONTHS,
    PACKAGE_MONTHS,
    amount_override_inr,
    available_packages,
    package_amount_inr,
    package_catalog,
)
from .razorpay_client import (
    create_order,
    fetch_order,
    fetch_payment,
    key_id_public,
    list_order_payments,
    load_razorpay_env,
    verify_payment_signature,
    verify_webhook_signature,
)

HOST = os.environ.get("LEASE_BIND", "0.0.0.0")
PORT = int(os.environ.get("LEASE_PORT", "8093"))
TOKEN = os.environ.get("LEASE_ADMIN_TOKEN", "")
STORE_PATH = Path(
    os.environ.get(
        "LEASE_STORE",
        str(Path.home() / ".axonyx" / "leases.json"),
    )
)
_PUBLIC_GET = {"/", "/health"}
_PUBLIC_PREFIXES = ("/billing/", "/ota/device/")
_ADMIN_ALLOWED_ORIGINS = frozenset(
    {
        "https://thunder-xe1.web.app",
        "https://thunder-xe1.firebaseapp.com",
        "http://127.0.0.1:8094",
        "http://localhost:8094",
        "http://127.0.0.1:5000",
        "http://localhost:5000",
    }
)


class _RateLimiter:
    """Thread-safe sliding-window rate limiter keyed by (bucket, client_ip)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], deque[float]] = {}

    def allow(self, bucket: str, client_ip: str, limit: int, window_sec: float) -> bool:
        now = time.monotonic()
        key = (bucket, client_ip or "unknown")
        cutoff = now - window_sec
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                q = deque()
                self._hits[key] = q
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


_LIMITER = _RateLimiter()


def _log(msg: str) -> None:
    print(f"axonyx-lease: {msg}", flush=True)


def _clean_capture_days(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list) or not raw:
        raise ValueError("days required")
    days: list[str] = []
    for item in raw:
        day = str(item or "").strip()
        parts = day.split("-")
        if len(parts) != 3 or not all(part.isdigit() for part in parts):
            raise ValueError("invalid_day")
        if len(parts[0]) != 4 or len(parts[1]) != 2 or len(parts[2]) != 2:
            raise ValueError("invalid_day")
        if day not in days:
            days.append(day)
    if len(days) > 7:
        raise ValueError("too_many_days")
    return days


def _json(data: Any, status: int = 200) -> tuple[int, bytes]:
    raw = (json.dumps(data) + "\n").encode("utf-8")
    return status, raw


def _ensure_admin_token() -> str:
    global TOKEN
    for cand in (Path("/etc/axonyx/lease_admin.env"), Path.home() / ".axonyx" / "lease_admin.env"):
        if not cand.is_file():
            continue
        try:
            for line in cand.read_text(encoding="utf-8").splitlines():
                raw = line.strip()
                if not raw or raw.startswith("#") or "=" not in raw:
                    continue
                k, v = raw.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
        except OSError:
            pass
    if os.environ.get("LEASE_ADMIN_TOKEN"):
        TOKEN = os.environ["LEASE_ADMIN_TOKEN"].strip()
    if TOKEN:
        os.environ.setdefault("LEASE_SIGNING_SECRET", TOKEN)
        return TOKEN
    env_path = Path.home() / ".axonyx" / "lease_admin.env"
    TOKEN = secrets.token_urlsafe(24)
    signing = secrets.token_urlsafe(32)
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text(
        f"LEASE_ADMIN_TOKEN={TOKEN}\nLEASE_SIGNING_SECRET={signing}\n",
        encoding="utf-8",
    )
    os.environ["LEASE_ADMIN_TOKEN"] = TOKEN
    os.environ["LEASE_SIGNING_SECRET"] = signing
    _log(f"wrote admin token to {env_path}")
    return TOKEN


_REGISTRY_LOCK = threading.Lock()
_VALID_VARIANTS = frozenset({"basic", "alpha", "pro"})


def _registry_path() -> Path:
    return Path(os.environ.get("DEVICE_REGISTRY", "/etc/axonyx/devices.json"))


def _validate_device_row(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("each device entry must be an object")
    vid = str(raw.get("vision_id") or "").strip().upper()
    if not vid.startswith("VN-") or len(vid) < 6:
        raise ValueError(f"invalid vision_id: {vid!r}")
    pairing = str(raw.get("pairing_code") or "").strip().upper()
    if not pairing:
        raise ValueError(f"{vid}: pairing_code is required")
    variant = str(raw.get("variant") or "pro").strip().lower()
    if variant not in _VALID_VARIANTS:
        raise ValueError(f"{vid}: variant must be basic, alpha, or pro")
    remote = bool(raw.get("remote", variant in ("alpha", "pro")))
    uid = str(raw.get("device_uid") or "").strip().lower()
    mqtt_password = str(raw.get("mqtt_password") or "")
    signal_token = str(raw.get("signal_token") or "")
    if remote and (not uid or not mqtt_password or not signal_token):
        raise ValueError(f"{vid}: remote devices require device_uid, mqtt_password, signal_token")
    try:
        mqtt_port = int(raw.get("mqtt_port") or 8883)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{vid}: mqtt_port must be an integer") from exc
    return {
        "vision_id": vid,
        "device_uid": uid,
        "pairing_code": pairing,
        "variant": variant,
        "remote": remote,
        "model": str(raw.get("model") or "ThunderXe1"),
        "mqtt_host": str(raw.get("mqtt_host") or ""),
        "mqtt_port": mqtt_port,
        "mqtt_username": str(raw.get("mqtt_username") or ""),
        "mqtt_password": mqtt_password,
        "signal_url": str(raw.get("signal_url") or "wss://signal.axonyxquantum.com/ws"),
        "signal_token": signal_token,
    }


def _publish_device_registry(payload: dict[str, Any]) -> dict[str, Any]:
    """Merge (or replace) /etc/axonyx/devices.json over HTTPS admin API."""
    incoming_raw = payload.get("devices")
    if not isinstance(incoming_raw, list) or not incoming_raw:
        raise ValueError("devices must be a non-empty list")
    incoming = [_validate_device_row(item) for item in incoming_raw]
    replace = bool(payload.get("replace"))
    reg_path = _registry_path()
    with _REGISTRY_LOCK:
        merged: dict[str, dict[str, Any]] = {}
        if not replace and reg_path.is_file():
            try:
                cur = json.loads(reg_path.read_text(encoding="utf-8"))
                for row in (cur.get("devices") if isinstance(cur, dict) else []) or []:
                    if isinstance(row, dict):
                        vid = str(row.get("vision_id") or "").strip().upper()
                        if vid:
                            merged[vid] = row
            except (OSError, json.JSONDecodeError):
                pass
        for row in incoming:
            merged[row["vision_id"]] = row
        rows = [merged[k] for k in sorted(merged)]
        blob = json.dumps({"devices": rows}, indent=2) + "\n"
        reg_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = reg_path.with_suffix(reg_path.suffix + ".tmp")
        try:
            tmp.write_text(blob, encoding="utf-8")
            try:
                os.chmod(tmp, 0o640)
            except OSError:
                pass
            tmp.replace(reg_path)
        except PermissionError:
            tmp.unlink(missing_ok=True)
            reg_path.write_text(blob, encoding="utf-8")
    _log(f"devices published updated={len(incoming)} total={len(rows)}")
    return {"ok": True, "updated": len(incoming), "count": len(rows)}


def _payment_already_applied(store: LeaseStore, payment_id: str) -> dict[str, Any] | None:
    if not payment_id:
        return None
    for lease in store.list():
        for pay in lease.get("payments") or []:
            if str(pay.get("razorpay_payment_id") or "") == payment_id:
                return lease
    return None


def _maybe_mqtt_push(lease: dict[str, Any]) -> dict[str, Any]:
    """Best-effort Cubie unlock; never fail the HTTP payment path."""
    try:
        result = push_lease_update(lease)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": exc.__class__.__name__}
    _log(
        f"mqtt lease_update {lease.get('device_uid')} "
        f"ok={result.get('ok')} ack={result.get('ack')} err={result.get('error')}"
    )
    return result


class LeaseApp:
    def __init__(
        self,
        store: LeaseStore,
        ota_store: OtaStore | None = None,
        fleet_presence: FleetPresence | None = None,
        wg_hub: WgHub | None = None,
    ) -> None:
        self.store = store
        self.ota = ota_store or OtaStore()
        self.fleet = fleet_presence or FleetPresence()
        self.captures = CaptureJobStore()
        self.wg = wg_hub or WgHub()

    def handle(
        self,
        method: str,
        path: str,
        body: bytes,
        auth: str,
        signature: str = "",
        client_ip: str = "",
        upload_token: str = "",
        pairing_code: str = "",
    ) -> tuple[int, bytes]:
        parsed = urlparse(path)
        route = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        if method == "POST" and route.startswith("/ota/captures/upload/"):
            if not _LIMITER.allow("capture_upload", client_ip, 400, 600.0):
                return _json({"error": "rate_limited"}, 429)
            job_id = route[len("/ota/captures/upload/") :]
            return self.captures.receive(job_id, query, body, upload_token)
        public = route in _PUBLIC_GET or any(route.startswith(p) for p in _PUBLIC_PREFIXES)
        if method == "POST" and route == "/ota/device/wg/enroll":
            if not _LIMITER.allow("wg_enroll", client_ip, 6, 600.0):
                return _json({"error": "rate_limited"}, 429)

        if not public:
            if not _LIMITER.allow("admin_req", client_ip, 180, 60.0):
                return _json({"error": "rate_limited"}, 429)
            token = _ensure_admin_token()
            try:
                authorize_admin(auth, token)
            except ValueError as exc:
                if not _LIMITER.allow("admin_auth_fail", client_ip, 12, 60.0):
                    return _json({"error": "rate_limited"}, 429)
                return _json(
                    {"error": "unauthorized", "message": str(exc) or "unauthorized"},
                    401,
                )
        elif method == "POST" and route != "/billing/webhook/razorpay":
            if not _LIMITER.allow(f"pub:{route}", client_ip, 25, 60.0):
                return _json({"error": "rate_limited", "message": "Too many requests"}, 429)

        try:
            if route == "/billing/webhook/razorpay" and method == "POST":
                return self._webhook(body, signature)

            try:
                payload = json.loads(body.decode("utf-8")) if body else {}
            except (UnicodeError, json.JSONDecodeError):
                return _json({"error": "bad_request"}, 400)
            if body and not isinstance(payload, dict):
                return _json({"error": "bad_request"}, 400)
            if not isinstance(payload, dict):
                payload = {}

            return self._dispatch(
                method,
                route,
                query,
                payload,
                auth=auth,
                pairing_code=pairing_code,
                client_ip=client_ip,
            )
        except KeyError:
            return _json({"error": "not_found"}, 404)
        except ValueError as exc:
            return _json({"error": "bad_request", "message": str(exc)}, 400)
        except (RuntimeError, OSError) as exc:
            _log(f"handler error {route}: {exc}")
            return _json({"error": "upstream", "message": str(exc)}, 502)

    def _webhook(self, body: bytes, signature: str) -> tuple[int, bytes]:
        load_razorpay_env()
        secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip()
        if not secret:
            _log("webhook rejected: RAZORPAY_WEBHOOK_SECRET not configured")
            return _json({"error": "webhook_secret_not_configured"}, 503)
        if not verify_webhook_signature(body, signature):
            return _json({"error": "bad_signature"}, 400)
        try:
            event = json.loads(body.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            return _json({"error": "bad_request"}, 400)
        if not isinstance(event, dict):
            return _json({"error": "bad_request"}, 400)
        etype = str(event.get("event") or "")
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        payment_ent = payload.get("payment") if isinstance(payload, dict) else {}
        entity = payment_ent.get("entity") if isinstance(payment_ent, dict) else {}
        if etype not in ("payment.captured", "order.paid") and not entity:
            return _json({"ok": True, "ignored": etype or "unknown"})
        if not isinstance(entity, dict):
            entity = {}
        payment_id = str(entity.get("id") or "")
        if not payment_id:
            return _json({"ok": True, "ignored": "no_payment_id"})
        # Defense-in-depth: confirm status + order notes directly from Razorpay API.
        verified_pay = fetch_payment(payment_id)
        if str(verified_pay.get("status") or "") != "captured":
            return _json({"ok": True, "ignored": f"status_{verified_pay.get('status')}"})
        order_id = str(verified_pay.get("order_id") or entity.get("order_id") or "")
        notes: dict[str, Any] = {}
        if order_id:
            try:
                order = fetch_order(order_id)
                if isinstance(order.get("notes"), dict):
                    notes = order["notes"]
            except Exception:
                notes = {}
        if not notes and isinstance(verified_pay.get("notes"), dict):
            notes = verified_pay["notes"]
        return self._apply_from_notes(
            notes=notes,
            payment_id=payment_id,
            amount_paise=verified_pay.get("amount"),
        )

    def _apply_from_notes(
        self,
        *,
        notes: dict[str, Any],
        payment_id: str,
        amount_paise: Any = None,
    ) -> tuple[int, bytes]:
        existing = _payment_already_applied(self.store, payment_id)
        if existing is not None:
            mqtt = _maybe_mqtt_push(existing)
            return _json(
                {
                    "ok": True,
                    "lease": phone_lease_view(existing),
                    "duplicate": True,
                    "mqtt": {"ok": bool(mqtt.get("ok")), "ack": bool(mqtt.get("ack"))},
                }
            )
        device_uid = str(notes.get("device_uid") or "").strip()
        vision_id = str(notes.get("vision_id") or "").strip()
        customer_uid = str(notes.get("customer_uid") or "").strip()
        try:
            months = int(notes.get("months") or 1)
        except (TypeError, ValueError):
            months = 1
        amount = None
        try:
            if amount_paise is not None:
                amount = int(amount_paise) // 100
        except (TypeError, ValueError):
            amount = None
        lease = apply_razorpay_payment(
            self.store,
            device_uid=device_uid,
            vision_id=vision_id,
            customer_uid=customer_uid,
            months=months,
            payment_id=payment_id,
            amount_inr_paid=amount,
            note="razorpay webhook",
        )
        _log(f"payment {payment_id} -> {lease.get('device_uid')} until {lease.get('paid_until')}")
        mqtt = _maybe_mqtt_push(lease)
        return _json(
            {
                "ok": True,
                "lease": phone_lease_view(lease),
                "mqtt": {"ok": bool(mqtt.get("ok")), "ack": bool(mqtt.get("ack"))},
            }
        )

    def _require_phone(
        self, auth: str
    ) -> tuple[dict[str, str] | None, tuple[int, bytes] | None]:
        try:
            return require_phone_user(auth), None
        except ValueError as exc:
            return None, _json(
                {"error": "unauthorized", "message": str(exc) or "unauthorized"},
                401,
            )

    def _optional_phone(
        self, auth: str
    ) -> tuple[dict[str, str] | None, tuple[int, bytes] | None]:
        if not (auth or "").strip():
            return None, None
        return self._require_phone(auth)

    def _caller_owns(
        self,
        uid: str,
        device_uid: str,
        pairing_code: str,
        vision_id: str,
    ) -> bool:
        lease = self.store.get(str(device_uid or "").strip().lower())
        row = lookup_device_row(device_uid)
        return device_owned_by(
            uid=uid,
            pairing_code=pairing_code,
            lease=lease,
            registry_code=str((row or {}).get("pairing_code") or ""),
            registry_vision_id=str((row or {}).get("vision_id") or ""),
            vision_id=vision_id,
        )

    def _dispatch(
        self,
        method: str,
        route: str,
        query: dict[str, list[str]],
        payload: dict[str, Any],
        *,
        auth: str = "",
        pairing_code: str = "",
        client_ip: str = "",
    ) -> tuple[int, bytes]:
        if method == "GET" and route in ("/", "/health"):
            load_razorpay_env()
            override = amount_override_inr()
            return _json(
                {
                    "service": "axonyx-lease",
                    "status": "ready",
                    "razorpay_mode": os.environ.get("RAZORPAY_MODE")
                    or ("test" if key_id_public().startswith("rzp_test_") else "live"),
                    "key_id_prefix": (key_id_public()[:12] + "…") if key_id_public() else "",
                    "amount_override_inr": override,
                    "firestore": mirror_status(),
                }
            )

        # —— Signed customer / admin GST Tax Invoice ——
        if method == "GET" and route.startswith("/billing/invoice/"):
            rest = route[len("/billing/invoice/") :]
            parts = [p for p in rest.split("/") if p]
            if len(parts) < 2:
                return _json({"error": "bad_request", "message": "device_uid and payment_key required"}, 400)
            device_uid, selector = parts[0], "/".join(parts[1:])
            row = self.store.get(device_uid)
            if row is None:
                return _json({"error": "not_found"}, 404)
            found = find_payment(row, selector)
            if found is None:
                return _json({"error": "not_found", "message": "payment not found"}, 404)
            idx, pay = found
            pkey = str(pay.get("payment_key") or selector)
            q_token = (query.get("token") or [""])[0]
            authorized = verify_invoice_token(device_uid, pkey, q_token)
            if not authorized and auth:
                try:
                    authorize_admin(auth, _ensure_admin_token())
                    authorized = True
                except ValueError:
                    authorized = False
            if not authorized:
                return _json({"error": "unauthorized", "message": "invalid invoice token"}, 401)
            inv = build_invoice_data(row, pay, idx)
            fmt = ((query.get("format") or ["html"])[0]).strip().lower()
            if fmt == "json":
                return _json({"ok": True, "invoice": inv})
            html_bytes = render_invoice_html(inv).encode("utf-8")
            return 200, html_bytes

        # —— Phone billing (Firebase) and Cubie lease pull ——
        if method == "GET" and route.startswith("/billing/lease/"):
            device_uid = route[len("/billing/lease/") :]
            row = self.store.get(device_uid)
            if row is None:
                return _json({"lease": None, "enrolled": False})
            user, denied = self._optional_phone(auth)
            if denied is not None:
                return denied
            if user is not None:
                if not self._caller_owns(
                    user["uid"],
                    device_uid,
                    pairing_code,
                    str(row.get("vision_id") or ""),
                ):
                    return _json(
                        {"error": "forbidden", "message": "device_not_owned"},
                        403,
                    )
                return _json({"lease": phone_lease_view(row), "enrolled": True})
            if not _LIMITER.allow("lease_pull", client_ip, 60, 60.0):
                return _json({"error": "rate_limited", "message": "Too many requests"}, 429)
            # Cubie pull-sync. No receipts and no invoice URLs.
            return _json(
                {"lease": {"cubie": cubie_lease_payload(row)}, "enrolled": True}
            )

        if method == "GET" and route == "/billing/quote":
            user, denied = self._require_phone(auth)
            if denied is not None:
                return denied
            assert user is not None
            device_uid = (query.get("device_uid") or [""])[0]
            vision_id = (query.get("vision_id") or [""])[0]
            if device_uid and not self._caller_owns(
                user["uid"], device_uid, pairing_code, vision_id
            ):
                return _json({"error": "forbidden", "message": "device_not_owned"}, 403)
            try:
                months = int((query.get("months") or ["1"])[0])
            except ValueError:
                months = 1
            return _json(
                quote_for_customer(
                    self.store, user["uid"], months, device_uid=device_uid or None
                )
            )

        if method == "POST" and route == "/billing/create-order":
            user, denied = self._require_phone(auth)
            if denied is not None:
                return denied
            assert user is not None
            device_uid = str(payload.get("device_uid") or "")
            vision_id = str(payload.get("vision_id") or "")
            if not self._caller_owns(user["uid"], device_uid, pairing_code, vision_id):
                return _json({"error": "forbidden", "message": "device_not_owned"}, 403)
            owned = dict(payload)
            owned["customer_uid"] = user["uid"]
            return self._create_order(owned)

        if method == "POST" and route == "/billing/confirm":
            user, denied = self._require_phone(auth)
            if denied is not None:
                return denied
            assert user is not None
            return self._confirm(payload, phone_uid=user["uid"])

        if method == "POST" and route == "/billing/sync-order":
            user, denied = self._require_phone(auth)
            if denied is not None:
                return denied
            assert user is not None
            return self._sync_order(payload, phone_uid=user["uid"])

        if method == "POST" and route == "/billing/push-lease":
            user, denied = self._require_phone(auth)
            if denied is not None:
                return denied
            assert user is not None
            device_uid = str(payload.get("device_uid") or "")
            if not self._caller_owns(user["uid"], device_uid, pairing_code, ""):
                return _json({"error": "forbidden", "message": "device_not_owned"}, 403)
            return self._push_lease(payload)

        # —— Admin ——
        if method == "GET" and route == "/payments":
            leases = self.store.list()
            rows = list_all_payments(leases)
            gross = round(sum(float(r.get("amount_inr") or 0) for r in rows), 2)
            taxable = round(sum(float(r.get("taxable_inr") or 0) for r in rows), 2)
            gst = round(sum(float(r.get("total_tax_inr") or 0) for r in rows), 2)
            return _json(
                {
                    "seller": SELLER_DETAILS,
                    "count": len(rows),
                    "gross_total_inr": gross,
                    "taxable_total_inr": taxable,
                    "gst_total_inr": gst,
                    "payments": rows,
                }
            )

        if method == "GET" and route == "/alerts":
            leases = self.store.list()
            alerts = scan_alerts(leases)
            return _json({"count": len(alerts), "alerts": alerts})

        if method == "GET" and route == "/leases":
            customer = (query.get("customer_uid") or [None])[0]
            status = (query.get("status") or [None])[0]
            return _json({"leases": self.store.list(customer_uid=customer, status=status)})

        if method == "GET" and route.startswith("/leases/"):
            device_uid = route[len("/leases/") :]
            row = self.store.get(device_uid)
            if row is None:
                return _json({"error": "not_found"}, 404)
            return _json({"lease": row})

        if method == "POST" and route == "/leases":
            purchase_amt = payload.get("purchase_amount_inr")
            lease = self.store.create(
                device_uid=str(payload.get("device_uid") or ""),
                vision_id=str(payload.get("vision_id") or ""),
                customer_uid=str(payload.get("customer_uid") or ""),
                months=int(payload.get("months") or HANDOVER_MONTHS),
                payment_method=str(payload.get("payment_method") or "cash"),
                note=str(payload.get("note") or "handover"),
                sim_msisdn=str(payload.get("sim_msisdn") or ""),
                sim_pack_until=payload.get("sim_pack_until"),
                customer_name=str(payload.get("customer_name") or ""),
                customer_city=str(payload.get("customer_city") or ""),
                customer_state=str(payload.get("customer_state") or ""),
                customer_gstin=str(payload.get("customer_gstin") or ""),
                purchase_amount_inr=(
                    int(purchase_amt) if purchase_amt not in (None, "") else None
                ),
                commercial_mode=str(
                    payload.get("commercial_mode") or payload.get("mode") or "rental"
                ),
            )
            _log(f"created {lease['device_uid']} paid_until={lease['paid_until']}")
            mqtt = _maybe_mqtt_push(lease)
            return _json({"ok": True, "lease": lease, "mqtt": mqtt}, 201)

        if method == "POST" and route.endswith("/invoice") and route.startswith("/leases/"):
            device_uid = route[len("/leases/") : -len("/invoice")]
            lease = self.store.record_invoice_payment(
                device_uid,
                amount_inr=int(payload.get("amount_inr") or 0),
                months=int(payload.get("months") or 0),
                payment_method=str(payload.get("payment_method") or "bank_transfer"),
                note=str(payload.get("note") or "tax invoice"),
                reference=str(payload.get("reference") or ""),
                extend_lease=bool(payload.get("extend_lease")),
            )
            pays = lease.get("payments") or []
            idx = len(pays) - 1
            inv = build_invoice_data(lease, pays[idx], idx) if pays else None
            mqtt = _maybe_mqtt_push(lease) if payload.get("extend_lease") else None
            return _json({"ok": True, "lease": lease, "invoice": inv, "mqtt": mqtt}, 201)

        if method == "POST" and route.endswith("/extend") and route.startswith("/leases/"):
            device_uid = route[len("/leases/") : -len("/extend")]
            lease = self.store.extend(
                device_uid,
                months=int(payload.get("months") or 1),
                payment_method=str(payload.get("payment_method") or "razorpay"),
                note=str(payload.get("note") or ""),
                razorpay_payment_id=str(payload.get("razorpay_payment_id") or ""),
                amount_override_inr=(
                    int(payload["amount_inr"]) if payload.get("amount_inr") is not None else None
                ),
            )
            mqtt = _maybe_mqtt_push(lease)
            return _json({"ok": True, "lease": lease, "mqtt": mqtt})

        if method == "POST" and route.endswith("/status") and route.startswith("/leases/"):
            device_uid = route[len("/leases/") : -len("/status")]
            lease = self.store.set_status(device_uid, str(payload.get("status") or ""))
            mqtt = _maybe_mqtt_push(lease)
            return _json({"ok": True, "lease": lease, "mqtt": mqtt})

        if method == "POST" and route.endswith("/sim") and route.startswith("/leases/"):
            device_uid = route[len("/leases/") : -len("/sim")]
            lease = self.store.update_sim(
                device_uid,
                sim_msisdn=payload.get("sim_msisdn"),
                sim_pack_until=payload.get("sim_pack_until"),
            )
            return _json({"ok": True, "lease": lease})

        if method == "POST" and route.endswith("/customer") and route.startswith("/leases/"):
            device_uid = route[len("/leases/") : -len("/customer")]
            lease = self.store.update_customer(
                device_uid,
                customer_name=payload.get("customer_name"),
                customer_city=payload.get("customer_city"),
                customer_state=payload.get("customer_state"),
                customer_gstin=payload.get("customer_gstin"),
                customer_uid=payload.get("customer_uid"),
                note=payload.get("note"),
                sim_msisdn=payload.get("sim_msisdn"),
                sim_pack_until=payload.get("sim_pack_until"),
                commercial_mode=payload.get("commercial_mode"),
                paid_until=payload.get("paid_until"),
            )
            mqtt = _maybe_mqtt_push(lease) if payload.get("paid_until") else None
            body: dict[str, Any] = {"ok": True, "lease": lease}
            if mqtt is not None:
                body["mqtt"] = mqtt
            return _json(body)

        # —— Public Cubie OTA pull (verified on Cubie via ECDSA signature) ——
        if method == "GET" and route == "/ota/device/latest":
            device_uid = (query.get("device_uid") or [""])[0]
            version = (query.get("version") or [""])[0]
            target = self.ota.target_for_device(
                device_uid or None, version=version or None
            )
            if target is None:
                return _json({"available": False, "target_version": None})
            return _json({"available": True, **target})

        if method == "GET" and route.startswith("/ota/device/download/"):
            ver = route[len("/ota/device/download/") :]
            path = self.ota.tarball_path(ver)
            if not path.is_file():
                return _json({"error": "not_found"}, 404)
            return 200, path.read_bytes()

        if method == "GET" and route.startswith("/ota/device/model/"):
            return 200, self.ota.model_bytes(route[len("/ota/device/model/") :])

        if method == "POST" and route == "/ota/device/wg/enroll":
            return self._wg_enroll(payload)

        # —— Admin OTA management ——
        if method == "GET" and route == "/ota/releases":
            return _json(self.ota.list_state())

        if method == "GET" and route == "/ota/fleet":
            return _json(self._build_ota_fleet())

        if method == "POST" and route == "/ota/status-query":
            uid = str(payload.get("device_uid") or "").strip().lower()
            if uid:
                res = self.fleet.query_ota_status(uid, wait_ack_sec=4.5)
                return _json({"ok": bool(res.get("ok")), "device_uid": uid, "mqtt": res, "fleet": self._build_ota_fleet()})
            if payload.get("all"):
                uids = [d["device_uid"] for d in self._build_ota_fleet()["devices"] if d.get("device_uid")]
                results = []
                for du in uids:
                    results.append({"device_uid": du, "mqtt": self.fleet.query_ota_status(du, wait_ack_sec=3.0)})
                return _json({"ok": True, "count": len(results), "results": results, "fleet": self._build_ota_fleet()})
            raise ValueError("device_uid or all=true is required")

        if method == "POST" and route == "/ota/models":
            res = self.ota.register_model(
                str(payload.get("id") or ""),
                str(payload.get("sha256") or ""),
            )
            _log(f"ota model registered id={res['id']} size={res['size_bytes']}")
            return _json(res, 201)

        if method == "POST" and route == "/ota/releases":
            res = self.ota.upload_release(
                version=str(payload.get("version") or ""),
                title=str(payload.get("title") or ""),
                date=str(payload.get("date") or ""),
                notes=list(payload.get("notes") or []),
                sha256=str(payload.get("sha256") or ""),
                signature_b64=str(payload.get("signature_b64") or ""),
                tarball_b64=str(payload.get("tarball_b64") or ""),
                promote=bool(payload.get("promote")),
            )
            _log(
                f"ota uploaded version={res['release']['version']} "
                f"size={res['release']['size_bytes']} promote={bool(payload.get('promote'))}"
            )
            return _json(res, 201)

        if method == "POST" and route == "/ota/promote":
            ver = str(payload.get("version") or "")
            uid = str(payload.get("device_uid") or "").strip() or None
            res = self.ota.promote(ver, device_uid=uid)
            _log(f"ota promoted version={ver} target={uid or 'fleet'}")
            return _json(res)

        if method == "POST" and route == "/ota/captures/inventory":
            return self._capture_inventory(payload)

        if method == "POST" and route == "/ota/captures/export":
            return self._capture_export(payload)

        if method == "GET" and route.startswith("/ota/captures/jobs/") and route.endswith("/download"):
            job_id = route[len("/ota/captures/jobs/") : -len("/download")]
            try:
                return self.captures.download(job_id)
            except KeyError:
                return _json({"error": "not_found"}, 404)
            except ValueError as exc:
                return _json({"error": str(exc)}, 409)

        if method == "GET" and route.startswith("/ota/captures/jobs/"):
            job_id = route[len("/ota/captures/jobs/") :]
            if not job_id or "/" in job_id:
                return _json({"error": "not_found"}, 404)
            try:
                return _json(self.captures.public_status(job_id))
            except KeyError:
                return _json({"error": "not_found"}, 404)
            except ValueError as exc:
                return _json({"error": str(exc)}, 400)

        if method == "POST" and route == "/ota/push":
            ver = str(payload.get("version") or "").strip() or None
            uid = str(payload.get("device_uid") or "").strip().lower()
            if ver:
                # Verify requested version exists before sending MQTT command.
                if not self.ota.tarball_path(ver).is_file():
                    return _json({"error": "release_not_found"}, 404)
            if uid:
                mqtt = push_ota_update(uid, ver, force=bool(payload.get("force")))
                _log(f"ota push uid={uid} ver={ver or 'latest'} ok={mqtt.get('ok')} ack={mqtt.get('ack')}")
                return _json({"ok": bool(mqtt.get("ok")), "device_uid": uid, "version": ver, "mqtt": mqtt})
            if payload.get("all"):
                results = []
                seen: set[str] = set()
                # Gather all known device_uids from devices.json + leases.
                reg = _registry_path()
                if reg.is_file():
                    try:
                        for row in (json.loads(reg.read_text(encoding="utf-8")).get("devices") or []):
                            du = str(row.get("device_uid") or "").strip().lower()
                            if du and du not in seen:
                                seen.add(du)
                    except (OSError, json.JSONDecodeError):
                        pass
                for lease in self.store.list():
                    du = str(lease.get("device_uid") or "").strip().lower()
                    if du and du not in seen:
                        seen.add(du)
                for du in sorted(seen):
                    results.append({"device_uid": du, "mqtt": push_ota_update(du, ver, wait_ack_sec=3.0)})
                return _json({"ok": True, "count": len(results), "results": results})
            raise ValueError("device_uid or all=true is required")

        if method == "POST" and route == "/devices/publish":
            return _json(_publish_device_registry(payload))

        if method == "GET" and route == "/pricing/quote":
            customer = (query.get("customer_uid") or [""])[0]
            rate = self.store.quote_monthly_rate(customer, include_new_box=True)
            return _json(
                {
                    "customer_uid": customer,
                    "monthly_rate_inr": rate,
                    "handover_months": HANDOVER_MONTHS,
                    "handover_amount_inr": rate * HANDOVER_MONTHS,
                }
            )

        return _json({"error": "not_found"}, 404)

    def _create_order(self, payload: dict[str, Any]) -> tuple[int, bytes]:
        load_razorpay_env()
        device_uid = str(payload.get("device_uid") or "").strip().lower()
        vision_id = str(payload.get("vision_id") or "").strip().upper()
        customer_uid = str(payload.get("customer_uid") or "").strip() or "app"
        months = int(payload.get("months") or 1)
        if not device_uid or not vision_id.startswith("VN-"):
            raise ValueError("device_uid and vision_id required")
        if months not in PACKAGE_MONTHS:
            raise ValueError(f"months must be one of {list(PACKAGE_MONTHS)}")
        existing = self.store.get(device_uid)
        last_pkg = 0
        active = False
        paid_until = None
        if existing is not None:
            if normalize_commercial_mode(existing.get("commercial_mode")) == COMMERCIAL_PURCHASE:
                raise ValueError("purchase_unit_no_rental_checkout")
            active = str(existing.get("status") or "") == "active"
            paid_until = existing.get("paid_until")
            try:
                last_pkg = int(existing.get("last_package_months") or 0)
            except (TypeError, ValueError):
                last_pkg = 0
            if not last_pkg:
                pays = existing.get("payments") or []
                if pays and isinstance(pays[-1], dict):
                    try:
                        last_pkg = int(pays[-1].get("months") or 0)
                    except (TypeError, ValueError):
                        last_pkg = 0
        allowed = available_packages(
            last_pkg or None,
            active=active,
            paid_until_iso=str(paid_until or "") or None,
        )
        if months not in allowed:
            if months == 1:
                raise ValueError(
                    "1_month_unlocks_within_14_days_of_expiry; "
                    f"choose one of {allowed}"
                )
            raise ValueError(
                f"package_{months}_mo_not_available; choose one of {allowed}"
            )
        amount = package_amount_inr(months)
        receipt = hashlib.sha1(
            f"{device_uid}:{months}:{int(time.time())}".encode()
        ).hexdigest()[:32]
        order = create_order(
            amount_inr=amount,
            receipt=receipt,
            notes={
                "device_uid": device_uid,
                "vision_id": vision_id,
                "customer_uid": customer_uid,
                "months": str(months),
            },
        )
        return _json(
            {
                "ok": True,
                "key_id": key_id_public(),
                "order_id": order.get("id"),
                "amount_inr": amount,
                "amount_paise": int(order.get("amount") or amount * 100),
                "currency": "INR",
                "months": months,
                "monthly_rate_inr": amount // max(months, 1),
                "device_uid": device_uid,
                "vision_id": vision_id,
                "packages": package_catalog(
                    last_pkg or None,
                    active=active,
                    paid_until_iso=str(paid_until or "") or None,
                ),
            }
        )

    def _confirm(self, payload: dict[str, Any], *, phone_uid: str) -> tuple[int, bytes]:
        """App callback after Checkout success."""
        load_razorpay_env()
        order_id = str(payload.get("order_id") or "").strip()
        payment_id = str(payload.get("payment_id") or "").strip()
        signature = str(payload.get("signature") or "").strip()
        if not order_id or not payment_id or not signature:
            raise ValueError("order_id, payment_id, and signature required")
        if not verify_payment_signature(
            order_id=order_id, payment_id=payment_id, signature=signature
        ):
            return _json({"error": "bad_signature"}, 400)
        payment = fetch_payment(payment_id)
        status = str(payment.get("status") or "")
        if status != "captured":
            return _json({"error": "payment_not_captured", "status": status}, 400)
        if str(payment.get("order_id") or "") != order_id:
            return _json({"error": "order_mismatch"}, 400)
        # Prefer server-created order notes over client-supplied payment notes.
        order = fetch_order(order_id)
        notes = order.get("notes") if isinstance(order.get("notes"), dict) else {}
        if not notes and isinstance(payment.get("notes"), dict):
            notes = payment["notes"]
        note_uid = str((notes or {}).get("customer_uid") or "").strip()
        if note_uid != phone_uid:
            return _json({"error": "forbidden", "message": "device_not_owned"}, 403)
        return self._apply_from_notes(
            notes=notes if isinstance(notes, dict) else {},
            payment_id=payment_id,
            amount_paise=payment.get("amount"),
        )

    def _sync_order(self, payload: dict[str, Any], *, phone_uid: str) -> tuple[int, bytes]:
        """Recover lease when Checkout shows an error after a captured payment."""
        load_razorpay_env()
        order_id = str(payload.get("order_id") or "").strip()
        if not order_id.startswith("order_"):
            raise ValueError("order_id required")
        order = fetch_order(order_id)
        notes = order.get("notes") if isinstance(order.get("notes"), dict) else {}
        payments = list_order_payments(order_id)
        chosen: dict[str, Any] | None = None
        for pay in payments:
            if str(pay.get("status") or "") == "captured":
                chosen = pay
                break
        if chosen is None:
            return _json(
                {
                    "ok": False,
                    "error": "payment_not_captured",
                    "order_status": order.get("status"),
                },
                404,
            )
        note_uid = str((notes or {}).get("customer_uid") or "").strip()
        if note_uid != phone_uid:
            return _json({"error": "forbidden", "message": "device_not_owned"}, 403)
        return self._apply_from_notes(
            notes=notes if isinstance(notes, dict) else {},
            payment_id=str(chosen.get("id") or ""),
            amount_paise=chosen.get("amount"),
        )

    def _lookup_device(self, device_uid: str) -> dict[str, Any] | None:
        for dev in self._build_ota_fleet().get("devices") or []:
            if str(dev.get("device_uid") or "") == device_uid:
                return dev
        return None

    def _capture_inventory(self, payload: dict[str, Any]) -> tuple[int, bytes]:
        uid = str(payload.get("device_uid") or "").strip().lower()
        if not uid:
            raise ValueError("device_uid is required")
        mqtt = push_cubie_command(uid, "capture_inventory", {}, wait_ack_sec=12.0)
        err = str(mqtt.get("error") or "")
        if err == "unknown_cmd":
            return _json(
                {
                    "ok": False,
                    "error": "needs_ota",
                    "message": (
                        "This Cubie needs firmware 1.2.4 before photos can be downloaded. "
                        "Push it from Firmware OTA. A unit that has never had a Field Bench "
                        "update cannot take OTA until that one visit."
                    ),
                }
            )
        if err == "no_ack" or not mqtt.get("ack") or not mqtt.get("ok"):
            return _json({"ok": False, "error": err or "offline", "device_uid": uid})
        result = mqtt.get("result") if isinstance(mqtt.get("result"), dict) else {}
        days = result.get("days") if isinstance(result.get("days"), list) else []
        return _json({"ok": True, "device_uid": uid, "days": days})

    def _capture_export(self, payload: dict[str, Any]) -> tuple[int, bytes]:
        uid = str(payload.get("device_uid") or "").strip().lower()
        if not uid:
            raise ValueError("device_uid is required")
        days = _clean_capture_days(payload.get("days"))
        max_conf = payload.get("max_conf")
        max_conf_v: float | None
        if max_conf in ("", None):
            max_conf_v = None
        else:
            max_conf_v = float(max_conf)
            if not 0.0 <= max_conf_v <= 1.0:
                raise ValueError("invalid_max_conf")
        dev = self._lookup_device(uid)
        vision_id = str((dev or {}).get("vision_id") or "").strip().upper()
        job_id, token = self.captures.create(
            device_uid=uid,
            vision_id=vision_id,
            days=days,
            max_conf=max_conf_v,
        )
        base = os.environ.get("BILLING_PUBLIC_URL", "https://billing.axonyxquantum.com").rstrip("/")
        upload_url = f"{base}/ota/captures/upload/{job_id}"
        args: dict[str, Any] = {
            "job_id": job_id,
            "token": token,
            "upload_url": upload_url,
            "days": days,
        }
        if max_conf_v is not None:
            args["max_conf"] = max_conf_v
        mqtt = push_cubie_command(uid, "capture_export", args, wait_ack_sec=12.0)
        err = str(mqtt.get("error") or "")
        if err == "unknown_cmd":
            self.captures.mark(job_id, state="failed", error="needs_ota")
            return _json(
                {
                    "ok": False,
                    "error": "needs_ota",
                    "job_id": job_id,
                    "message": "Push firmware 1.2.4 from Firmware OTA, then try again.",
                }
            )
        if err == "no_ack" or not mqtt.get("ack") or not mqtt.get("ok"):
            self.captures.mark(job_id, state="failed", error=err or "offline")
            return _json({"ok": False, "error": err or "offline", "job_id": job_id})
        _log(f"capture export started uid={uid} job={job_id} days={','.join(days)}")
        return _json(
            {
                "ok": True,
                "job_id": job_id,
                "device_uid": uid,
                "vision_id": vision_id,
                "state": "queued",
            }
        )

    def _wg_enroll(self, payload: dict[str, Any]) -> tuple[int, bytes]:
        uid = str(payload.get("device_uid") or "").strip().lower()
        code = str(payload.get("pairing_code") or "").strip().upper()
        public_key = str(payload.get("public_key") or "").strip()
        vision_id = str(payload.get("vision_id") or "").strip().upper()
        expected = _lookup_device_pairing_code(uid).strip().upper()
        if not uid or not code or not expected:
            return _json({"error": "unauthorized"}, 401)
        left = hashlib.sha256(code.encode("utf-8")).hexdigest()
        right = hashlib.sha256(expected.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(left, right):
            return _json({"error": "unauthorized"}, 401)
        try:
            granted = self.wg.enroll(uid, public_key, vision_id=vision_id)
        except ValueError as exc:
            return _json({"error": "bad_request", "message": str(exc)}, 400)
        except RuntimeError:
            return _json({"error": "hub_not_configured"}, 503)
        if not self.wg.apply():
            return _json({"error": "hub_not_applied"}, 503)
        _log(f"wg enroll uid={uid} address={granted.get('address')}")
        return _json(granted)

    def _build_ota_fleet(self) -> dict[str, Any]:
        """Combine devices.json, leases, OTA state, and live MQTT presence."""
        ota_state = self.ota.list_state()
        latest_ver = str(ota_state.get("latest_version") or "")
        targets = ota_state.get("device_targets") or {}
        live_map = self.fleet.snapshot()

        by_uid: dict[str, dict[str, Any]] = {}

        # 1. Start from /etc/axonyx/devices.json (every assigned Pro unit).
        reg = _registry_path()
        if reg.is_file():
            try:
                rows = json.loads(reg.read_text(encoding="utf-8")).get("devices") or []
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    uid = str(row.get("device_uid") or "").strip().lower()
                    if not uid:
                        continue
                    by_uid[uid] = {
                        "device_uid": uid,
                        "vision_id": str(row.get("vision_id") or "").strip().upper(),
                        "variant": str(row.get("variant") or "pro"),
                        "customer_name": "",
                        "customer_city": "",
                        "lease_status": "",
                    }
            except (OSError, json.JSONDecodeError):
                pass

        # 2. Enrich with lease metadata (customer name, city, status).
        for lease in self.store.list():
            uid = str(lease.get("device_uid") or "").strip().lower()
            if not uid:
                continue
            entry = by_uid.setdefault(
                uid,
                {
                    "device_uid": uid,
                    "vision_id": str(lease.get("vision_id") or "").strip().upper(),
                    "variant": "pro",
                    "customer_name": "",
                    "customer_city": "",
                    "lease_status": "",
                },
            )
            if lease.get("vision_id") and not entry["vision_id"]:
                entry["vision_id"] = str(lease["vision_id"]).strip().upper()
            entry["customer_name"] = str(lease.get("customer_name") or "")
            entry["customer_city"] = str(lease.get("customer_city") or "")
            entry["lease_status"] = str(lease.get("status") or "")

        # 3. Include any live MQTT device not yet in either file.
        for uid, live in live_map.items():
            if uid not in by_uid:
                by_uid[uid] = {
                    "device_uid": uid,
                    "vision_id": str(live.get("vision_id") or "").strip().upper(),
                    "variant": "pro",
                    "customer_name": "",
                    "customer_city": "",
                    "lease_status": "",
                }

        devices: list[dict[str, Any]] = []
        for uid in sorted(by_uid, key=lambda u: by_uid[u].get("vision_id") or u):
            base = dict(by_uid[uid])
            live = live_map.get(uid) or {}
            if live.get("vision_id") and not base["vision_id"]:
                base["vision_id"] = live["vision_id"]
            rel_ver = str(live.get("release_version") or "")
            target_ver = str(targets.get(uid) or latest_ver or "")
            base.update(
                {
                    "online": bool(live.get("online")),
                    "last_seen": live.get("last_seen"),
                    "release_version": rel_ver,
                    "ota_state": str(live.get("ota_state") or ""),
                    "ota_error": str(live.get("ota_error") or ""),
                    "ota_updated_at": str(live.get("ota_updated_at") or ""),
                    "failed_version": str(live.get("failed_version") or ""),
                    "pending": bool(live.get("pending")),
                    "camera_ok": live.get("camera_ok"),
                    "armed": live.get("armed"),
                    "lora_ready": live.get("lora_ready"),
                    "fps": live.get("fps"),
                    "soc_temp_c": live.get("soc_temp_c"),
                    "target_version": target_ver,
                    "canary_pinned": uid in targets,
                    "up_to_date": bool(rel_ver and target_ver and rel_ver == target_ver),
                }
            )
            devices.append(base)

        return {
            "latest_version": latest_ver,
            "device_targets": targets,
            "releases": ota_state.get("releases") or [],
            "mqtt_monitor_connected": self.fleet.connected,
            "devices": devices,
        }

    def _push_lease(self, payload: dict[str, Any]) -> tuple[int, bytes]:
        """Manual MQTT re-push of the cloud lease to a Cubie."""
        device_uid = str(payload.get("device_uid") or "").strip().lower()
        if not device_uid:
            raise ValueError("device_uid required")
        lease = self.store.get(device_uid)
        if lease is None:
            return _json({"error": "not_found"}, 404)
        mqtt = _maybe_mqtt_push(lease)
        return _json(
            {
                "ok": bool(mqtt.get("ok")),
                "lease": phone_lease_view(lease),
                "mqtt": {"ok": bool(mqtt.get("ok")), "ack": bool(mqtt.get("ack"))},
            }
        )


def _cors_origin(origin: str, path: str) -> str:
    route = urlparse(path).path.rstrip("/") or "/"
    public = route in _PUBLIC_GET or any(route.startswith(p) for p in _PUBLIC_PREFIXES)
    if public:
        return "*"
    clean = (origin or "").strip().rstrip("/")
    if clean in _ADMIN_ALLOWED_ORIGINS:
        return clean
    return "https://thunder-xe1.web.app"


def make_handler(app: LeaseApp):
    class Handler(BaseHTTPRequestHandler):
        def _client_ip(self) -> str:
            xff = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if xff:
                return xff
            xri = (self.headers.get("X-Real-IP") or "").strip()
            if xri:
                return xri
            return str(self.client_address[0] if self.client_address else "")

        def do_GET(self) -> None:  # noqa: N802
            self._handle(b"")

        def do_POST(self) -> None:  # noqa: N802
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = 0
            if length < 0 or length > 2_000_000:
                self._reply(400, b'{"error":"bad_request"}\n')
                return
            body = self.rfile.read(length) if length else b""
            self._handle(body)

        def _handle(self, body: bytes) -> None:
            auth = self.headers.get("Authorization") or ""
            signature = self.headers.get("X-Razorpay-Signature") or ""
            status, payload = app.handle(
                self.command,
                self.path,
                body,
                auth,
                signature=signature,
                client_ip=self._client_ip(),
                upload_token=self.headers.get("X-Axonyx-Upload-Token") or "",
                pairing_code=self.headers.get("X-Axonyx-Pairing") or "",
            )
            self._reply(status, payload)

        def _reply(self, status: int, payload: bytes) -> None:
            origin = self.headers.get("Origin") or ""
            allow_origin = _cors_origin(origin, self.path)
            is_gzip = payload.startswith(b"\x1f\x8b")
            is_zip = payload.startswith(b"PK\x03\x04")
            is_html = not is_gzip and not is_zip and payload.lstrip().lower().startswith(b"<!doctype html")
            if is_gzip:
                content_type = "application/gzip"
            elif is_zip:
                content_type = "application/zip"
            elif is_html:
                content_type = "text/html; charset=utf-8"
            else:
                content_type = "application/json"
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", allow_origin)
            if allow_origin != "*":
                self.send_header("Vary", "Origin")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_OPTIONS(self) -> None:  # noqa: N802
            origin = self.headers.get("Origin") or ""
            allow_origin = _cors_origin(origin, self.path)
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", allow_origin)
            if allow_origin != "*":
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Authorization, X-Razorpay-Signature, X-Axonyx-Pairing",
            )
            self.send_header("Access-Control-Max-Age", "600")
            self.end_headers()

        def log_message(self, _fmt: str, *_args) -> None:
            return

    return Handler


def main() -> None:
    load_razorpay_env()
    _ensure_admin_token()
    store = LeaseStore(STORE_PATH)
    # Cold start: empty EC2 disk → restore from Firestore mirror.
    if not store.list():
        remote = load_all_from_firestore()
        if remote:
            store._save_all(remote)  # noqa: SLF001 — intentional bootstrap
            _log(f"restored {len(remote)} leases from Firestore")
    else:
        # Keep mirror warm with current disk state.
        try:
            result = mirror_all(store.list())
            _log(
                f"firestore mirror ok={result.get('ok')} "
                f"n={result.get('mirrored')} err={result.get('error')}"
            )
        except Exception as exc:  # noqa: BLE001
            _log(f"firestore mirror skip: {exc.__class__.__name__}")
    fleet = FleetPresence()
    fleet.start()
    app = LeaseApp(store, fleet_presence=fleet)
    server = ThreadingHTTPServer((HOST, PORT), make_handler(app))
    fs = mirror_status()
    _log(
        f"listening {HOST}:{PORT} store={STORE_PATH} key={key_id_public()[:12]}… "
        f"firestore={fs.get('enabled')}"
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
