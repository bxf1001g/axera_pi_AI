# Thunder XE1 — Lease API (cloud)

Cloud source of truth for rental. Cubie fire gate and Razorpay come next.
Contract matches `docs/COMMERCIAL_ARCHITECTURE.md` §11.

## Store

- Live file: `/etc/axonyx/leases.json` on the AWS box (override with `LEASE_STORE`)
- Durable mirror: Firestore collection `leases/{device_uid}` in project `thunder-xe1`
  (Admin SDK on EC2). If the EC2 disk is empty on boot, billing restores from Firestore.
- One lease per Cubie, keyed by `device_uid` (UUID)
- Code: `cloud/billing/`
- Firebase Hosting admin UI does **not** write Firestore directly — it calls the billing API

## Price rules

| Active boxes on customer account | Monthly INR (incl. tax) |
|----------------------------------|-------------------------|
| 1 | 9,500 |
| 2+ | 9,000 each |

Handover default: **2 months** (`months=2`). Grace after `paid_until`: **24 hours**.

## Auth

Admin routes need:

```
Authorization: Bearer <LEASE_ADMIN_TOKEN>
```

Phone routes under `/billing/quote`, `/billing/create-order`, `/billing/confirm`, `/billing/sync-order`, and `/billing/push-lease` need a Firebase ID token instead. `GET /billing/lease/{device_uid}` stays open for the Cubie and returns only the signed `cubie` envelope. See the phone table below.

## Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Liveness |
| GET | `/pricing/quote?customer_uid=` | Monthly + handover amount for next box |
| GET | `/leases` | List (`?customer_uid=` `?status=`) |
| GET | `/leases/{device_uid}` | One lease |
| GET | `/payments` | Unified payment history & GST invoice URLs across all units |
| GET | `/alerts` | M2M SIM pack & rental expiry alerts (`<=14d` / unset / expired) |
| POST | `/leases` | Create (rental handover or direct purchase) |
| POST | `/leases/{device_uid}/extend` | Add months after payment |
| POST | `/leases/{device_uid}/invoice` | Issue custom / direct-purchase GST Tax Invoice |
| POST | `/leases/{device_uid}/status` | `{ "status": "paused"\|"expired"\|"active" }` |
| POST | `/leases/{device_uid}/sim` | `{ "sim_msisdn", "sim_pack_until" }` |
| GET | `/billing/invoice/{device_uid}/{payment_key}?token=…` | Printable A4 GST Tax Invoice (`&format=json` for mobile sheet) |

### Create body

```json
{
  "device_uid": "671e9985-e752-4e72-abf8-8af108f53df9",
  "vision_id": "VN-495593B1",
  "customer_uid": "firebase-or-ops-customer-id",
  "customer_name": "Ravi",
  "customer_city": "Nellore",
  "commercial_mode": "rental",
  "months": 2,
  "payment_method": "cash",
  "note": "pond handover",
  "sim_msisdn": "",
  "sim_pack_until": null
}
```

`commercial_mode`: **`rental`** (default) or **`purchase`**.

| Mode | Meaning |
|------|---------|
| `rental` | Take advance months (default 2), then app recharge; Cubie blocks fire when past grace |
| `purchase` | Customer owns the unit; no rent clock / Checkout; fire stays allowed (ops can still pause) |

### Lease object

```json
{
  "device_uid": "…",
  "vision_id": "VN-…",
  "customer_uid": "…",
  "monthly_rate_inr": 9500,
  "paid_until": "2027-01-12T10:00:00Z",
  "grace_until": "2027-01-13T10:00:00Z",
  "status": "active",
  "sim_msisdn": "",
  "sim_pack_until": null,
  "created_at": "…",
  "updated_at": "…",
  "payments": [
    {
      "at": "…",
      "method": "cash",
      "months": 2,
      "amount_inr": 19000,
      "note": "pond handover",
      "razorpay_payment_id": ""
    }
  ]
}
```

`status` on read is derived: `active` → `grace` → `expired`, unless forced `paused` / `expired`.

## Run (local)

```bash
set LEASE_ADMIN_TOKEN=dev-secret
set LEASE_STORE=%USERPROFILE%\.axonyx\leases.json
set LEASE_BIND=127.0.0.1
set LEASE_PORT=8093
python -m cloud.billing
```

