# Thunder Play upload signing

Package `com.axonyx.thunder`. Version in `pubspec.yaml` is `1.0.3+7` (versionName 1.0.3, versionCode 7). Minimum SDK is 24.

## Upload keystore

Created on this PC, outside the git repo:

- File: `C:\Users\Axonyx\.axonyx\thunder-upload.jks`
- Alias: `upload`
- Certificate: `CN=Axonyx Thunder Upload, O=Axonyx Quantum, C=IN`
- Algorithm: RSA 2048, validity 10000 days
- Passwords: only in gitignored `app/thunder/android/key.properties` on this machine

Copy the `.jks` and `key.properties` to a backup you control before the first Play upload. Losing this keystore means you cannot ship an update with the same upload key.

Gradle uses this keystore for release only when `android/key.properties` exists. There is no debug-keystore fallback. A machine without that file produces an unsigned release bundle.

## Fingerprints to register

Upload certificate SHA-1:

```
3A:1D:38:59:41:05:FC:DD:C2:81:A2:66:AB:56:89:38:57:FA:39:F3
```

Upload certificate SHA-256:

```
81:A4:12:8E:8E:C8:E1:7D:2F:0B:33:FB:34:AF:2C:88:D6:CC:50:59:3A:DD:5A:0B:2B:4F:2D:38:40:C4:19:7C
```

Add the SHA-1 in Firebase (project `thunder-xe1`, Android app `com.axonyx.thunder`) before a sideload of this bundle can use Google Sign-In. The copy of `google-services.json` in the repo still lists only the debug SHA-1 `69:8f:2d:54:83:9d:28:d7:93:7e:17:88:62:5c:f0:3b:f8:bc:1f:04`.

Play App Signing creates a second certificate, the one users actually install. After the app exists in Play Console, open App signing and add **that** SHA-1 to the same Firebase Android app. Production Google Sign-In checks the Play app-signing certificate, not this upload certificate.

## Still manual

- Do not upload this bundle from the agent. The `.aab` is a local build artifact.
- Play Console privacy policy, Data safety, and content rating are not filled in.
- Deploy `app/thunder/firestore.rules` before anyone uses account deletion or the scrub of `pairingCode`. The live admin lease read for `bxf1001@gmail.com` is still allowed, and an `admin` custom claim is also allowed. Until that email has the custom claim, do not remove the email exception.
- Deploy `cloud/billing` before the store build calls quote, create-order, confirm, sync-order, or push-lease. Those routes now require a Firebase ID token. `GET /billing/lease/{device_uid}` with no token still returns the signed Cubie envelope only.
- The Cubie hotspot password is unchanged. `radxa/scripts/setup_axonyx_hotspot.sh` uses `AXONYX_AP_PASS` or the shared fallback `thunderxe1`. Factory flash does not mint a per-device AP password, so this change does not invent one.
- Native libraries still use legacy packaging (`useLegacyPackaging = true`) because uncompressed 16 KB alignment made a phone reject the signature. Check Play's 16 KB page-size report on this bundle before you rely on it.
- Field Cubies keep the old pair API until their image is updated. The phone sends `pair_ticket` only when validate returns one. A Cubie image that includes the new `vision/session_manager.py` also needs the updated `axonyx_mqtt.py` / `axonyx_timer.py` pair calls. This work does not cut a Cubie release.
