# Thunder app technical features

App version **1.0.3** (`app/thunder`, package `axonyx_thunder`). Phone client for a Thunder Xe1 Cubie. Bird detection and the LoRa radio run on the Cubie. The phone signs in, pairs a box, sends commands, and reads status, counts, and photos.

## Sign-in

Google sign-in (Firebase Auth). The signed-in account is what the device roster is stored against.

## Cubie pairing

Production pairing is over 4G.

- Scan the label QR, or type the `VN-…` device id and pairing secret.
- A vision QR is `type: vision` with an id such as `VN-EC403F86`.
- The operator name is stored, then the app confirms that vision node.
- Adding another box uses the same QR or device-code steps.
- Farm Wi-Fi and LAN setup screens are not part of this path.

## My devices

Roster of paired Cubies. Tap a `VN-…` id to make that box the active one. A 4G box switches through the cloud link. A box can be removed from the phone roster.

## Link

Commands go out on MQTT WebSocket (`wss://…/mqtt`, port 8084), topic `axonyx/v1/{deviceUid}/cmd`, replies on `ack`. A local HTTP client remains for a Cubie on the same network. The production path is the 4G MQTT link.

## Dashboard

- Armed or disarmed, arm, disarm, fire once, and emergency stop.
- Today's bird count, detection count, last fire age, camera ok, inference fps, and SoC temperature (`ok`, `warm`, `hot`).
- 24-hour traffic bar of recent timed detections.
- Gun cards and an activity log from the Cubie event list.
- Camera card: sweep state (watching, turning, holding, idle), dwell time before the next turn, pan/tilt nudge (0.45), and Target Small Birds with Low / Medium / High sensitivity (10 / 5 / 2 min between small-bird-only fires). Follow-moving-birds is always sent on.
- Timed fire: countdown with interval, gun, and hold.

## Live camera (4G)

Full-screen CAM1 at 4:3. On 4G the picture is a WebRTC call (signal URL, token, and device uid), with mute when the camera microphone track is present. On a local link it is the Cubie's annotated MJPEG stream.

## Analytics photos

Counts come from the Cubie: birds and fires for today, 90 days, and a year, plus hourly bins and day history.

- Charts are bar or line, for day, week, month, or year, and can show birds, fires, or both.
- The gallery loads up to 60 captures for a chosen day.
- Each photo draws every bird box stored on that frame (`boxes`: pixel box, confidence, track id). A photo that only has one `box` draws that single box. The overlay can be turned off.
- The zoom view uses the same marks.
- The clock label converts a stored timestamp (`Z` or `+05:30`) into the phone's local time.
- A count with no file is listed without a picture.
- `reacquired_today` is shown as repeat sightings merged into existing tracks.

## Gun control

The phone lists guns already on the Cubie (`GN-…`, slot, locked, tested) and saves timings: purge, gas burst, gas pulses, pulse gap, settle, spark, spark retries, spark gap, exhaust, and cooldown (milliseconds). Test fire sends those timings with the shot. The Cubie delivers the shot to the gun over LoRa. The phone does not speak LoRa. Discover and add-gun screens exist; after setup, gun pairing is done in Field Bench.
