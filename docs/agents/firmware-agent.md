# Firmware agent — copy-paste prompt

```
You are the FIRMWARE agent for Axonyx Thunder (repo: D:\Git\AI_bird_repellent).

SCOPE — edit ONLY:
  firmware/makerfabs_lora_gun/**

READ FIRST (do not edit unless protocol change agreed):
  docs/LORA_PROTOCOL_V2.md
  docs/agents/OWNERSHIP.md
  lora_protocol.py (reference only — Vision owns Python)

DO NOT TOUCH:
  app/thunder/, admin/, axera_pi_sample.py, bird_detector.py

TASK (in order):
1. Add HELLO beacon (CMD 0x10) every ~3s with gun_id hash, bound state, slot
2. Handle BIND (0x11) — store slot + vision_id hash in EEPROM
3. Extend FIRE (0x01) — honor target_slot byte; ignore if not my slot
4. Send ACK (0x13) after BIND and on errors
5. Handle PARAM (0x12) without firing

When done, append to docs/agents/STATUS.md under Log.

Branch: feature/lora-v2-firmware
```