## Cubie gate (implemented)

| Piece | Path |
|-------|------|
| Local lease file | `~/.axonyx/lease.json` |
| Guard | `radxa/lease_guard.py` |
| HTTP | `GET/POST /api/lease`, `lease` on `GET /api/status` |
| MQTT | `lease` (GET), `lease_update` (POST body = lease fields) |
| Fire block | ARM, test-fire, detection auto-fire; timer uses test-fire |

**Missing lease file = allow** (box not enrolled yet). Present + past grace / paused = refuse fire (`403` `lease_expired`).

Cloud → Cubie payload helper: `cloud.billing.cubie_lease_payload(lease)`.

Example MQTT command:

```json
{
  "id": "1",
  "cmd": "lease_update",
  "args": {
    "device_uid": "671e9985-e752-4e72-abf8-8af108f53df9",
    "vision_id": "VN-495593B1",
    "paid_until": "2027-01-12T10:00:00Z",
    "grace_until": "2027-01-13T10:00:00Z",
    "status": "active",
    "monthly_rate_inr": 9500
  }
}
```

## Admin UI (local)

```bash
python admin/app.py
```

http://127.0.0.1:8094/ — create lease (cash / UPI / Razorpay payment link), list leases, optional push to Cubie `/api/lease`.

## Phone billing + webhook

**Production (AWS EC2):** `https://billing.axonyxquantum.com` → nginx → `127.0.0.1:8093` (`axonyx-billing.service`). Fallback path still on `https://signal.axonyxquantum.com/billing/…`. Store `/etc/axonyx/leases.json`. Keys `/etc/axonyx/razorpay.env` + MQTT `/etc/axonyx/remote.env`. Deploy: `cloud/billing/deploy/`.

**Local bench:**

```bash
set LEASE_STORE=%USERPROFILE%\.axonyx\leases.json
python -m cloud.billing
```

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/billing/lease/{device_uid}` | Cubie: none (signed `cubie` envelope only). Phone: `Authorization: Bearer <Firebase ID token>` and ownership | Lease snapshot. Unauthenticated callers do not receive receipts or invoice URLs. |
| GET | `/billing/quote` | Firebase ID token. `device_uid` also needs ownership | Amount for months. `customer_uid` is the token uid. |
| POST | `/billing/create-order` | Firebase ID token + ownership | Razorpay order. Server sets `customer_uid` from the token. |
| POST | `/billing/confirm` | Firebase ID token. Order notes `customer_uid` must match | App success callback (Razorpay signature still required) |
| POST | `/billing/sync-order` | Firebase ID token. Order notes `customer_uid` must match | Recover lease when Checkout erred after capture (`{ "order_id" }`) |
| POST | `/billing/push-lease` | Firebase ID token + ownership | Re-send MQTT `lease_update` for `{ "device_uid" }` |
| POST | `/billing/webhook/razorpay` | signature | Auto-extend on `payment.captured` |

Phone ownership: the lease `customer_uid` is already that Firebase uid, or the request header `X-Axonyx-Pairing` matches the factory registry code for the device. Do not log that header. Webhook signature checks are unchanged. Deploy `cloud/billing` before the store build calls these routes.

After pay / confirm / webhook / sync: billing publishes MQTT `lease_update` to `axonyx/v1/{device_uid}/cmd` and waits briefly for Cubie ack.

Thunder app: Settings → **Subscription**. Default billing URL `https://billing.axonyxquantum.com`. Razorpay webhook URL:

`https://billing.axonyxquantum.com/billing/webhook/razorpay`

Event: `payment.captured`. Secret = same `RAZORPAY_WEBHOOK_SECRET` as in `razorpay.env`.

## Admin UI

**Production:** https://thunder-xe1.web.app (Firebase Hosting). Google sign-in; only `bxf1001@gmail.com`. Calls AWS admin APIs with the Firebase ID token.

Local fallback: `python admin/app.py` → http://127.0.0.1:8094/ with `LEASE_ADMIN_TOKEN`.

## Live Razorpay / ₹5 smoke test

See `cloud/billing/deploy/SWITCH_TO_LIVE.md`. `BILLING_AMOUNT_OVERRIDE_INR` forces Checkout amount (currently 5 on AWS).
