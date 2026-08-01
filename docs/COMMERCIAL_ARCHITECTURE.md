# Axonyx Thunder — Commercial Architecture

Distributed bird repellent: **Vision Node** (WiFi + LoRa + cameras) + **Actuator Guns** (LoRa only) + **Mobile App** (operator UI) + **Admin Panel** (manufacturing & fleet).

---

## 1. Connectivity model (two modes)

Every vision node supports **two independent network paths**. Farmers use whichever fits the site.

| Mode | When | Phone connects via | Live cameras | Gun status | Internet required |
|------|------|-------------------|--------------|------------|-------------------|
| **Hotspot (default)** | No farm WiFi, remote ponds | SSID `axonyx` → `192.168.4.1` | Yes (local MJPEG) | Yes (local REST) | No |
| **Farm WiFi (optional)** | Pond/site has WiFi | Same LAN IP or mDNS | Yes (LAN MJPEG) | Yes (LAN REST) | Only if remote off-site access desired |

LoRa to guns works **identically in both modes**. WiFi only changes how the phone (and optional cloud) reach the vision node.

```mermaid
flowchart TB
  subgraph optional [Optional — Farm WiFi]
    Router[Farm WiFi Router]
    Internet((Internet))
  end

  subgraph always [Always — Vision Node]
    VN[Vision Node<br/>AP: axonyx + STA: farm WiFi]
    LoRa[LoRa radio]
  end

  Phone[Mobile App]
  GN1[GN-xxxx]
  GN2[GN-xxxx]
  Cloud[Axonyx Cloud / Admin]

  Phone -->|hotspot OR same LAN| VN
  VN --> LoRa
  LoRa --> GN1
  LoRa --> GN2
  VN -. optional STA .-> Router
  Router -. optional .-> Internet
  Internet -. optional sync .-> Cloud
```

### Design rules

1. **Setup always starts on hotspot** — operator joins `axonyx`, pairs vision, discovers guns. Farm WiFi is configured *after* basic pairing (optional step).
2. **AP stays available** — even when connected to farm WiFi, keep a fallback AP (or AP+STA concurrent if chipset allows) so field techs can always recover a unit.
3. **No LoRa on phone** — guns are never visible to the phone directly; only via vision REST API.
4. **Offline-first** — hotspot mode must work with zero internet. Farm WiFi is an enhancement, not a dependency.

---

## 2. Device identity & admin panel

### ID scheme

| Device | Format | Example | QR on label |
|--------|--------|---------|-------------|
| Vision Node | `VN-` + 8 hex (MCU UID) | `VN-A3F29C10` | Yes — mobile scans at setup |
| Actuator Gun | `GN-` + 8 hex | `GN-0042B1A2` | Admin/inventory only — **not** mobile scan |

### QR payload (vision label)

```json
{"v":1,"type":"vision","id":"VN-A3F29C10","model":"ThunderXe1"}
```

### Secrets (never in QR)

| Secret | Purpose |
|--------|---------|
| Pairing code | Authorize mobile to configure this vision node |
| LoRa AES key | Per-site encrypted FIRE/STOP/HELLO (derived at deployment) |

### Admin panel scope

- Register devices at manufacturing, print labels
- Assign vision + guns to customer **Site**
- Generate pairing codes and deployment bundles
- Optional fleet dashboard when vision syncs to cloud

---

## 3. LoRa mesh (vision ↔ guns)

Mobile does not scan gun QR. Guns **beacon**; vision **lists**; mobile **approves**.

| LoRa cmd | Code | Direction | Purpose |
|----------|------|-----------|---------|
| HELLO | `0x10` | Gun → Vision | "I am GN-xxxx, RSSI, bound/unbound" |
| BIND | `0x11` | Vision → Gun | Assign slot 0–7 to this vision |
| PARAM | `0x12` | Vision → Gun | Push timing params |
| FIRE | `0x01` | Vision → Gun | Fire **target slot** (extend current protocol) |
| STOP | `0x02` | Vision → all | Emergency stop |
| ACK | `0x13` | Gun → Vision | Confirm bind / fire / error |

