"""Cloud lease records for Thunder XE1 rentals.

One lease per Cubie (`device_uid`). File-backed JSON for v1 — same ops style
as `cloud/signaling` device registry. Razorpay and MQTT push come later.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import threading
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .pricing import (
    DEFAULT_GRACE_HOURS,
    HANDOVER_MONTHS,
    amount_inr,
    monthly_rate_inr,
)

_UID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.I,
)
_VN = re.compile(r"^VN-[0-9A-F]{8}$", re.I)

# Counted toward the 1 vs 2+ rental price tier (purchase units excluded).
_ACTIVE_STATUSES = frozenset({"active", "grace"})

# Direct purchase: fire stays allowed without monthly recharge.
COMMERCIAL_RENTAL = "rental"
COMMERCIAL_PURCHASE = "purchase"
_COMMERCIAL_MODES = frozenset({COMMERCIAL_RENTAL, COMMERCIAL_PURCHASE})
PURCHASE_PAID_YEARS = 50


def normalize_commercial_mode(value: Any) -> str:
    mode = str(value or COMMERCIAL_RENTAL).strip().lower()
    if mode in ("owned", "buy", "bought", "sale", "sold"):
        return COMMERCIAL_PURCHASE
    if mode not in _COMMERCIAL_MODES:
        return COMMERCIAL_RENTAL
    return mode


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_uid(device_uid: str) -> str:
    uid = str(device_uid or "").strip().lower()
    if not _UID.match(uid):
        raise ValueError("device_uid must be a UUID")
    return uid


def _norm_vision(vision_id: str) -> str:
    vid = str(vision_id or "").strip().upper()
    if not _VN.match(vid):
        raise ValueError("vision_id must look like VN-A3F29C10")
    return vid


def derive_status(
    lease: dict[str, Any],
    *,
    now: datetime | None = None,
) -> str:
    """Compute runtime status from dates. `paused` / explicit `expired` stick."""
    stored = str(lease.get("status") or "active")
    if stored == "paused":
        return "paused"
    if normalize_commercial_mode(lease.get("commercial_mode")) == COMMERCIAL_PURCHASE:
        # Owned unit — no rent clock (ops can still pause).
        return "active"
    if stored == "expired":
        # Still expired until an extend / mark-paid clears it.
        paid = _parse_iso(lease.get("paid_until"))
        if paid is None:
            return "expired"
        when = now or _utc_now()
        if when <= paid:
            return "active"
        grace = _parse_iso(lease.get("grace_until")) or paid
        if when <= grace:
            return "grace"
        return "expired"

    paid = _parse_iso(lease.get("paid_until"))
    if paid is None:
        return "expired"
    when = now or _utc_now()
    if when <= paid:
        return "active"
    grace = _parse_iso(lease.get("grace_until")) or paid
    if when <= grace:
        return "grace"
    return "expired"


def canonical_lease_string(payload: dict[str, Any]) -> str:
    """Canonical representation signed by cloud billing and verified on Cubie."""
    uid = str(payload.get("device_uid") or "").strip().lower()
    vid = str(payload.get("vision_id") or "").strip().upper()
    paid = str(payload.get("paid_until") or "").strip()
    grace = str(payload.get("grace_until") or paid).strip()
    status = str(payload.get("status") or "active").strip().lower()
    mode = normalize_commercial_mode(payload.get("commercial_mode"))
    return f"v1|{uid}|{vid}|{paid}|{grace}|{status}|{mode}"


def lookup_device_row(device_uid: str) -> dict[str, Any] | None:
    """Best-effort row from the factory registry (DEVICE_REGISTRY or /etc/axonyx/devices.json)."""
    reg_path = Path(os.environ.get("DEVICE_REGISTRY", "/etc/axonyx/devices.json"))
    if not reg_path.is_file():
        return None
    try:
        data = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    rows = data.get("devices") if isinstance(data, dict) else None
    uid = str(device_uid or "").strip().lower()
    if not uid:
        return None
    for row in rows or []:
        if isinstance(row, dict) and str(row.get("device_uid") or "").strip().lower() == uid:
            return row
    return None


def _lookup_device_pairing_code(device_uid: str) -> str:
    """Best-effort lookup from /etc/axonyx/devices.json for per-device HMAC."""
    row = lookup_device_row(device_uid)
    if not row:
        return ""
    return str(row.get("pairing_code") or "").strip().upper()


def sign_lease_payload(payload: dict[str, Any]) -> tuple[str, str]:
    """Return (lease_sig, device_sig) HMAC-SHA256 hex digests."""
    canon = canonical_lease_string(payload).encode("utf-8")
    master = (
        os.environ.get("LEASE_SIGNING_SECRET")
        or os.environ.get("LEASE_ADMIN_TOKEN")
        or ""
    ).strip()
    lease_sig = (
        hmac.new(master.encode("utf-8"), canon, hashlib.sha256).hexdigest()
        if master
        else ""
    )
    uid = str(payload.get("device_uid") or "").strip().lower()
    code = _lookup_device_pairing_code(uid)
    device_sig = (
        hmac.new(
            f"axonyx-lease-v1:{uid}:{code}".encode("utf-8"),
            canon,
            hashlib.sha256,
        ).hexdigest()
        if uid and code
        else ""
    )
    return lease_sig, device_sig


def public_lease(lease: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    from .invoices import make_invoice_number, payment_key, sign_invoice_token

    out = deepcopy(lease)
    out["commercial_mode"] = normalize_commercial_mode(lease.get("commercial_mode"))
    out["status"] = derive_status(lease, now=now)
    uid = str(out.get("device_uid") or "").strip().lower()
    base_url = os.environ.get("BILLING_PUBLIC_URL", "https://billing.axonyxquantum.com").rstrip("/")
    pays = out.get("payments")
    if isinstance(pays, list) and uid:
        for idx, pay in enumerate(pays):
            if not isinstance(pay, dict):
                continue
            pay["invoice_no"] = make_invoice_number(uid, pay, idx)
            pkey = payment_key(pay, idx)
            tok = sign_invoice_token(uid, pkey)
            pay["payment_key"] = pkey
            pay["invoice_url"] = f"{base_url}/billing/invoice/{uid}/{pkey}?token={tok}"
    return out


def phone_lease_view(lease: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """Sanitized lease view for unauthenticated phone & Cubie /billing/* routes.

    Strips customer PII (name, city, uid), M2M SIM MSISDN, internal ops notes,
    and raw Razorpay payment IDs. Includes signed `cubie` envelope for Cubie
    pull-sync and customer-safe invoice receipts for the Subscription screen.
    """
    pub = public_lease(lease, now=now)
    pays = pub.get("payments") if isinstance(pub.get("payments"), list) else []
    last_pkg = int(pub.get("last_package_months") or 0)
    if not last_pkg and pays and isinstance(pays[-1], dict):
        try:
            last_pkg = int(pays[-1].get("months") or 0)
        except (TypeError, ValueError):
            last_pkg = 0
    receipts = []
    for pay in reversed(pays):
        if not isinstance(pay, dict):
            continue
        receipts.append(
            {
                "invoice_no": pay.get("invoice_no") or "",
                "at": pay.get("at") or "",
                "months": int(pay.get("months") or 0),
                "amount_inr": int(pay.get("amount_inr") or 0),
                "method": str(pay.get("method") or "cash"),
                "payment_key": pay.get("payment_key") or "",
                "invoice_url": pay.get("invoice_url") or "",
            }
        )
    return {
        "device_uid": pub.get("device_uid"),
        "vision_id": pub.get("vision_id"),
        "status": pub.get("status"),
        "commercial_mode": pub.get("commercial_mode") or COMMERCIAL_RENTAL,
        "paid_until": pub.get("paid_until"),
        "grace_until": pub.get("grace_until"),
        "monthly_rate_inr": pub.get("monthly_rate_inr"),
        "last_package_months": last_pkg,
        "payment_count": len(pays),
        "receipts": receipts,
        "cubie": cubie_lease_payload(lease, now=now),
        "updated_at": pub.get("updated_at"),
    }


def cubie_lease_payload(lease: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """Signed fields the Cubie stores from MQTT `lease_update` / pull-sync."""
    pub = public_lease(lease, now=now)
    body: dict[str, Any] = {
        "device_uid": pub.get("device_uid"),
        "vision_id": pub.get("vision_id"),
        "customer_uid": pub.get("customer_uid"),
        "monthly_rate_inr": pub.get("monthly_rate_inr"),
        "paid_until": pub.get("paid_until"),
        "grace_until": pub.get("grace_until"),
        "status": pub.get("status"),
        "commercial_mode": pub.get("commercial_mode") or COMMERCIAL_RENTAL,
        "sig_v": 1,
        "updated_at": pub.get("updated_at") or _iso(_utc_now()),
    }
    lease_sig, device_sig = sign_lease_payload(body)
    if lease_sig:
        body["lease_sig"] = lease_sig
    if device_sig:
        body["device_sig"] = device_sig
    return body


class LeaseStore:
    def __init__(
        self,
        path: Path | str,
        *,
        grace_hours: int = DEFAULT_GRACE_HOURS,
    ) -> None:
        self.path = Path(path)
        self.grace_hours = int(grace_hours)
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write({"leases": [], "version": 1})

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"leases": [], "version": 1}
        if not isinstance(data, dict):
            return {"leases": [], "version": 1}
        leases = data.get("leases")
        if not isinstance(leases, list):
            leases = []
        return {"leases": leases, "version": int(data.get("version") or 1)}

    def _write(self, data: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def _all(self) -> list[dict[str, Any]]:
        rows = []
        for item in self._read().get("leases") or []:
            if isinstance(item, dict) and item.get("device_uid"):
                rows.append(item)
        return rows

    def _save_all(self, rows: list[dict[str, Any]]) -> None:
        self._write({"leases": rows, "version": 1})
        # Durable mirror (best-effort). Never fail the local write path.
        try:
            from .firestore_mirror import mirror_all

            mirror_all(rows)
        except Exception:
            pass

    def _find(self, rows: list[dict[str, Any]], device_uid: str) -> dict[str, Any] | None:
        for row in rows:
            if str(row.get("device_uid") or "").lower() == device_uid:
                return row
        return None

    def count_active_for_customer(
        self,
        customer_uid: str,
        *,
        exclude_device_uid: str | None = None,
        now: datetime | None = None,
    ) -> int:
        customer = str(customer_uid or "").strip()
        if not customer:
            return 0
        n = 0
        for row in self._all():
            if str(row.get("customer_uid") or "").strip() != customer:
                continue
            uid = str(row.get("device_uid") or "").lower()
            if exclude_device_uid and uid == exclude_device_uid.lower():
                continue
            if normalize_commercial_mode(row.get("commercial_mode")) == COMMERCIAL_PURCHASE:
                continue  # owned boxes do not affect rental tier pricing
            if derive_status(row, now=now) in _ACTIVE_STATUSES:
                n += 1
        return n

    def quote_monthly_rate(
        self,
        customer_uid: str,
        *,
        include_new_box: bool = True,
        now: datetime | None = None,
    ) -> int:
        existing = self.count_active_for_customer(customer_uid, now=now)
        count = existing + 1 if include_new_box else max(existing, 1)
        return monthly_rate_inr(count)

    def get(self, device_uid: str, *, now: datetime | None = None) -> dict[str, Any] | None:
        uid = _norm_uid(device_uid)
        with self._lock:
            row = self._find(self._all(), uid)
            return public_lease(row, now=now) if row else None

    def list(
        self,
        *,
        customer_uid: str | None = None,
        status: str | None = None,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            out = []
            for row in self._all():
                pub = public_lease(row, now=now)
                if customer_uid and str(pub.get("customer_uid") or "") != customer_uid:
                    continue
                if status and pub.get("status") != status:
                    continue
                out.append(pub)
            out.sort(key=lambda r: str(r.get("paid_until") or ""))
            return out

    def create(
        self,
        *,
        device_uid: str,
        vision_id: str,
        customer_uid: str,
        months: int = HANDOVER_MONTHS,
        payment_method: str = "cash",
        note: str = "",
        sim_msisdn: str = "",
        sim_pack_until: str | None = None,
        customer_name: str = "",
        customer_city: str = "",
        customer_state: str = "",
        customer_gstin: str = "",
        purchase_amount_inr: int | None = None,
        razorpay_payment_id: str = "",
        commercial_mode: str = COMMERCIAL_RENTAL,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        from .invoices import make_invoice_number

        uid = _norm_uid(device_uid)
        vid = _norm_vision(vision_id)
        customer = str(customer_uid or "").strip()
        if not customer:
            raise ValueError("customer_uid is required")
        mode = normalize_commercial_mode(commercial_mode)
        when = now or _utc_now()

        with self._lock:
            rows = self._all()
            if self._find(rows, uid) is not None:
                raise ValueError("lease already exists for this device_uid")

            if mode == COMMERCIAL_PURCHASE:
                months = 0
                rate = 0
                paid_until = when + timedelta(days=365 * PURCHASE_PAID_YEARS)
                grace_until = paid_until + timedelta(hours=self.grace_hours)
                amount = max(0, int(purchase_amount_inr or 0))
                pay_note = str(note or "direct purchase").strip() or "direct purchase"
                payment = {
                    "at": _iso(when),
                    "method": str(payment_method or "cash"),
                    "months": 0,
                    "amount_inr": amount,
                    "note": pay_note,
                    "razorpay_payment_id": str(razorpay_payment_id or ""),
                }
                payment["invoice_no"] = make_invoice_number(uid, payment, 0)
                lease = {
                    "device_uid": uid,
                    "vision_id": vid,
                    "customer_uid": customer,
                    "customer_name": str(customer_name or "").strip(),
                    "customer_city": str(customer_city or "").strip(),
                    "customer_state": str(customer_state or "").strip(),
                    "customer_gstin": str(customer_gstin or "").strip().upper(),
                    "commercial_mode": COMMERCIAL_PURCHASE,
                    "monthly_rate_inr": rate,
                    "paid_until": _iso(paid_until),
                    "grace_until": _iso(grace_until),
                    "status": "active",
                    "last_package_months": 0,
                    "sim_msisdn": str(sim_msisdn or ""),
                    "sim_pack_until": sim_pack_until,
                    "created_at": _iso(when),
                    "updated_at": _iso(when),
                    "payments": [payment],
                }
            else:
                months = int(months)
                if months < 1:
                    raise ValueError("months must be >= 1 for rental")
                existing = self.count_active_for_customer(customer, now=when)
                rate = monthly_rate_inr(existing + 1)
                paid_until = when + timedelta(days=30 * months)
                grace_until = paid_until + timedelta(hours=self.grace_hours)
                amount = amount_inr(rate, months)
                payment = {
                    "at": _iso(when),
                    "method": str(payment_method or "cash"),
                    "months": months,
                    "amount_inr": amount,
                    "note": str(note or ""),
                    "razorpay_payment_id": str(razorpay_payment_id or ""),
                }
                payment["invoice_no"] = make_invoice_number(uid, payment, 0)
                lease = {
                    "device_uid": uid,
                    "vision_id": vid,
                    "customer_uid": customer,
                    "customer_name": str(customer_name or "").strip(),
                    "customer_city": str(customer_city or "").strip(),
                    "customer_state": str(customer_state or "").strip(),
                    "customer_gstin": str(customer_gstin or "").strip().upper(),
                    "commercial_mode": COMMERCIAL_RENTAL,
                    "monthly_rate_inr": rate,
                    "paid_until": _iso(paid_until),
                    "grace_until": _iso(grace_until),
                    "status": "active",
                    "last_package_months": months,
                    "sim_msisdn": str(sim_msisdn or ""),
                    "sim_pack_until": sim_pack_until,
                    "created_at": _iso(when),
                    "updated_at": _iso(when),
                    "payments": [payment],
                }
            rows.append(lease)
            self._save_all(rows)
            return public_lease(lease, now=when)

    def extend(
        self,
        device_uid: str,
        *,
        months: int = 1,
        payment_method: str = "razorpay",
        note: str = "",
        razorpay_payment_id: str = "",
        amount_override_inr: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        uid = _norm_uid(device_uid)
        months = int(months)
        if months < 1:
            raise ValueError("months must be >= 1")
        when = now or _utc_now()

        with self._lock:
            rows = self._all()
            row = self._find(rows, uid)
            if row is None:
                raise KeyError("lease not found")
            if normalize_commercial_mode(row.get("commercial_mode")) == COMMERCIAL_PURCHASE:
                raise ValueError("purchase units do not take rental extensions")

            rate = int(row.get("monthly_rate_inr") or 0)
            if rate < 1:
                # Recompute from current active count for this customer.
                existing = self.count_active_for_customer(
                    str(row.get("customer_uid") or ""),
                    exclude_device_uid=uid,
                    now=when,
                )
                rate = monthly_rate_inr(existing + 1)
                row["monthly_rate_inr"] = rate

            paid = _parse_iso(row.get("paid_until")) or when
            base = paid if paid > when else when
            paid_until = base + timedelta(days=30 * months)
            grace_until = paid_until + timedelta(hours=self.grace_hours)
            amount = (
                int(amount_override_inr)
                if amount_override_inr is not None
                else amount_inr(rate, months)
            )
            payment = {
                "at": _iso(when),
                "method": str(payment_method or "razorpay"),
                "months": months,
                "amount_inr": amount,
                "note": str(note or ""),
                "razorpay_payment_id": str(razorpay_payment_id or ""),
            }
            payments = list(row.get("payments") or [])
            payments.append(payment)
            row["payments"] = payments
            row["paid_until"] = _iso(paid_until)
            row["grace_until"] = _iso(grace_until)
            row["status"] = "active"
            row["updated_at"] = _iso(when)
            self._save_all(rows)
            return public_lease(row, now=when)

    def set_status(
        self,
        device_uid: str,
        status: str,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if status not in ("active", "paused", "expired"):
            raise ValueError("status must be active, paused, or expired")
        uid = _norm_uid(device_uid)
        when = now or _utc_now()
        with self._lock:
            rows = self._all()
            row = self._find(rows, uid)
            if row is None:
                raise KeyError("lease not found")
            row["status"] = status
            row["updated_at"] = _iso(when)
            if status == "expired":
                # Force past grace so derive_status stays expired until extend.
                row["paid_until"] = _iso(when - timedelta(seconds=1))
                row["grace_until"] = _iso(when - timedelta(seconds=1))
            self._save_all(rows)
            return public_lease(row, now=when)

    def update_sim(
        self,
        device_uid: str,
        *,
        sim_msisdn: str | None = None,
        sim_pack_until: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        uid = _norm_uid(device_uid)
        when = now or _utc_now()
        with self._lock:
            rows = self._all()
            row = self._find(rows, uid)
            if row is None:
                raise KeyError("lease not found")
            if sim_msisdn is not None:
                row["sim_msisdn"] = str(sim_msisdn)
            if sim_pack_until is not None:
                row["sim_pack_until"] = sim_pack_until or None
            row["updated_at"] = _iso(when)
            self._save_all(rows)
            return public_lease(row, now=when)

    def set_last_package(
        self,
        device_uid: str,
        *,
        months: int,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        uid = _norm_uid(device_uid)
        when = now or _utc_now()
        with self._lock:
            rows = self._all()
            row = self._find(rows, uid)
            if row is None:
                raise KeyError("lease not found")
            row["last_package_months"] = max(1, int(months))
            row["updated_at"] = _iso(when)
            self._save_all(rows)
            return public_lease(row, now=when)

    def update_customer(
        self,
        device_uid: str,
        *,
        customer_name: str | None = None,
        customer_city: str | None = None,
        customer_state: str | None = None,
        customer_gstin: str | None = None,
        customer_uid: str | None = None,
        note: str | None = None,
        sim_msisdn: str | None = None,
        sim_pack_until: str | None = None,
        commercial_mode: str | None = None,
        paid_until: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Edit fleet labels / GSTIN / SIM / commercial mode / rent expiry."""
        uid = _norm_uid(device_uid)
        when = now or _utc_now()
        with self._lock:
            rows = self._all()
            row = self._find(rows, uid)
            if row is None:
                raise KeyError("lease not found")
            if customer_name is not None:
                row["customer_name"] = str(customer_name).strip()
            if customer_city is not None:
                row["customer_city"] = str(customer_city).strip()
            if customer_state is not None:
                row["customer_state"] = str(customer_state).strip()
            if customer_gstin is not None:
                row["customer_gstin"] = str(customer_gstin).strip().upper()
            if customer_uid is not None and str(customer_uid).strip():
                row["customer_uid"] = str(customer_uid).strip()
            if note is not None:
                row["note"] = str(note).strip()
            if sim_msisdn is not None:
                row["sim_msisdn"] = str(sim_msisdn).strip()
            if sim_pack_until is not None:
                row["sim_pack_until"] = sim_pack_until or None
            if commercial_mode is not None:
                mode = normalize_commercial_mode(commercial_mode)
                row["commercial_mode"] = mode
                if mode == COMMERCIAL_PURCHASE:
                    row["monthly_rate_inr"] = 0
                    paid = when + timedelta(days=365 * PURCHASE_PAID_YEARS)
                    row["paid_until"] = _iso(paid)
                    row["grace_until"] = _iso(
                        paid + timedelta(hours=self.grace_hours)
                    )
                    row["status"] = "active"
            if paid_until is not None and str(paid_until).strip():
                if normalize_commercial_mode(row.get("commercial_mode")) == COMMERCIAL_PURCHASE:
                    raise ValueError("purchase units have no rent expiry")
                raw = str(paid_until).strip()
                if len(raw) == 10:
                    raw = f"{raw}T00:00:00Z"
                paid_dt = _parse_iso(raw)
                if paid_dt is None:
                    raise ValueError("paid_until must be YYYY-MM-DD or ISO timestamp")
                row["paid_until"] = _iso(paid_dt)
                row["grace_until"] = _iso(
                    paid_dt + timedelta(hours=self.grace_hours)
                )
                # Clear forced expired/paused so derive_status follows the new date.
                if str(row.get("status") or "") in ("expired", "paused"):
                    row["status"] = "active"
            row["updated_at"] = _iso(when)
            self._save_all(rows)
            return public_lease(row, now=when)

    def record_invoice_payment(
        self,
        device_uid: str,
        *,
        amount_inr: int,
        months: int = 0,
        payment_method: str = "bank_transfer",
        note: str = "",
        reference: str = "",
        extend_lease: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Record a direct-purchase or offline invoice payment on a unit."""
        from .invoices import make_invoice_number

        uid = _norm_uid(device_uid)
        amt = int(amount_inr)
        if amt < 1:
            raise ValueError("amount_inr must be >= 1")
        months = max(0, int(months))
        when = now or _utc_now()
        with self._lock:
            rows = self._all()
            row = self._find(rows, uid)
            if row is None:
                raise KeyError("lease not found")
            pays = list(row.get("payments") or [])
            payment = {
                "at": _iso(when),
                "method": str(payment_method or "bank_transfer").strip(),
                "months": months,
                "amount_inr": amt,
                "note": str(note or "tax invoice").strip(),
                "razorpay_payment_id": str(reference or "").strip(),
            }
            payment["invoice_no"] = make_invoice_number(uid, payment, len(pays))
            # If the sole initial purchase placeholder had ₹0, replace it cleanly.
            if (
                len(pays) == 1
                and int(pays[0].get("amount_inr") or 0) == 0
                and int(pays[0].get("months") or 0) == 0
                and months == 0
            ):
                payment["invoice_no"] = make_invoice_number(uid, payment, 0)
                pays = [payment]
            else:
                pays.append(payment)
            row["payments"] = pays
            if extend_lease and months >= 1 and normalize_commercial_mode(row.get("commercial_mode")) != COMMERCIAL_PURCHASE:
                paid = _parse_iso(row.get("paid_until")) or when
                base = paid if paid > when else when
                paid_until = base + timedelta(days=30 * months)
                row["paid_until"] = _iso(paid_until)
                row["grace_until"] = _iso(paid_until + timedelta(hours=self.grace_hours))
                row["status"] = "active"
                row["last_package_months"] = months
            row["updated_at"] = _iso(when)
            self._save_all(rows)
            return public_lease(row, now=when)
