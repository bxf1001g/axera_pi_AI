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
Exceptions (no auth): `GET /api/device`, `GET /api/health`, and the pairing routes.

### `GET /api/device` — no auth

```json
{
  "vision_id": "VN-A3F29C10",
  "device_uid": "8f3c1e2a-4b55-4d10-9c1a-0e7b2d91aa10",
  "model": "ThunderXe1",
  "camera_count": 1,
  "pairing_required": true,
  "ap_ssid": "axonyx",
  "ap_ip": "192.168.4.1"
}
```

`vision_id` is the short label used by pairing and the phone UI (`VN-` + 8 hex).
`device_uid` is a UUID assigned once at factory flash and never reused — use this
as the cloud / fleet primary key. Older images omit `device_uid` (empty or absent).
`ap_ssid` / `ap_ip` are the Cubie’s own WiFi hotspot (phone joins `axonyx`, then
opens `http://192.168.4.1`). Pairing code is **not** in this payload.

---

## Pairing & session

### `POST /api/pair/validate`

Body: `{ "vision_id": "VN-A3F29C10", "pairing_code": "TXE1-7K2M" }`

Response `200`: `{ "ok": true, "pair_ticket": "<one-time>" }`  
Response `401`: `{ "ok": false, "error": "invalid_code" }`

`pair_ticket` is single-use and expires in 60 seconds. `POST /api/pair/complete` must send that same ticket. A different phone on the LAN cannot complete just because this call succeeded.

### `POST /api/pair/complete`

Body: `{ "vision_id": "VN-A3F29C10", "operator_name": "Raj", "pair_ticket": "<from validate>" }`

Response `403`: `{ "error": "pairing_not_validated" }` when the ticket is missing, used, or expired.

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

Body: `{ "gun_id": "GN-0042B1A2", "slot": 0, "manual": true }`  
`slot` is optional. If set, bind to that firmware slot (must match `-DGUN_SLOT` from factory flash). A stale occupant of the slot is displaced; a gun still sending HELLO on that slot returns `409`. `manual` is optional. When true, the gun stays saved even if the Cubie radio does not finish the bind transmission.

Response `200`: `{ "gun_id": "GN-0042B1A2", "slot": 0, "bind_ack": true }`  
Sends LoRa BIND. Max 8 guns. `bind_ack` is `false` when the gun stays silent or, on a manual add, when the Cubie radio does not transmit. FIRE still addresses the saved slot. `500 lora_bind_failed` when the radio fails and `manual` is not set.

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

Body: gun params object (same keys as above). Always writes `~/.axonyx/guns.json` on the Cubie first.

Makerfabs firmware ACKs FIRE/TEST only, so LoRa PARAM usually gets no ACK. That must **not** fail the save — timings ride inside the next FIRE packet.

Response `200`: `{ "ok": true, "params": { ... }, "lora_ok": true|false }`  
`lora_ok: false` also includes `warning` (Cubie still stored the values).  
Response `403`: `{ "error": "locked" }`

### `POST /api/guns/{gun_id}/lock`

Lock params on vision + gun.

### `POST /api/guns/{gun_id}/unlock`

Unlock for editing.

### `POST /api/guns/{gun_id}/test-fire`

Execute LoRa FIRE to gun slot. Response: `{ "message": "Sequence started on GN-..." }`

### `POST /api/guns/{gun_id}/test-actuator`

