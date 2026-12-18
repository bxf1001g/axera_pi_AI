# Cubie field releases

This is the version record for **Update code** in Field Bench.

`docs/agents/STATUS.md` is the session diary. Append one line there when a version is cut. Do not put the version history only in that diary, and do not rewrite older rows here. Add the next version at the top of the table and as a new section.

The number Field Bench shows is `version` in `radxa/releases/manifest.json`. Those two files stay on the same version.

## Factory flash baseline

**Factory flash must leave new boards on the current non-gas-burst baseline: `1.2.16`** (Small birds fire sensitivity), aligned with `radxa/releases/manifest.json` and this table.

- Do **not** package, promote, or install auto gas-burst / FIRE compensation / `gf_fire_count` / a `1.2.17` gas-burst release via factory flash or Field Bench Update.
- Fleet “latest” on billing may still lag (historically `1.2.6`); that is separate from the factory/bench packaging target.
- `radxa/scripts/factory_flash_cubie.py` is documented in STATUS but may be missing from sparse git remotes (fuller copy on the Windows checkout). When present, it must seal/copy the same program tree as **1.2.16**, not a gas-burst branch.

## How to cut the next version

1. Raise `version`, `title`, `date`, and `notes` in `radxa/releases/manifest.json`.
2. Add that version at the top of the table below, then add a section.
3. Append one line to `docs/agents/STATUS.md`.
4. Open Field Bench again. **Update** shows the new version, and the log names it on every step.

## Versions

| Version | Date | Title |
|---------|------|--------|
| 1.2.16 | 2026-12-14 | Small birds fire sensitivity |
| 1.2.15 | 2026-12-08 | One visit is one bird |
| 1.2.14 | 2026-12-06 | Saved photos keep every bird box |
| 1.2.13 | 2026-12-06 | Bird day follows India time |
| 1.2.12 | 2026-12-05 | Fast birds keep one track |
| 1.2.11 | 2026-12-05 | 1200 bird photos per day |
| 1.2.10 | 2026-12-03 | Follow moving birds stays on |
| 1.2.9 | 2026-12-03 | WireGuard tools install leaves the Radxa kernel alone |
| 1.2.8 | 2026-12-03 | Updater recovers, and the Cubie dials the service tunnel |
| 1.2.7 | 2026-12-03 | Pond5 1280 replaces Pond4, and small birds can be targeted |
| 1.2.6 | 2026-12-03 | Pond5 1280 replaces Pond4, and small birds can be targeted |
| 1.2.5 | 2026-12-02 | Training-photo download reads the radxa capture folder |
| 1.2.4 | 2026-12-02 | Admin download of detection photos for YOLO retraining |
| 1.2.3 | 2026-12-01 | 5-year bird & fire history, hourly buckets, and detection bounding-box metadata |
| 1.2.2 | 2026-12-01 | Brick-proof OTA updates with independent timer, power-loss rollback, and safe-idle restart |
| 1.2.1 | 2026-11-30 | Hikvision ISAPI PTZ, phone boxes (ffmpeg), non-motion bird counts, and auto Pro remote |
| 1.2.0 | 2026-11-18 | Hikvision PT camera on farm Wi-Fi |
| 1.1.0 | 2026-11-15 | Signed lease sync and LAN pairing guard |
| 1.0.9 | 2026-10-29 | Pond4 model and safer fires |
| 1.0.8 | 2026-10-26 | Bird photos on the phone over 4G |
| 1.0.7 | 2026-10-26 | Next recharge date on the phone 4G card |
| 1.0.6 | 2026-10-26 | SIM number on the phone 4G card |
| 1.0.5 | 2026-10-26 | Camera microphone on the phone live view |
| 1.0.4 | 2026-10-15 | Smaller phone picture on 4G |
| 1.0.3 | 2026-10-14 | Keep the phone signed in on 4G |
| 1.0.2 | 2026-10-14 | Phone live view as H.264 |
| 1.0.1 | 2026-10-14 | Boxes on the phone live view |
| 1.0.0 | 2026-10-14 | A733 video engine decode |

