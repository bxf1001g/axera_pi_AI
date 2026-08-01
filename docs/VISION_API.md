# Vision Node REST API (contract)

**Version:** 0.1 (draft)  
**Owner:** Vision agent implements · Mobile agent consumes · Admin references IDs only  
**Base URL (hotspot):** `http://192.168.4.1`  
**Base URL (farm LAN):** `http://{ip}` or `http://{VN-id}.local`

All `/api/*` routes require header after pairing:

```
Authorization: Bearer <session_token>
```

Token returned by `POST /api/pair/complete`.

---

## Pairing & session

### `POST /api/pair/validate`

Body: `{ "vision_id": "VN-A3F29C10", "pairing_code": "TXE1-7K2M" }`

Response `200`: `{ "ok": true }`  
Response `401`: `{ "ok": false, "error": "invalid_code" }`

### `POST /api/pair/complete`

Body: `{ "vision_id": "VN-A3F29C10", "operator_name": "Raj" }`

Response `200`:

```json
{
  "session_token": "uuid",
  "vision": { "id": "VN-A3F29C10", "model": "ThunderXe1", "camera_count": 2 }
}
```

---

## Guns (LoRa-backed)

### `GET /api/guns/discovered`

Guns heard via LoRa HELLO in last 30 seconds (not yet bound).

```json
{
  "guns": [
    { "id": "GN-0042B1A2", "rssi": -67, "last_seen_sec": 2, "bound": false }
  ]
}
```

### `POST /api/guns/pair`

Body: `{ "gun_id": "GN-0042B1A2" }`

Response `200`: `{ "gun_id": "GN-0042B1A2", "slot": 0 }`  
Sends LoRa BIND. Max 8 guns.

### `DELETE /api/guns/{gun_id}`

Unbind gun, free slot.

### `GET /api/guns`

Bound guns with full state.

```json
{
  "guns": [
    {
      "id": "GN-0042B1A2",
      "slot": 0,
      "locked": true,
      "tested": true,
      "rssi": -67,
      "last_seen_sec": 1,
      "params": { "pf": 15000, "gf": 350, "gp": 6, "gg": 100, "sd": 0, "sk": 500, "sr": 3, "sg": 300, "ex": 15000, "cd": 5000 }
    }
  ]
}
```

### `POST /api/guns/{gun_id}/params`

Body: gun params object (same keys as above). Pushes LoRa PARAM if bound.

### `POST /api/guns/{gun_id}/lock`

Lock params on vision + gun.

### `POST /api/guns/{gun_id}/unlock`

Unlock for editing.

### `POST /api/guns/{gun_id}/test-fire`

Execute LoRa FIRE to gun slot. Response: `{ "message": "Sequence started on GN-..." }`

---

## Dashboard

### `GET /api/status`

```json
{
  "armed": true,
  "fps": 12.4,
  "detections": 3,
  "camera_ok": true,
  "cooldown_ok": true,
  "last_fire_age_sec": 45.2,
  "network": {
    "sta_connected": true,
    "sta_ssid": "FarmWiFi",
    "sta_ip": "192.168.1.42",
    "ap_ssid": "axonyx"
  }
}
```

### `POST /api/arm`

Body: `{ "v": true }` or query `?v=true`

### `POST /api/stop`

Emergency LoRa STOP (all guns).

### `GET /api/events?limit=50`

```json
{ "events": ["[12:01:03] Test fire GN-0042", "[12:00:58] Bird confirmed CAM1"] }
```

### `GET /stream?cam=1`

MJPEG multipart stream with YOLO overlay. `cam=1|2`.

---

## Farm WiFi (optional, phase 1b)

### `GET /api/wifi/scan`

```json
{ "networks": [{ "ssid": "FarmWiFi", "rssi": -55, "secure": true }] }
```

### `POST /api/wifi/connect`

Body: `{ "ssid": "FarmWiFi", "password": "..." }`

Response `200`: `{ "ip": "192.168.1.42", "hostname": "VN-A3F29C10.local" }`

### `GET /api/network/status`

Same `network` block as in `/api/status`.

### `DELETE /api/wifi/sta`

Forget farm WiFi credentials.

---

## Change process

1. Propose edit in this file (Vision agent owns the PR).
2. Mobile agent updates `HttpThunderApi` to match.
3. Note change in `docs/agents/STATUS.md`.

**Do not change response field names without updating this doc first.**