Bench pulse of one Makerfabs relay. Body: `{ "channel": "pump"|"valve"|"spark", "ms": 1500 }`.
`ms` is clamped 200–4000 on the gun. Requires gun firmware that understands TEST (0x03).
Response: `{ "message": "pump pulse 1500ms on GN-...", "channel": "pump", "ms": 1500 }`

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
  "birds_today": 12,
  "fires_today": 3,
  "snapshots_today": 12,
  "reacquired_today": 2,
  "count_day": "2026-08-19",
  "sweep": {
    "dwell_sec": 20,
    "motion_track": true,
    "target_small_birds": false,
    "small_birds_sensitivity": "medium",
    "state": "watching",
    "detection_held": false,
    "error": null
  },
  "network": {
    "sta_connected": true,
    "sta_ssid": "FarmWiFi",
    "sta_ip": "192.168.1.42",
    "ap_ssid": "axonyx",
    "ap_active": true,
    "ap_ip": "192.168.4.1"
  },
  "soc_temp_c": 58.3,
  "thermal_state": "ok",
  "lease": {
    "enrolled": true,
    "status": "active",
    "paid_until": "2027-01-12T10:00:00Z",
    "grace_until": "2027-01-13T10:00:00Z",
    "allow_fire": true,
    "device_uid": "671e9985-e752-4e72-abf8-8af108f53df9",
    "vision_id": "VN-495593B1"
  }
}
```

`soc_temp_c` / `thermal_state` are additive and match `/api/health`. The state is `ok`, `warm` (inference slowed), or `hot` (inference and firing paused). Both are `null` on images without the heat guard.

`lease` is additive (rental). `status` is `unenrolled` | `active` | `grace` | `expired` | `paused`. No lease file → `unenrolled` and `allow_fire` true. When enrolled and past grace (or paused), ARM / test-fire return `403` `{ "error": "lease_expired", "lease": … }` and auto-fire does not shoot. See `docs/LEASE_API.md`.

### `GET /api/lease` / `POST /api/lease`

Auth required. GET returns `{ "lease": … }`. POST body is the cloud lease fields (`paid_until` required); writes `~/.axonyx/lease.json`. MQTT commands `lease` / `lease_update` map here.

`sweep` is present on every status. `dwell_sec` is `0` (off), `10`, `20`, or `30`. Default is `20`. `state` is `watching`, `turning`, `holding`, `manual`, or `off`. `detection_held` is true while the head is moving and for two seconds after it stops, so the turn cannot become a false bird. `holding` means a confirmed bird paused the sweep.

### `POST /api/camera/sweep`

Auth required. Body: `{ "dwell_sec": 20, "motion_track": true, "target_small_birds": false, "small_birds_sensitivity": "medium" }`. `dwell_sec` must be 0, 10, 20, or 30. `motion_track`, `target_small_birds`, and `small_birds_sensitivity` may be omitted; an omitted field keeps the stored value. The Cubie stores this in `~/.axonyx/sweep.json` and keeps sweeping if the phone disconnects. Response `200` is the same `sweep` object. Response `400` if `dwell_sec` is not one of those four values, either flag is present and not a boolean, or `small_birds_sensitivity` is present and not `low` / `medium` / `high`.

`motion_track` is always on. A body value of false is accepted and stored as true. The gun confirms a bird by following its movement, so a still glare is not a fire. The phone does not show a switch for this.

`target_small_birds` defaults to false. When false the gun fires only on class 0 `bird`. When true it also fires on class 2 `unwanted_birds` (the small birds in the training set). Classes `flocks`, `crows`, and `idle_bird` never fire.

`small_birds_sensitivity` defaults to `medium`. It only changes auto-fire spacing when the frame has small birds and no class 0 `bird`. Low waits at least 10 minutes between those fires, medium 5 minutes, high 2 minutes. A class 0 `bird` still uses the normal gun cooldown (about 30 seconds). The phone shows Low / Medium / High when Target Small Birds is on.

### `POST /api/camera/ptz`

Auth required. Body: `{ "pan": -0.45, "tilt": 0 }`. Each value is clamped to -1..1. A press moves the TP-Link for a short moment, pauses the sweep for about 8 seconds, and holds detection for the move plus two seconds. Tilt is allowed here. The automatic sweep itself only pans. Response `200` is the `sweep` object. Response `409`: `{ "error": "camera_ptz_unavailable" }` when thunder is not on an RTSP camera.

### `GET /api/health` — no auth

Liveness for the on-device stall watchdog and for field triage over SSH. Read-only
and unauthenticated by design so recovery never depends on a valid session.

`GET /api/device` only proves Flask is answering; the detect→fire pipeline can be
dead while HTTP still returns 200. Judge liveness on `ok`, which requires
`camera_ok` **and** a `frame_age_sec` within `stall_timeout_sec`.

```json
{
  "ok": true,
  "vision_id": "VN-61D97D3D",
  "camera_ok": true,
  "camera_error": false,
  "frame_age_sec": 0.1,
  "detect_alive": true,
  "restarts": 0,
  "last_error": null,
  "armed": true,
  "fps": 3.4,
  "detections": 0,
  "lora_ready": true,
  "uptime_sec": 23,
  "stall_timeout_sec": 20.0,
  "camera_source": "usb",
  "soc_temp_c": 62.4,
  "thermal_state": "ok"
}
```

`camera_source` is additive: `usb`, `imx415` / `csi`, or `rtsp` (CCTV). Older images omit it.

- `frame_age_sec` — seconds since the last decoded frame; `null` before the first.
- `restarts` — times the detection pipeline rebuilt itself since process start. A
  climbing value means a recurring camera or detector fault worth investigating.
- `last_error` — reason for the most recent pipeline rebuild.
- `soc_temp_c` / `thermal_state` (additive) — hottest SoC sensor and the heat guard
  state. The kernel powers the board off at 110 °C. `warm` (≥ 80 °C) slows
  inference. `hot` (≥ 92 °C) stops inference and therefore firing until the SoC is
  back under 78 °C. `soc_temp_c` is `null` where no sensor is readable.

`GET /api/status` also includes today's unique-bird census (additive; older
images omit these). `birds_today` increments once per confirmed track ID. A
short miss that the tracker re-attaches on the same flight path does **not**
increment.

### `GET /api/counts`

Auth required. Same census fields as `/api/status`, plus:

```json
{
  "birds_today": 12,
  "birds_90d": 340,
  "fires_90d": 18,
  "history": [
    {"day": "2026-08-19", "birds": 12, "fires": 2, "snapshots": 12, "reacquired": 4}
  ],
  "recent": [],
  "disk_free_bytes": 23948873728,
  "disk_total_bytes": 30959538176,
  "captures_bytes": 6500000,
  "frame_keep_days": 90,
  "history_days": 90
}
```

Day totals are stored on the Cubie for 90 days. JPEG frames live under
`~/.axonyx/captures/YYYY-MM-DD/` on the **SD card** (not RAM). At most 1200
JPEGs are saved per India day (UTC+5:30). The day changes at midnight India time.
`ts` on each photo includes that offset. Birds after the photo cap are counted with no new photo.
Oldest day folders are deleted if free space falls below 3 GB or captures exceed 8 GB.

### `GET /api/captures?limit=40`

Optional `?day=YYYY-MM-DD` lists that day's files. `{ "captures": [ { "file", "track_id", "conf", "box", "boxes", "ts", "day" } ] }`. `box` is the bird that was counted. `boxes` is every bird visible in that frame (`{ "box", "conf", "track_id" }`). Older photos have only `box`.

### `GET /api/captures/{filename}`

Auth required. JPEG (raw frame, no overlay) or sidecar `.json`. Filename only
(`[A-Za-z0-9._-]+`). Frames live on the Cubie at `~/.axonyx/captures/YYYY-MM-DD/`.

### `GET /api/timer-fire`

Auth required. The schedule lives on the device (`~/.axonyx/timer_fire.json`) and keeps firing after the phone disconnects. Shortest gap is 2 minutes. `interval_min` of `0` is off.

```json
{
  "interval_min": 2,
  "gun_id": "GN-0042",
  "hold": false,
  "enabled": true,
  "next_fire_epoch": 1700000000,
  "last_fire_epoch": null,
  "seconds_until": 95,
  "last_error": "",
  "min_minutes": 2
}
```

`hold` is true after an emergency stop. The timer stays saved but does not fire until the device is armed again. It also waits while the device is disarmed or too hot.

### `POST /api/timer-fire`

Auth required. Body may include any of `interval_min` (0 or 2–180), `gun_id`, and `hold`. Response `200` is the same object as GET. Response `400` if the interval is under 2 minutes or the gun id is not a `GN-` id.

### `POST /api/arm`

Body: `{ "v": true }` or query `?v=true`

Response `403` `{ "error": "lease_expired", "armed": false, "lease": … }` when arming is refused because the rental lease is past grace.

### `POST /api/stop`

Emergency LoRa STOP (all guns).

### `GET /api/events?limit=50`

```json
{ "events": ["[12:01:03] Test fire GN-0042", "[12:00:58] Bird confirmed CAM1"] }
```

### `GET /stream?cam=1`

MJPEG multipart stream with YOLO overlay. `cam=1|2`.

### Field bench UI (`/ui/`)

`GET /ui/` serves the React field bench (prebuilt `radxa/webui/dist` on the Cubie).
Same `/api/*` contract as the phone app. Pairing code is entered once in the
browser and stored in `localStorage`.

`GET /` still returns the JSON index for API clients. Browsers that send
`Accept: text/html` are redirected to `/ui/`.

---

## Farm WiFi (optional, phase 1b)

Phone stays on the `axonyx` hotspot while provisioning. Auth required on all
routes below (pair first — same `Bearer` session as guns).

### `GET /api/wifi/scan`

Optional `?rescan=0` reuses cached results without touching the radio.

```json
{ "networks": [{ "ssid": "FarmWiFi", "signal": 78, "rssi": -45, "secure": true }] }
```

`signal` is 0–100 (% from NetworkManager); `rssi` is approximate dBm derived
from it. Empty SSIDs (hidden networks) are omitted — join those by manual entry.

Response `503` with `{ "manual_entry": true }` means the radio is in AP mode and
refused to scan. The app must then offer a manual SSID + password form instead
of blocking setup.

### `POST /api/wifi/connect` — async, `202`

Body: `{ "ssid": "FarmWiFi", "password": "..." }`
Empty `password` means an open network. `ssid` 1–32 chars, password empty or
8–64 chars, else `400`.

Response `202` (returned immediately, while the AP is still up):

```json
{ "accepted": true, "state": "connecting", "ssid": "FarmWiFi" }
```

The Cubie joins in a background thread ~2 s later so this response flushes
first. `409` means a join is already in flight. The password is never logged
and is stored only in the root-only NetworkManager profile `axonyx-sta`
(`~/.axonyx/wifi_sta.json` keeps state, never the PSK).

Poll the outcome with `GET /api/wifi/status`. On failure the Cubie brings the
`axonyx` AP back up automatically — the unit is never left without a way in.

### `GET /api/wifi/status`

```json
{
  "state": "connecting",
  "ssid": "FarmWiFi",
  "ip": null,
  "hostname": "VN-A3F29C10.local",
  "error": null,
  "ap_active": true,
  "ap_concurrent": null,
  "updated_at": 1726050000.0
}
```

`state`: `idle` | `connecting` | `connected` | `failed`. When `connected`, `ip`
is the farm-LAN address the phone should use after joining the same farm WiFi.
`ap_concurrent` reports whether this chip held AP+STA at once (`false` on most
single-radio boards → STA-only while joined; reboot with the farm AP gone
restores the hotspot via `setup_axonyx_hotspot.sh`, which skips AP bring-up
while `axonyx-sta` is active).

### `GET /api/network/status`

Same `network` block as in `/api/status`, plus additive `sta_state` / `sta_error`
mirroring the join state file:

```json
{
  "sta_connected": true,
  "sta_ssid": "FarmWiFi",
  "sta_ip": "192.168.1.42",
  "sta_state": "connected",
  "sta_error": null,
  "ap_ssid": "axonyx",
  "ap_active": false,
  "ap_ip": null
}
```

### `DELETE /api/wifi/sta`

Forget farm WiFi credentials (deletes the `axonyx-sta` profile) and restore the
hotspot. Response: `{ "ok": true, "ap_restored": true }`.

---

## Change process

1. Propose edit in this file (Vision agent owns the PR).
2. Mobile agent updates `HttpThunderApi` to match.
3. Note change in `docs/agents/STATUS.md`.

**Do not change response field names without updating this doc first.**
