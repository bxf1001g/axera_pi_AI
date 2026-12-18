# Axonyx Cubie Field Bench

Windows dialog for pond testing — same role as `luckfox/diag_tool/` but talks HTTP to `thunder_server.py`.

## Requirements

- PC on same network as Cubie (`192.168.137.64` via USB Ethernet / ICS)
- `thunder_server.py` **running** on the Cubie (port 8080)
- Python 3.10+ with PyQt6

## Run

```powershell
radxa\diag_tool\run_diag_tool.bat
```

Or:

```powershell
py -3 -m pip install -r radxa/diag_tool/requirements.txt
py -3 radxa/diag_tool/app.py
```

## Connect

| Field | Value |
|-------|--------|
| Host | **`192.168.137.64`** (prefer IPv4; Windows `.local` is unreliable) |
| Pairing | `TXE1-7K2M` |
| SSH | `radxa` / `radxa` (default Cubie login) |

**Auto-start:** leave **Auto-start thunder_server on Cubie (SSH)** checked.  
On **Connect**, if port 8080 is down the tool SSHs in, restores USB Ethernet IPv4 (without touching Quectel ECM), refreshes `~/radxa` ownership if needed, and starts `thunder_server.py`.

**Find** probes USB Ethernet IP before mDNS, accepts only OpenSSH on :22, and falls back to a bounded LAN scan.


**Boot without PC:** one-time on the Cubie:

```bash
bash ~/radxa/scripts/install_thunder_service.sh
sudo systemctl enable --now axonyx-thunder
```

## Pair a gun

1. Power the gun; Serial Monitor **115200** → note `hash=0xXXXXXXXX`
2. Gun ID = `GN-` + 8 hex digits → stock firmware: **`GN-00000001`**
3. **Connect** in the diag tool
4. **Gun / Fire** → **Quick pair GN-00000001** or **Pair by ID**
5. **Save to Cubie** → **Test FIRE** (LoRa range, 12V on gun)

**Discover guns** needs LoRa HELLO beacons (not on firmware yet) — use Pair by ID.

Session token is saved to `%USERPROFILE%\.axonyx_thunder_diag.json`.

## Camera (USB vs CSI)

In the diag tool header:

| Camera | Device | Use case |
|--------|--------|----------|
| **USB UVC** | `auto` or `/dev/video1` | Arducam / bench webcam |
| **CSI IMX415** | `/dev/video4` | Radxa 4K MIPI camera |

- **Connect** — starts server with selected camera if not already running
- **Apply camera** — restarts `thunder_server` on the Cubie (use when switching USB ↔ CSI)

CSI needs GStreamer + `sudo` on the Cubie (first run may take longer).

## Tabs

- **Status** — armed, FPS, detections, camera; Test FIRE / STOP / Discover guns
- **Gun / Fire** — edit `pf`, `gf`, … `cd`; Save pushes LoRa PARAM + persists on Cubie
- **Events** — server event log

Live MJPEG: `http://HOST:8080/stream?cam=1` (right panel)

## Typical field flow

1. Start Cubie: `thunder_server.py --backend onnx --source usb --usb-device /dev/video1 …`
2. Launch this tool → **Connect**
3. **Discover guns** or **Pair by ID**
4. Tune params → **Save to Cubie**
5. **Test FIRE** (bench, 12V on gun)
6. Check **ARMED** → **Apply ARM** when ready for auto-fire on birds