## 1.2.16 — 2026-12-14 — Small birds fire sensitivity

- Published to billing for ThunderXe1 admin OTA. Not the fleet target (fleet latest stays 1.2.6). Not auto-pushed; pond units are updated from admin per Cubie.
- When Target Small Birds is on, `small_birds_sensitivity` (`low` / `medium` / `high`) sets the minimum gap between auto-fires that only see class 2 `unwanted_birds`: 10 / 5 / 2 minutes. Default is `medium`. Class 0 `bird` still uses the normal ~30 s cooldown.
- Stored in `~/.axonyx/sweep.json`. An older phone that omits the field keeps Medium on the Cubie. The phone Low / Medium / High control needs a Thunder APK rebuild; this package only enforces the fire gap.
- Same pond5-1280 network. A push restarts Thunder; with `armed_on_boot` false the gun comes back safe.

## 1.2.15 — 2026-12-08 — One visit is one bird

- Sent to the pond `VN-EC403F86` only. Not the fleet target. The bench stays pinned to 1.2.9.
- A new track within 120 pixels of a bird counted in the last 3 minutes is the same visit. It does not add a photo or a bird. The phone's repeat-sightings number goes up instead. A bird somewhere else in the frame is still counted.
- This morning's folder had 196 photos and 196 track numbers, mostly the same distant bird a few seconds apart. Those files are left in place. A push restarts Thunder, and the gun comes back safe.

## 1.2.14 — 2026-12-06 — Saved photos keep every bird box

- Sent to the pond `VN-EC403F86` only. Not the fleet target. The bench stays pinned to 1.2.9.
- Each new photo stores `boxes` for every bird visible in that frame. `box` is still the bird that was counted, so an older phone keeps drawing that one.
- Photos already on the card are unchanged. Phone app 1.0.3 draws every stored box. A push restarts Thunder, and the gun comes back safe.

## 1.2.13 — 2026-12-06 — Bird day follows India time

- Sent to the pond `VN-EC403F86` only. Not the fleet target. The bench stays pinned to 1.2.9.
- Counts, hourly bars, photo folders, and new photo timestamps use India time (UTC+5:30). The day changes at midnight India time. The board timezone is no longer what decides the day.
- Photos already on the card keep a UTC timestamp. Phone app 1.0.2 shows those in India time. A push restarts Thunder. `armed_on_boot` is false, so the gun stays safe.

## 1.2.12 — 2026-12-05 — Fast birds keep one track

- Sent to the pond `VN-EC403F86` only. Not the fleet target. The bench stays pinned to 1.2.9.
- The first join, while a track has no speed yet, is 150 pixels and only on a track seen last tick. The pond's `--track-max-distance 70` stays the slack around the predicted point. A coasting one-point track still uses 70, so it cannot take a splash.
- Speed is the raw box movement divided by the ticks that passed. A missed frame is drawn one step ahead, marked coast, and is not allowed to fire.
- Same pond5 network. The updater already on the pond skips the download when the file hash matches. A push restarts Thunder, and the gun comes back safe because `armed_on_boot` is false.

## 1.2.11 — 2026-12-05 — 1200 bird photos per day

- Sent to the pond `VN-EC403F86` only. Not the fleet target. The bench stays pinned to 1.2.9.
- `MAX_DAY_SNAPSHOTS` is 1200. Photos are still one JPEG per confirmed bird, under `~/.axonyx/captures/YYYY-MM-DD/`. The phone list still shows the newest 60.
- This package also keeps movement confirmation on, and a later update from this updater skips the network download when the hash already matches. The updater already on the pond is 1.2.9, so this install still downloads pond5 once.

## 1.2.10 — 2026-12-03 — Follow moving birds stays on

- Not sent yet. Fleet latest stays 1.2.6. Bench `VN-34DCEAE0` and pond `VN-EC403F86` stay pinned to 1.2.9 until this is pushed. A push restarts Thunder, and the gun comes back safe because `armed_on_boot` is false.
- Movement confirmation cannot be turned off. `motion_track` false in `sweep.json` or from an older phone is stored and run as true. Target Small Birds is unchanged.
- If `bird_yolov8s_5p5_1280x736` is already on disk with the signed hash, the updater does not download it again.

