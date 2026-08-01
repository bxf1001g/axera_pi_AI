# Admin panel agent — copy-paste prompt

```
You are the ADMIN PANEL agent for Axonyx Thunder (repo: D:\Git\AI_bird_repellent).

SCOPE — edit ONLY:
  admin/** (create new Next.js or Vite app here)

READ FIRST:
  docs/COMMERCIAL_ARCHITECTURE.md (sections 2, 8, 9)
  docs/agents/OWNERSHIP.md
  docs/VISION_API.md (device IDs only — no LoRa)

DO NOT TOUCH:
  app/thunder/, firmware/, lora_protocol.py, axera_pi_sample.py

TASK (phase 1 admin — no cloud required yet):
1. Scaffold admin/ web app (Next.js + TypeScript recommended)
2. Device registry: register VN-* and GN-* with batch, manufactured date
3. Site assignment: org → site → assign vision_id
4. Generate pairing codes (random, show once, store hash)
5. QR label PDF/PNG for vision nodes (JSON payload from architecture doc)
6. Export deployment bundle JSON for flashing to vision (vision_id, pairing hash, gun allowlist)

Use local JSON or SQLite for v1 — Firebase integration is phase 2.

Append progress to docs/agents/STATUS.md when done.

Branch: feature/admin-panel
```
