# ULTRON

**A personal AI desktop assistant for Windows that acts — not just chats.**

ULTRON runs on your own PC as a desktop app with a futuristic HUD, a
living desktop pet, wake phrases, a neural spoken voice, and an
approval-gated Operator that can see your screen and use the mouse and
keyboard step by step. It understands English, Tamil, and Tanglish
(Tamil written in English letters), addresses you as **Sir**, and can
run fully offline with its built-in local brain — or use a cloud model
when you want speed.

> Current version: **v0.7.0 "Builder"**. ULTRON is a desktop app window
> plus a Desktop shortcut; a signed `.exe` installer is on the roadmap,
> not shipped yet. See [Honest status](#honest-status).

## Highlights

- **Desktop app + HUD** — React/TypeScript command center served by the
  local backend; animated core driven by real state (idle, listening,
  thinking, speaking, working), real status panels, no fake statistics.
- **Desktop pet** — a small always-on-top companion that stays on screen
  when the app window closes, reacts when poked, roams gently, takes
  commands by click, and shows wake/voice state.
- **ULTRON Brain (built-in, free, offline)** — downloads an open Qwen
  GGUF model once and runs it locally via llama.cpp: 3B vision model by
  default, optional smarter 7B, CPU or Intel Arc GPU (Vulkan) mode,
  benchmark, checksum-verified downloads. No API key, no Ollama needed.
- **Cloud providers (optional)** — Gemini, OpenAI, Anthropic Claude,
  OpenRouter, and NVIDIA, each with a masked setup helper that stores
  your key only in `backend/.env` on your PC. Chat and Operator can use
  different providers (e.g. local private chat + Gemini vision for
  fast screen control).
- **Operator / Pilot mode** — screenshot → vision model → action loop
  with Ask/Auto approval modes, batch approvals, stuck detection,
  per-step timing, an audit log, and a big STOP. Direct deterministic
  commands ("open chrome", "chrome open pannu", "குரோம் திற") run
  instantly without an AI call.
- **Safe Lab** — say `lab mode. <goal>` and ULTRON plans, simulates, and
  assesses the goal without touching your mouse, keyboard, or apps,
  returning a Lab Report with a safe-to-run / ask-first / blocked
  verdict. "Run for real" stays behind Ask-mode approval. Past runs
  replay step by step with an assessor verdict.
- **Voice** — wake on "Hey Ultron" or "Daddy is home" (off by default),
  edge-tts neural voices (en-GB-RyanNeural by default, Tamil voices for
  Tamil script), English/Tamil/Tanglish replies in your language.
- **Instant commands** — time, volume, media, brightness, lock (asks
  first), weather, reminders/timers with spoken announcements, morning
  brief, "screen-la enna iruku?" screen explanation, point-to help.
- **Skydive Mode bridge** — ULTRON can detect, download (only with your
  approval, SHA-256 verified), install (second confirmation), and
  launch [Opensky](https://github.com/saadkamal/opensky), a separate
  open-source voice desktop agent. Say "switch to opensky" /
  "switch to ultron" to move between engines.
- **Call Me** — optional [agentring](https://github.com/mutonby/agentring)
  integration so ULTRON can ring your phone ("call me",
  "enakku call pannu"), with quiet hours, a daily cap, transcripts,
  and automatic triggers off by default.
- **Memory, tasks, projects, automations** — local SQLite storage,
  remember/recall commands, setup checklist driven by real state,
  self-test score card (`self test`).

## Screenshots

Screenshots of the HUD, pet, and Safe Lab report will be added to
`docs/images/` with the first release. The pet artwork
(`pet/assets/ultron-pet.png`, `frontend/public/ultron-pet.png`) and app
icon (`app/ultron.ico`) ship in the release zip; if they are missing
from a source checkout, the pet falls back to a drawn robot and the
HUD core still renders — nothing crashes.

## Quick start (Windows)

Requirements: Windows 10/11, Python 3.11+ (3.14 tested), Node.js 20+
(24 tested). 8 GB RAM minimum for the 3B local brain; 16 GB
recommended for the 7B option.

```bat
:: 1. Clone or download this repository, then open its folder.
:: 2. Create the Desktop shortcut once:
create-desktop-shortcut.bat
:: 3. Open the Desktop ULTRON icon.
```

First launch installs backend/frontend dependencies once (one visible
install window); after that ULTRON opens silently as an app window +
pet, with no CMD windows. Then, in the HUD setup checklist:

1. **ULTRON Brain** → Download a model (about 2.8 GB for the 3B vision
   model) → Start. It auto-starts on later launches.
2. Optional fast Operator: run `setup-gemini.bat`, paste a free
   Google AI Studio key into the hidden prompt, then use the HUD
   checklist "Switch Operator to Gemini" and confirm Text ✓ Vision ✓.
3. Try: `chrome open pannu`, `Daddy is home`, `lab mode. open chrome`,
   `self test`.

Full instructions, provider setup, and troubleshooting:
[docs/USER_GUIDE.md](docs/USER_GUIDE.md).

### Developer quick start

```bash
# Backend (FastAPI, http://127.0.0.1:8000)
cd backend
python -m venv .venv && .venv/Scripts/activate   # Windows
pip install -r requirements.txt
python -m pytest tests -q
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Frontend (React + Vite, http://127.0.0.1:5173)
cd frontend
npm ci
npm run build
```

## Architecture

```text
┌──────────────────────────── Windows PC ────────────────────────────┐
│  Desktop pet (Tkinter) ──┐                                         │
│  App window (pywebview / Edge --app fallback) ─┐                   │
│                                                ▼                   │
│  HUD (React + TypeScript + Tailwind, Vite) ──► FastAPI backend     │
│                                                │  127.0.0.1:8000   │
│        ┌──────────────┬──────────────┬─────────┼──────────┐        │
│        ▼              ▼              ▼         ▼          ▼        │
│   Chat/actions   Operator loop   Safe Lab   Memory/    Voice      │
│   (deterministic  (screenshot →  (plan →    tasks      (edge-tts, │
│    commands)      vision → act)  simulate) (SQLite)    wake)     │
│        │              │                                            │
│        ▼              ▼                                            │
│   Brain providers: ULTRON Brain (llama.cpp + Qwen GGUF,            │
│   127.0.0.1:8081) · Gemini · OpenAI · Claude · OpenRouter ·        │
│   NVIDIA · Ollama (optional)                                       │
│                                                                    │
│  Optional bridges: Opensky (Skydive Mode) · agentring (Call Me)    │
└────────────────────────────────────────────────────────────────────┘
```

Everything binds to `127.0.0.1` only. The backend serves the built HUD
itself in app mode; Vite dev mode on port 5173 remains available.

## Safety model

ULTRON is built around explicit approval for anything risky:

- **Ask mode by default** — non-read-only Operator actions need your
  approval; delete/install/send/purchase/password/admin actions are
  blocked or approval-gated, and Safe Lab marks them blocked outright.
- **No silent installs** — Opensky downloads only after your click,
  is SHA-256 verified, and its installer starts only after a second
  confirmation. Automatic phone calls are off until you enable them.
- **Credential separation** — API keys live only in `backend/.env` on
  your PC, entered through masked helpers. Keys are never shown in
  the HUD, pet, logs, or chat, and never committed to this repo.
- **Privacy honesty** — local Brain chat/Operator stay offline. Cloud
  Operator sends planning screenshots to the chosen provider; neural
  voice sends reply text to Microsoft's speech service; wake listening
  is off by default and stores no audio. The UI says so where it
  matters.
- **Auditability** — Operator runs, approvals, and call outcomes are
  recorded locally; old screenshots are auto-cleaned; recorded runs
  can be replayed step by step.

## Providers

| Provider | Chat | Operator vision | Key needed | Notes |
|---|---|---|---|---|
| ULTRON Brain (local) | ✅ | ✅ | No | Offline/private; 3B default, 7B optional, GPU mode |
| Google Gemini | ✅ | ✅ | Free AI Studio key | Fast cloud vision; screenshots go to Google |
| OpenAI | ✅ | ✅ | API key (paid billing) | ChatGPT Plus ≠ API access |
| Anthropic Claude | ✅ | ✅ | API key (paid billing) | Claude Pro ≠ API access |
| OpenRouter | ✅ | ✅ | API key | Many models behind one key |
| NVIDIA | ✅ | ✅ | API key | Nemotron models |
| Ollama (local) | ✅ | ✅ | No | Optional alternative local runner |

Subscriptions (Gemini Premium, ChatGPT Plus, Claude Pro) are separate
from API keys; ULTRON's setup helpers and Settings cards explain this
and show key-saved/test status without ever displaying a key.

## Attribution

ULTRON is original code. It integrates with, or was inspired by, these
open-source projects — none of their code is vendored or rebranded:

- [Opensky](https://github.com/saadkamal/opensky) by Saad Kamal
  (MIT) — optional separate Skydive Mode engine ULTRON manages.
- [agentring](https://github.com/mutonby/agentring) (Apache-2.0) —
  optional phone-call bridge.
- [NVIDIA NOCA](https://github.com/NVIDIA/NOCA) (Apache-2.0) —
  Safe Lab / planner-executor-assessor ideas, implemented originally.
- OpenUltron (Apache-2.0) — instant commands, reminders, Pilot mode,
  and screen-explanation ideas, implemented originally.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT) and Qwen
  GGUF models — downloaded at runtime by ULTRON Brain, not bundled.

## Roadmap

- Signed Windows `.exe` installer
- Builder Agent (create/run/preview small websites and apps)
- Android companion with QR pairing, Telegram bridge
- Voice ID and webcam palm-stop (with explicit privacy controls)
- More deterministic commands and local-model speed work

Roadmap items are intentions, not promises or dates.

## Honest status

- Developed and tested on Linux CI-style runs (backend test suite,
  frontend build, mocked GUI/vision); Windows behaviour is verified
  incrementally on the maintainer's laptop. Some paths (live wake
  recognition, GPU mode, Opensky install, agentring live calls) need
  first-run verification on each PC.
- The local 3B brain is private and free but slower and less capable
  than cloud models; cloud Gemini/Opensky are the closest to
  Skydive-style speed. ULTRON does not claim parity with commercial
  computer-use agents.
- There is no Muse API key to plug in; ULTRON's brain is the local
  model or your own provider key.

## Contributing

Issues and pull requests are welcome — see
[CONTRIBUTING.md](CONTRIBUTING.md). Please never include API keys,
`.env` files, databases, or personal screenshots in issues or PRs.

## License

[MIT](LICENSE) © 2026 Moulish (moulishwaranrohitk).