### Vision REST (mobile talks here)

```
GET  /api/guns/discovered      # HELLO list (last 30s)
POST /api/guns/pair            # { "gun_id": "GN-..." }
GET  /api/guns                 # bound guns + lock/test/params
POST /api/guns/{id}/test-fire
POST /api/guns/{id}/params
POST /api/guns/{id}/lock
GET  /api/status               # armed, fps, detections, cameras
GET  /stream?cam=1|2           # MJPEG with YOLO overlay
POST /api/arm                  # { "v": true|false }
```

---

## 4. Optional farm WiFi — detailed design

### 4.1 Vision node network profiles

Store on vision node (`/etc/axonyx/network.json` or SQLite):

```json
{
  "ap": {
    "ssid": "axonyx",
    "password": "thunderxe1",
    "always_on": true
  },
  "sta": {
    "enabled": false,
    "ssid": "",
    "password_enc": "",
    "dhcp": true,
    "static_ip": null,
    "connected": false,
    "last_ip": null,
    "last_connected_at": null
  },
  "mdns_hostname": "VN-A3F29C10"
}
```

**Operating states:**

| State | AP | STA | Phone URL |
|-------|----|-----|-----------|
| Factory | ON | OFF | `http://192.168.4.1` |
| Field — no farm WiFi | ON | OFF | `http://192.168.4.1` |
| Field — farm WiFi | ON (or concurrent) | ON | `http://192.168.x.x` or `http://VN-A3F29C10.local` |
| Recovery | ON | retry STA | Hotspot always reachable |

### 4.2 Mobile setup flow — add WiFi step (optional)

Insert after vision confirm (or in Settings → Network):

```
STEP · CONNECT FARM WiFi (OPTIONAL)
├── "Skip — use hotspot only"  → continue to gun discovery
└── "Connect to farm WiFi"
      ├── Scan nearby SSIDs (vision reports via GET /api/wifi/scan)
      ├── Farmer selects SSID + enters password
      ├── POST /api/wifi/connect { ssid, password }
      ├── Vision joins STA, returns { ip, hostname }
      ├── Phone saves base_url = http://{ip} or http://{hostname}.local
      └── Test: GET /api/status (show green check)
```

**Important UX copy for aqua ponds:**

> "If your pond has WiFi, connect the vision board now. You can monitor cameras and gun status from anywhere on the same network. Skip if you only use the axonyx hotspot."

### 4.3 Mobile app connection manager

Persist in app (`SharedPreferences`):

```json
{
  "vision_id": "VN-A3F29C10",
  "connection_mode": "hotspot | lan | cloud",
  "base_urls": {
    "hotspot": "http://192.168.4.1",
    "lan": "http://192.168.1.42",
    "mdns": "http://VN-A3F29C10.local"
  },
  "preferred_base_url": "http://192.168.1.42"
}
```

**Dashboard open logic:**

1. If `preferred_base_url` set → try `GET /api/status` (2s timeout)
2. Else try mDNS `VN-{id}.local`
3. Else try hotspot `192.168.4.1`
4. If all fail → prompt "Join axonyx WiFi or check farm network"

This lets a farmer open the app at home on the **same farm WiFi** without switching to the hotspot.

### 4.4 What farmers get on farm WiFi

| Feature | Endpoint | Notes |
|---------|----------|-------|
| Live CAM1/CAM2 | `GET /stream?cam=1` | MJPEG; same as hotspot |
| YOLO detections overlay | baked in stream | From `bird_detector.py` |
| Detection stats | `GET /api/status` | fps, confirmed_birds, armed |
| Gun list + status | `GET /api/guns` | locked, tested, last_seen, RSSI |
| Arm / disarm | `POST /api/arm` | |
| Manual test fire | `POST /api/guns/{id}/test-fire` | |
| Event log | `GET /api/events` | fires, detections, errors |

