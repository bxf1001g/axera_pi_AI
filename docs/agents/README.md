# Multi-agent workflow for Axonyx Thunder

## Do you need multi-agent?

| Situation | Recommendation |
|-----------|----------------|
| **You alone**, learning the stack | **Single agent** — one chat, work in order: Vision API → Mobile → Firmware → Admin |
| **You alone**, want speed | **2 agents max** — Vision + Mobile in parallel after `VISION_API.md` exists |
| **2+ people** OR tight deadline | **4 agents** — Firmware, Vision, Mobile, Admin on separate branches |

**Multi-agent is optional.** It does not change the product architecture — only how you divide Cursor chats.

Agents **do not talk to each other automatically** in Cursor. Coordination is:

1. **Shared contracts** — `docs/VISION_API.md`, `docs/LORA_PROTOCOL_V2.md`, `docs/COMMERCIAL_ARCHITECTURE.md`
2. **File ownership** — `docs/agents/OWNERSHIP.md` (do not edit another agent's paths)
3. **Progress board** — `docs/agents/STATUS.md` (each agent updates when starting/finishing)
4. **Git branches** — one branch per track, merge in dependency order
5. **You** — merge conflicts and approve API changes

---

## How to launch in Cursor

### Step 1 — Open a new Agent chat per track

In Cursor: **New Chat** → **Agent mode** → paste the prompt from:

| Track | Prompt file | Branch name |
|-------|-------------|-------------|
| Firmware | [firmware-agent.md](./firmware-agent.md) | `feature/lora-v2-firmware` |
| Vision | [vision-agent.md](./vision-agent.md) | `feature/vision-rest-api` |
| Mobile | [mobile-agent.md](./mobile-agent.md) | `feature/mobile-http-api` |
| Admin | [admin-agent.md](./admin-agent.md) | `feature/admin-panel` |

### Step 2 — Attach the right rule (optional but helps)

Cursor applies `.cursor/rules/*` when you open matching files. Open a file in your scope first, or mention in the prompt:

> Follow `.cursor/rules/vision-agent.mdc` — do not edit outside vision scope.

### Step 3 — Merge order (avoid conflicts)

```
1. docs/VISION_API.md + docs/LORA_PROTOCOL_V2.md  (you or Vision agent)
2. feature/lora-v2-firmware      (needs protocol doc)
3. feature/vision-rest-api       (needs protocol + API doc)
4. feature/mobile-http-api       (needs working or mocked Vision API)
5. feature/admin-panel           (independent, can parallel with mobile)
```

### Step 4 — After each session

Agent (or you) updates `docs/agents/STATUS.md` with:

- What was done
- Blockers for other tracks
- API changes

---

## Single-agent alternative (simpler)

One chat, this sequence:

1. Implement Vision REST + LoRa v2 in Python (`lora_protocol.py`, new `vision_api/` module)
2. Wire Flutter `HttpThunderApi` to `192.168.4.1`
3. Firmware HELLO/BIND/slot FIRE
4. Scaffold `admin/` when local path works

Use multi-agent only when step 1–2 are blocked on different skills or people.

---

## Communication cheat sheet

| Question | Where to look |
|----------|----------------|
| **Cubie field deploy handoff** | **`docs/agents/HANDOFF_CUBIE_FIELD.md`** ← start here |
| What endpoints exist? | `docs/VISION_API.md` |
| LoRa packet layout? | `docs/LORA_PROTOCOL_V2.md` |
| Who owns `app/thunder/`? | `docs/agents/OWNERSHIP.md` |
| What's done / blocked? | `docs/agents/STATUS.md` |
| Product / WiFi / cloud story? | `docs/COMMERCIAL_ARCHITECTURE.md` |

**Rule:** If an agent needs a new API field, it edits `VISION_API.md` in its PR and notes it in `STATUS.md` — it does not silently change mobile + vision in one mega-commit without updating the contract.