## 1.2.9 — 2026-12-03 — WireGuard tools install leaves the Radxa kernel alone

- Not the fleet target. Bench `VN-34DCEAE0` and pond `VN-EC403F86` are both pinned to 1.2.9. The pond took it on 2026-12-03 after the helper file was copied on site.
- The dial-out install is `wireguard-tools` with `--no-install-recommends`. The `wireguard` metapackage recommends a Debian kernel because the Radxa kernel does not advertise `wireguard-modules`, and that kernel must not be installed. The board already has `wireguard.ko`.
- Same recovery and Pond5 selection as 1.2.8. Hikvision stays 1920×1080. Target Small Birds stays off until the phone sends it.

## 1.2.8 — 2026-12-03 — Updater recovers, and the Cubie dials the service tunnel

- Not the fleet target. No Cubie is pinned to it yet. The bench trial is `VN-34DCEAE0`. The pond `VN-EC403F86` stays on 1.2.6 until the missing helper file is copied on site.
- The updater no longer stops when `npu_model_switch.py` is missing. It unpacks the release first, then selects the model. Publish refuses a bundle whose updater imports a file the bundle does not contain.
- `~/.axonyx/ota/runner.py` is outside the tarball. If a new updater cannot start, the timer runs the previous updater.
- The Cubie dials WireGuard to the billing hub, keepalive 25. SSH inside `10.8.0.0/24` is key-only. Field Bench on the local network still uses the password.
- Pond5 is selected when this updater is the program that runs the install. An older updater that only unpacks this package does not select it.

## 1.2.7 — 2026-12-03 — Pond5 1280 replaces Pond4, and small birds can be targeted

- Same program as 1.2.6. 1.2.6 is the first updater that knows how to download the network. The pond installs 1.2.7 with that updater, which is the step that selects `bird_yolov8s_5p5_1280x736_split_pcq_a733.nb`.
- The pond Cubie `VN-EC403F86` is pinned to 1.2.7 so the 6-hour check does not put 1.2.6 back. Other Cubies stay on fleet 1.2.6 until they have this updater.

## 1.2.6 — 2026-12-03 — Pond5 1280 replaces Pond4, and small birds can be targeted

- The code bundle stays small. After the files extract, the Cubie downloads `bird_yolov8s_5p5_1280x736_split_pcq_a733.nb` (sha256 `c4b9f5519c359663f12570c1797dc85e5a2a474751775ce6978b59f0a911f1bb`), checks the hash from the signed manifest, and selects that file. A Field Bench 1920 selection and a Pond4 selection are both replaced. The sealed model file is left in place.
- A 1920×1080 Hikvision frame is letterboxed to the network's 1280×736. The camera setting does not have to change.
- `target_small_birds` in `sweep.json` is false until the phone sends true. Then class 2 `unwanted_birds` fires as well as class 0 `bird`.

## 1.2.5 — 2026-12-02 — Training-photo download reads the radxa capture folder

- `capture_pack.py` was listing `/root/.axonyx/captures` because `axonyx-mqtt` runs as root. Thunder saves JPEGs in `/home/radxa/.axonyx/captures`.
- Inventory and export now pick the directory that actually contains day folders.

## 1.2.4 — 2026-12-02 — Admin download of detection photos for YOLO retraining

- `radxa/scripts/capture_pack.py` reads `~/.axonyx/captures/YYYY-MM-DD/` and zips raw JPEGs with their sidecar JSON (model box and confidence, not a human label) plus `labels.jsonl`.
- MQTT commands `capture_inventory` and `capture_export` on `axonyx_mqtt.py`. The Cubie uploads the zip to billing in 600 KB chunks. Optional `max_conf` keeps only frames at or below that confidence.
- Admin console **Training photos** tab (`admin/hosting/public/`) lists days and downloads the zip. One pull is capped at 7 days and 120 MB.
- A Cubie that answers `unknown_cmd` is still older than 1.2.4. Units that have never taken a Field Bench update cannot receive this over OTA until that one visit.