All of this already maps to the Thunder dashboard; only `base_url` discovery changes.

### 4.5 mDNS discovery (LAN)

Vision advertises on join:

```
_http._tcp.local  →  VN-A3F29C10._axonyx._tcp.local  port 80
```

Mobile (Bonjour / NSD on Android) resolves hostname without typing IP.

### 4.6 Optional cloud path (future — off-site)

If farm WiFi has internet, vision may optionally register:

```
POST https://fleet.axonyx.io/api/nodes/heartbeat
{ vision_id, lan_ip, firmware, guns_summary, uptime }
```

Admin panel shows online/offline. Mobile can use cloud relay **only if customer opts in** — not required for v1.

---

## 5. Security — farm WiFi

| Risk | Mitigation |
|------|------------|
| Vision on shared farm LAN | mTLS or token header on all `/api/*` (pairing establishes token) |
| WiFi password stored on vision | Encrypt at rest with device unique key |
| Stream snooping on LAN | Optional `/stream` auth token; rate limit |
| Remote exposure | No port-forwarding by default; cloud relay uses outbound-only connection |

Pairing-established **session token** (stored on phone + vision):

```
Authorization: Bearer <token from POST /api/pair/complete>
```

---

## 6. Mobile screen map (full commercial)

| Step | Screen | Required |
|------|--------|----------|
| 1 | WiFi guide (join axonyx) | Yes |
| 2 | Scan vision QR | Yes |
| 3 | Pairing secret | Yes |
| 4 | Operator name | Yes |
| 5 | Vision confirm | Yes |
| **5b** | **Connect farm WiFi (optional)** | **No** |
| 6 | Discover guns (LoRa list) | Yes |
| 7 | Configure + test fire FAB | Yes |
| 8 | Dashboard | Yes |

Settings (post-setup):

- Network → change farm WiFi / forget / test connection
- Reconfigure guns
- Reset wizard

---

## 7. Vision node implementation checklist

### Network daemon (`axonyx-network` or systemd service)

- [ ] Host AP `axonyx` (always)
- [ ] `wpa_supplicant` STA profile from saved credentials
- [ ] AP+STA concurrent mode (verify Axera WiFi chipset)
- [ ] mDNS responder (Avahi)
- [ ] REST: `GET /api/wifi/scan`, `POST /api/wifi/connect`, `GET /api/network/status`, `DELETE /api/wifi/sta`

### Flask API extensions

- [ ] Gun discovery / pair / multi-slot LoRa
- [ ] `/api/status` includes `network: { sta_connected, ip, ssid }`
- [ ] `/api/events` for dashboard log
- [ ] Session token after pairing

### Firmware

- [ ] HELLO beacon, BIND, slot-filtered FIRE

---

## 8. Admin panel additions (farm WiFi)

- Site record: `has_farm_wifi: bool`, `notes`
- Deployment bundle may include **pre-shared farm WiFi** (optional, for turnkey installs — encrypt in bundle)
- Fleet view: last known LAN IP, STA up/down, stream health

---

## 9. Work split

| Track | Deliverables |
|-------|----------------|
| **Admin panel** | Device registry, QR labels, sites, pairing codes, fleet (optional) |
| **Vision node** | LoRa RX/TX protocol, REST API, WiFi STA manager, mDNS |
| **Firmware** | HELLO, BIND, slot address, ACK |
| **Mobile** | Optional WiFi step, connection fallback, wire `ThunderApi` to vision HTTP, dashboard streams |

---

## 10. Summary

- **Hotspot mode** = default, works everywhere, zero infrastructure.
- **Farm WiFi mode** = optional; vision joins existing router; phone uses LAN IP/mDNS for live cameras, detections, and gun status on the same network.
- **LoRa guns** unchanged — vision remains the only gateway.
- **Admin panel** provisions IDs and pairing; does not replace local vision API for real-time control.
