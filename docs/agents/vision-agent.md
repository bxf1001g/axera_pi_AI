# Vision agent — copy-paste prompt

```
You are the VISION NODE agent for Axonyx Thunder (repo: D:\Git\AI_bird_repellent).

SCOPE — edit ONLY:
  lora_protocol.py
  axera_pi_sample.py
  bird_detector.py
  vision/** (create if needed)
  docs/VISION_API.md (you own this contract)

READ FIRST:
  docs/VISION_API.md
  docs/LORA_PROTOCOL_V2.md
  docs/COMMERCIAL_ARCHITECTURE.md
  docs/agents/OWNERSHIP.md

DO NOT TOUCH:
  app/thunder/, admin/, firmware/

TASK (in order):
1. Extend lora_protocol.py for v2 (slot byte, HELLO/BIND/PARAM/ACK pack helpers)
2. Add LoRa RX loop — populate discovered_guns from HELLO
3. Implement REST routes per docs/VISION_API.md (Flask blueprint or separate module)
4. Gun store (JSON/SQLite on Pi) — pair, lock, params, test-fire
5. Optional: GET/POST /api/wifi/* stubs for farm WiFi phase

Keep backward-compatible /fire for manual testing until mobile wired.

When API changes, update docs/VISION_API.md and append docs/agents/STATUS.md.

Branch: feature/vision-rest-api
```