## 1.2.3 — 2026-12-01 — 5-year bird & fire history, hourly buckets, and detection bounding-box metadata

- Raises daily census retention in `radxa/bird_census.py` from 90 days to 1825 days (5 years) while keeping JPEG retention at 90 days.
- Adds per-day 24-hour `hourly` and `hourly_fires` arrays to `bird_history.json` and `GET /api/counts` (`hourly_today`, `hourly_fires_today`, `birds_year`, `fires_year`) to power Day/Week/Month/Year line & bar charts.
- Includes `width` and `height` alongside `box` and `conf` in `GET /api/captures` for crisp toggleable bounding-box overlays in Flutter (keeping raw JPEGs clean for YOLO retraining), plus optional `?boxes=1` on `GET /api/captures/<name>`.

## 1.2.2 — 2026-12-01 — Brick-proof OTA updates with independent timer, power-loss rollback, and safe-idle restart

Adds signed HTTPS OTA updates (`radxa/scripts/axonyx_ota.py`, `radxa/scripts/ota_publish.py`, `cloud/billing/ota_store.py`, Field Bench **OTA…** dialog). Cubies verify ECDSA-SHA256 signatures with `/usr/bin/openssl` against `radxa/releases/ota_public.pem` (stdlib Python only), back up overwritten files to `~/.axonyx/ota/prev/`, write fsynced `~/.axonyx/ota/pending.json` for power-loss recovery (`axonyx-ota-boot.service`), wait for active detections/recent fires to settle before stopping Thunder, and auto-rollback if 2 consecutive `/api/health` + MQTT checks do not pass within 60 seconds. `axonyx-ota.timer` polls HTTPS 2 min after boot and every 6h independently of `axonyx-mqtt`, while `ota_update` over MQTT launches a detached `systemd-run` scope.

## 1.2.1 — 2026-11-30 — Hikvision ISAPI PTZ, phone boxes (ffmpeg), non-motion bird counts, and auto Pro remote

`ffmpeg_bundle.py` caches a static ARM64 `ffmpeg` binary on the PC and installs `/usr/local/bin/ffmpeg` during both Factory Flash and Field Bench Update, restoring Thunder's annotated live stream (bounding boxes + tracking + Opus audio on Hikvision substream 102) on the phone app. `vision/camera_sweep.py` adds native Hikvision ISAPI PTZ (`PUT /ISAPI/PTZCtrl/channels/1/continuous`) so phone pan/tilt and auto-sweep work out of the box even when ONVIF is disabled, and `axonyx_boot.py` now overlays `vision/camera_sweep.py`, `bird_census.py`, and `bird_tracker.py` on locked boards. `radxa/bird_lora_test.py` now records bird counts and snapshots even when Motion Track is off or Instant Fire triggers. Factory Flash and Update auto-assign Pro remote access over HTTPS (`POST https://billing.axonyxquantum.com/devices/publish`).

## 1.2.0 — 2026-11-18 — Hikvision PT camera on farm Wi-Fi

Field Bench Camera list adds **Hikvision PT** (default `192.168.1.64`, channels 102 sub / 101 main, ONVIF `:80`). Cubie opens the ISAPI RTSP URL over farm Wi-Fi — no eth0 rewrite. `vision/camera_sweep.py` picks ONVIF port from the RTSP path so phone pan/tilt works on Hikvision without hardcoding VIGI `:2020`. Password stays in diag prefs + `field_config.json`.

## 1.1.0 — 2026-11-15 — Signed lease sync and LAN pairing guard

`axonyx_mqtt.py` now pulls the signed lease envelope from `https://billing.axonyxquantum.com/billing/lease/{device_uid}` on boot, on every EMQX reconnect, and every 6 hours so a Cubie whose 4G stick blinked during payment unlocks itself without a manual push. `lease_guard.py` checks `device_uid` against `~/.axonyx/device.json`, verifies `lease_sig` / `device_sig` HMAC-SHA256 signatures, and treats `commercial_mode=purchase` units as permanently active. `vision/session_manager.py` consumes `_validated` on the first `POST /api/pair/complete` (60-second TTL) so another device on farm Wi-Fi cannot mint a bearer session without proving the pairing code.

## 1.0.9 — 2026-10-29 — Pond4 model and safer fires

The pond Cubie boots the Pond4 1280 NPU file. Pond3 1280 stays in `~/npu_models` so it can be selected again. A fire is counted only when the gun answers that the sequence started. Busy, error, and safety-blocked do not count and the next try waits 5 seconds. Saving gun timings writes them on the Cubie and sends them with the next fire. A camera stall stops the inference thread. The phone publisher closes its log and still sends the picture when there is no RTSP microphone. The timer file is locked around each save. The gun sketch is not in this update. The chip-serial key change is not on this board, because the serial it reads now is not the one the sealed app was locked with.

## 1.0.8 — 2026-10-26 — Bird photos on the phone over 4G

The phone's bird page can ask for the saved detection photos over 4G and open each JPEG. A chosen day is read from that day's folder on the card. The short in-memory list is used only when that folder has no pictures yet.

## 1.0.7 — 2026-10-26 — Next recharge date on the phone 4G card

The 4G card shows the day the current pack runs to, under the recharge number. The cellular service reads the operator texts already stored on the SIM. A recharge message that says the pack was activated for a number of days is counted from that message's own date. An older "ending on" warning does not override a later recharge. The phone receives that day as `pack_until`.

## 1.0.6 — 2026-10-26 — SIM number on the phone 4G card

The 4G card on the phone shows the mobile number stored for that dongle, with a copy button for the recharge app. The cellular service reads it from the SIM's own-number record or from the operator messages on the SIM, then puts `msisdn` in the cellular state the phone already polls. The SIM serial and IMSI are not sent.

## 1.0.5 — 2026-10-26 — Camera microphone on the phone live view

The phone live view was the annotated JPEG turned into H.264. That picture has no audio, so the microphone on the camera never reached the phone. The same WebRTC session now also pulls the camera microphone and sends it as Opus. The picture size and the boxes are unchanged.

## 1.0.4 — 2026-10-15 — Smaller phone picture on 4G

The 4G dongle stayed up on the gun screen and reset while the phone was watching live view. That screen uploads the picture. The phone copy is now 640×480 and capped at 800 kbps. The camera frame, the bird model, and the boxes painted on the Cubie are unchanged.

## 1.0.3 — 2026-10-14 — Keep the phone signed in on 4G

The phone shows “Live video is not up on the device yet” when the Cubie is not signed in to the signal server. A 4G stall was closing that sign-in after 20 seconds. The wait is now 60 seconds.

## 1.0.2 — 2026-10-14 — Phone live view as H.264

1.0.1 sent Thunder's JPEG straight to the phone. The phone refused it: go2rtc reported `codecs not matched: video:JPEG`. The detection count could still move while the picture stayed blank.

- The Cubie converts that JPEG to H.264 with `/usr/local/bin/ffmpeg` before WebRTC.
- The box drawn by Thunder stays in the picture.

## 1.0.1 — 2026-10-14 — Boxes on the phone live view

The phone's 4G live view was the camera's own stream, which has no boxes. Thunder draws the box on its own picture and the detection count still went up, so the app looked like it was detecting with nothing on the video.

- The remote picture is now Thunder's annotated JPEG.
- A detection draws its box on that picture.
- The phone picture updates at the detection rate.

## 1.0.0 — 2026-10-14 — A733 video engine decode

First numbered field update. Install it with **Update 1.0.0** on a Cubie that is already in service.

- The RTSP reader sends the camera bitstream to the A733 video engine. If the engine does not start, Thunder uses FFmpeg.
- The update copies the decoder helper and sets the video-engine device permission. The pond board does not need a compiler.
- A locked board runs the updated reader because boot overlays the home-tree program onto the sealed app.
- The board records the installed version in `~/.axonyx/release.json`.
- Vision ID, pairing code, guns, camera, and the sealed model stay as they are.
