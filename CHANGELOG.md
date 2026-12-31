# Changelog

## 0.7.0 — 2026-12-31 ("Builder")

- **Builder Agent (real, not a demo):** Projects page > Builder card +
  chat commands "build a portfolio website", "todo app create pannu",
  "website create pannu". Templates: portfolio, landing, todo,
  calculator, expense — each creates real index.html/style.css/app.js/
  README.md in projects-built/<name>, runs a check (files, HTML,
  referenced assets, node --check on app.js when node exists), and
  previews at /builder-preview/<name>/index.html on localhost.
  "Fix" auto-repairs safe mechanical issues (doctype, title, closing
  tags, missing css/js). Safety: creation/fix need Sir's explicit
  confirm (his chat command is that approval), existing projects are
  never overwritten without overwrite approval, slug sanitised, path
  traversal refused, no arbitrary shell.
- **Fresh-install launcher.log fix:** Add-Content/Set-Content failures
  are non-terminating in PowerShell, so the old try/catch never caught
  the red "Stream was not readable" error Sir saw. All log/stamp/pid
  writes now use -ErrorAction Stop, the logs folder is created before
  first write, and a locked launcher.log falls back to
  launcher-fallback.log. Logging can never break or redden a launch.
- **HUD polish:** Builder quick chip on the Command Center.
- Tests: backend 409 (17 new Builder/launcher tests), frontend build
  pass, live smoke: health v0.7.0, chat "todo app create pannu" built
  + check passed + preview served. Still NOT proven on Sir's Windows
  PC: silent launch, Builder preview there, wake/pet/Opensky/agentring.

## 0.6.1 — 2026-12-24 ("Safe Lab")

Inspired by NVIDIA NOCA (Apache-2.0, https://github.com/NVIDIA/NOCA)
planner/executor/assessor roles, approvals and recorded runs —
original ULTRON code, no NOCA vendoring, no VM/Docker required.

- **Safe Lab Mode (dry-run):** Operator page card + chat/pet commands
  "lab mode. <goal>" / "safe lab-la try pannu <goal>". Planner proposes
  steps, executor is simulated (mouse/keyboard/apps NOT touched),
  assessor returns Lab Report: steps, risks, approvals needed, verdict
  safe-to-run / ask-first / blocked. "Run for real" only after the
  report, through existing Ask-mode approvals.
- **Plan → Act → Check:** run view labels phases and shows an assessor
  verdict (done / done-with-warnings / not-done / in-progress).
- **Recorded run replay:** past runs open as step timeline replay
  (thought/action/result/timing/thumbnail) with assessor note.
- **Self test:** "self test" / "ellaam ok va" command + Settings button;
  safe checks with score card, nothing executed.
- **Credential separation card:** keys only in backend\.env, HUD/pet/
  logs never show key values, redaction noted.
- Cut for deadline: no VM sandbox, no live screenshot assessor call
  (assessor uses recorded run state), HUD screenshot may be v0.6.0.


## 0.6.0 — 2026-12-24 ("Opensky Bridge" + instant commands + Call Me)

Sir asked to add three open-source projects. ULTRON integrates them
honestly — no copied code, no rebranding:

- **Opensky Skydive Mode** (separate app by Saad Kamal, MIT License,
  https://github.com/saadkamal/opensky): ULTRON detects it, and only
  after Sir's explicit approval downloads the official signed Windows
  installer from GitHub Releases (verified v0.9.13,
  Opensky-0.9.13-win-x64-Setup.exe, 192,479,384 bytes, SHA-256 checked
  against the release digest/SHA256SUMS; mismatch or unverifiable =
  refused/deleted), then launches the installer only after a second
  confirmation. HUD/Operator/Settings/pet show real status and the
  active engine. Say/type "switch to opensky" / "skydive mode" /
  "opensky open pannu" / "ஓபன்ஸ்கைக்கு மாறு" to launch it ("Switching
  to Skydive Mode, Sir. Press Ctrl+Space and speak."); "switch to
  ultron" focuses ULTRON and never kills Opensky. Not installed =
  honest install guidance, never a silent download. Opensky setup
  (ChatGPT sign-in counts toward plan / Gemini Live streams mic+screen
  / local ~1.9 GB private), approvals, Stop/Esc and its 130-190 MB
  auto-updates happen inside Opensky itself.
- **Native ULTRON improvements** (original code, ideas inspired by
  Opensky and OpenUltron, Apache-2.0, codeWithNitish01/OpenUltron):
  Ctrl+Alt+Space global hotkey toggles the pet command box (Opensky
  owns Ctrl+Space); local commands scroll/click/type/hotkeys/tabs/
  zoom/folders with Ask-mode confirmations for typing/risky keys;
  "point to <thing>" / "enga iruku <thing>" moves the pointer only;
  instant time/date, volume, media, brightness, lock (confirm),
  weather with source; reminders/timers with pet announcement and
  morning brief; "Pilot mode. <goal>" Operator alias; "what's on my
  screen?" preferring the local brain; NVIDIA Nemotron provider +
  setup-nvidia.bat (OmniRoute evaluated, not added: no clearly
  documented API found).
- **Call Me** (agentring, Apache-2.0, mutonby/agentring): ULTRON can
  ring Sir's phone via the hosted agentring MCP
  (https://agentring.io/mcp). Pair the app by QR at agentring.io
  (free plan: 1 phone, 10 call minutes/month, 100 messages/day), run
  setup-agentring.bat to save the key hidden in backend\.env, then
  say "call me" / "enakku call pannu". "Call me when done" arms a
  completion call. Auto-call triggers are OFF by default, with quiet
  hours (22:00-07:00) and a daily cap; transcripts are stored in the
  activity log. Hosted voice AI hears the call; self-hosting is
  possible but needs Docker+Firebase+voice key (roadmap).
- **Roadmap (evaluated, not in 0.6.0, no dates promised):** Android
  companion + QR/Tailscale PC-phone link, Telegram bridge, Voice ID,
  webcam vision + palm stop, agentring self-host guide. Privacy:
  phone link/Telegram/Voice ID/webcam each need explicit consent and
  local-first design before building.
- Tests: backend 383, pet 89, setup helpers 21, frontend build pass.
  Live Opensky install, hotkey, volume/brightness keys, NVIDIA and
  agentring calls are NOT yet proven on Sir's Windows PC/phone.

## 0.5.1 — 2026-12-24 (Windows fix + quality release)

From Sir's real Windows test: UI/UX not like concept, wake not working,
Gemini status unknown, CMD on every open, Chrome not opening, brain
downloaded-not-started, Operator still local. Plus living pet, OpenAI/
Claude/OpenRouter readiness, Operator speed, Brain+ (7B + GPU option).

- **Silent launch**: Desktop shortcut now runs a hidden launcher
  (wscript -> PowerShell). Normal open = app window + pet only: no CMD,
  no backend window, no pip every time (requirements-hash stamps; install
  window only first run / requirements change, closes itself). Backend
  hidden pythonw, logs in `logs\backend.log` (+ `.err.log`), PID files,
  single-instance app focus, error window only on failure with log tail.
  Re-run `create-desktop-shortcut.bat` once after updating. First launch
  after update shows one install window (no stamps yet), then silent.
  `diagnose-ultron.bat` visible debugging; pet Quit ULTRON / stop script
  stop hidden backend.
- **Open Chrome fixed**: root cause was an undefined ActionError crashing
  chat on any launch failure. Robust Windows lookup (Program Files, x86,
  LocalAppData, App Paths, PATH), detached launch, start verification,
  os.startfile fallback, honest language-matched failure reply + logs.
  Deterministic open/search/type commands never go to the LLM and work
  with brain stopped.
- **Brain**: auto-start downloaded brain on launch (default on, toggle),
  Download+Start one click, unmistakable state badges, error + log tail
  (`logs\brain.log`), exact press-this chat guidance en/Tanglish/Tamil,
  demo labelled, no silent cloud switch. Brain+: Qwen2.5-VL-7B catalog
  (verified ggml-org files, ~5.5 GB with mmproj, 16 GB RAM, smarter/
  slower; 3B stays fast default), CPU/GPU (Vulkan) engine toggle with
  CPU auto-fallback, benchmark tok/s. GPU/7B unproven on Intel Arc PC.
- **Gemini + providers proof**: Settings cards for Brain/Gemini/OpenAI/
  Claude/OpenRouter (key saved yes/no, never key, Chat/Operator badges,
  last test), Test = tiny text + tiny vision with pass/fail + simple
  error hints (invalid key, billing/credits, model, quota, offline),
  persisted. Setup helpers `setup-gemini/openai/claude/openrouter.bat`
  masked prompt into `backend\.env`. ChatGPT Plus/Claude Pro/Gemini
  Premium are NOT API access; API billing separate. HUD setup checklist
  ticks from real state; Gemini key saved + Operator local prompts
  one-click switch+test.
- **Wake diagnosable**: pet listener picks English recogniser explicitly,
  mishearing variants (hey ultra), confidence 0.40, READY protocol,
  `logs\wake.log`, pet menu Wake status + Wake test with guidance,
  auto-restart with backoff, fatal errors shown not silent. HUD wake
  honest when Web Speech unsupported in app window (use pet wake).
- **Living pet**: reactions (poke jump/glow, hover tilt, drag squash +
  landing bounce, thinking/speaking, wake excited jump, celebrate,
  error droop/shake, sleepy Zzz) + gentle roam default on (menu toggle,
  pauses for command/bubble/drag/operator/wake), pre-rendered poses,
  transparency preserved.
- **HUD like concept**: central living core hero, glass panels around
  (Brain/Gemini/Memory, Operator/Tasks/Activity, System), bottom voice
  command bar, Sir greeting, real data only. Screenshot-verified
  1280x820, iterated vs concept.
- **Operator speed**: direct-action fast paths (YouTube/Google search,
  Notepad type) bypass vision, planner action batching (one approval,
  max 5, validated, stop on failure), keyboard-first prompt, per-step
  timing + narration in UI, stuck detection. Cloud Gemini closest to
  Skydive speed; local 3B slower; exact Skydive parity not claimed.
- **Tamil/Tanglish**: matrix-tested open/remember/recall/wake/greeting
  en/Tanglish/Tamil brain-stopped, Sir replies same style.

## 0.5.0 "Sir" — 2026-12-24

Desktop app mode, neural voice, Tamil/English/Tanglish, wake phrases,
"Sir" addressing, Gemini hybrid Operator, and screenshot retention.
All v0.4 features, safety approvals, `brain_data`, and database
compatibility preserved.

- **Desktop app mode (not a browser tab)**: backend serves built
  `frontend/dist` with SPA fallback (API routes win; Vite dev on 5173
  unchanged) and `frontend/dist` is included in the zip.
  `app/ultron_app.py` opens a pywebview native window (ULTRON,
  1280x820, pet-derived `app/ultron.ico`) as primary, automatically
  falls back to Edge/Chrome `--app`, then default browser with a clear
  log. pywebview is only in `app/requirements-app.txt`, installed by
  `start-ultron-app.bat`, so app-window dependency failure cannot break
  backend install. `create-desktop-shortcut.bat` creates a Desktop
  ULTRON shortcut via WScript.Shell. Pet double-click/menu opens the app
  window. Closing app window leaves pet + backend running. Honest limit:
  app window + shortcut, not yet a signed `.exe` installer.
- **Voice out (edge-tts)**: `edge-tts==7.4.2` backend dependency with
  lazy optional import. `POST /api/tts` + `GET /api/tts/voices`;
  allowlist `en-GB-RyanNeural` (default), `en-GB-ThomasNeural`,
  `en-GB-SoniaNeural`, `ta-IN-ValluvarNeural`, `ta-IN-PallaviNeural`.
  Tamil script auto-selects Tamil voice; saved voice respected otherwise.
  Markdown stripped, text capped, MP3 cache pruned (200 files / 50 MB),
  clear 503 when Microsoft voice service/internet is unreachable.
  Settings voice picker + real Test voice; HUD/Chat use neural audio
  with built-in speech fallback. Pet fetches MP3 and plays via Windows
  winmm, silent on failure; right-click Voice replies toggle persists.
  Honest: neural voice needs internet (no API key); brain/chat offline.
  Live synthesis/voice IDs not verified from build VM due speech-service
  certificate/proxy failure.
- **Tamil + English + Tanglish, "Sir"**: system prompt understands
  English, Tamil script, Tanglish, replies in same style, addresses him
  only as Sir, never claims inability to open apps. Deterministic parser
  adds `chrome open pannu`, `chrome thira`, `youtube podu`, Tamil-script
  open commands/app/site aliases, Tanglish/Tamil remember/recall.
  Action replies are language-matched + Sir. HUD greeting is
  "Good morning/afternoon/evening, Sir." Mic language persisted:
  `en-IN` English+Tanglish default, `ta-IN` Tamil dictation (HUD toggle
  + Settings).
- **Wake phrases**: shared matcher (backend/JS/pet) for "Hey Ultron",
  "Ultron wake up", "Wake up Ultron", "Daddy is home", "Daddy's home";
  phrase must start utterance; follow-up command supported
  ("Hey Ultron open chrome"). Replies: "At your service, Sir." /
  "Welcome home, Sir. ULTRON is online." Chat text triggers
  deterministically. HUD continuous wake listening toggle is off by
  default, shows mic indicator, ignores non-wake speech, captures next
  command after bare wake, auto-restarts, stops on toggle/unmount;
  browser speech recognition may be online in Edge/Chrome. Pet wake
  toggle is off by default and spawns fixed `pet/wake_listener.ps1`
  (Windows System.Speech grammar limited to wake phrases, no general
  transcription/audio storage); Hey opens pet command box, Daddy opens
  app and can start downloaded brain. PowerShell listener/mic/recognizer
  untested on Windows in build VM.
- **Gemini hybrid Operator**: separate `operator_provider` setting
  (empty = same as Chat for backward compatibility), so Chat can stay on
  local ULTRON Brain while Operator vision uses Gemini cloud. Settings
  Operator provider + vision model, separate Test Chat/Operator buttons,
  Operator page/status show active Operator provider/model and cloud
  privacy banner. Backend loop uses Operator provider; starting local
  Brain preserves explicit cloud Operator. Gemini catalog updated from
  Google docs checked 2026-12-24: default `gemini-3.5-flash-lite`,
  stronger `gemini-3.6-flash`, custom AI Studio model ID still allowed;
  Gemini vision payload omits deprecated temperature.
  `setup-gemini.bat` + `scripts/setup-gemini.ps1` prompt with masked
  input, preserve other `backend/.env` lines, create `.env` from example
  if missing, never echo/log key, and instruct restart + Settings test.
  Docs state Gemini Premium != API key, free AI Studio key required,
  free-tier limits separate, possible AI Studio credits must be checked
  there, cloud screenshots leave PC, local Brain is private fallback.
- **Operator screenshot retention**: planning screenshots remain 1280px
  JPEG; stored thumbnails remain 960px JPEG (roughly a few MB per goal).
  Automatic pruning clears `screenshot_b64` for finished runs beyond the
  newest 20 runs or older than 7 days since last activity, on backend
  startup and after runs finish. Run/step text history stays; active/
  paused runs exempt.
- **Tests/build**: backend pytest **155 passed** (115 existing + 40 new
  v0.5 tests: wake, Tanglish/Tamil, Sir replies, TTS mocked/cache/errors,
  settings, static SPA/API priority/traversal, app-shell fallback, pet
  config/voice/wake/app-open, screenshot retention, Gemini catalog/
  payload/settings/status/loop selection, setup helper masking/CRLF).
  Frontend production build passes and fresh `frontend/dist` packaged.
  Not yet proven on Sir's Windows PC: pywebview/WebView2, Edge `--app`
  fallback, shortcut creation, live edge-tts/Tamil voices, pet winmm
  playback, PowerShell wake listener/mic/recognizer, HUD continuous wake
  in app/Edge, Tamil speech quality, pet transparency/always-on-top,
  nested-path app/pet spawn.

## 0.4.0 "Presence" — 2026-12-24

Jarvis-style HUD home + a desktop pet that stays on screen after the
browser window closes (Moulish's request, with his black/red robot
reference image).

- **HUD Command Center**: animated ULTRON core (rotating rings, waveform,
  pet at the centre) whose colour/motion follow real state — idle,
  listening (mic), thinking (chat in flight), speaking (TTS), working
  (Operator run active), brain stopped, backend offline. Greeting with
  real time of day. Panels show only real data (brain state/model,
  memory count, backend version/DB, operator readiness/screen size,
  tasks, free disk, agents/provider). No invented CPU/reasoning/latency
  numbers. Bottom voice/text command bar wired to `/api/chat` (so
  "open chrome" works from home via the v0.3.3 action layer), reply
  card, voice-reply toggle, working quick chips (Open Chrome/YouTube,
  memory recall, Operator, Brain). Approvals, create-task, task list and
  recent activity preserved below the HUD.
- **Desktop pet** (`pet/ultron_pet.py`, Tkinter + Pillow, no new deps):
  frameless, always-on-top, transparent background on Windows
  (transparentcolor key; asset flattened so dark armor is preserved),
  ~240px tall, draggable with click-vs-drag detection, float/bob +
  pulsing hologram ring coloured by state. Single click opens a command
  box (POST `/api/chat` on 127.0.0.1, reply speech bubble, thinking
  state, honest offline bubble); double-click opens the HUD;
  right-click menu: Open ULTRON, Command, Start/Stop Brain (label
  reflects real brain status), Mini mode, Quit pet. Polls health +
  brain + operator status every 3s; never crashes on connection errors.
  Single-instance via `logs/pet.pid`; `stop-ultron.bat` stops the pet by
  that PID (python processes only). Asset: his reference robot matted
  from the black background by edge flood-fill + interior hole fill
  (transparent corners verified programmatically), 348x560, ~308 KB;
  smaller copy in `frontend/public/` for the HUD core. Drawn fallback if
  the asset is missing.
- **Launcher**: `start-ultron.bat` starts the pet after READY via
  relative paths (`pet\start-pet.bat`, which spawns pythonw from inside
  the venv folder so bracket/comma folder names cannot break it) and
  tells him the manual fallback if spawning fails; launcher never fails
  because of the pet. Closing the browser keeps the pet; closing the
  Backend window puts the pet honestly offline.
- **Backend**: `/api/status` now also returns real `memory_count` and
  `disk_free_bytes`. No other API changes; brain_data/db compatible.
- Tests: pet logic (state mapping, click threshold, mock-HTTP snapshot/
  chat/brain-toggle, asset alpha, key flattening, single-instance) plus
  all existing suites; frontend build passes. Windows transparency /
  always-on-top / Tkinter behaviour not testable in the build VM —
  verified by inspection + headless tests only.

## 0.3.3 — 2026-12-24

- Assistant action layer in AI Chat: "open chrome/edge/notepad/calculator/paint/file explorer/vs code", "open youtube" and other websites, "remember ...", "what do you remember", "create task ...", and "operator: <goal>" are now executed by ULTRON itself before the language model sees them, so chat no longer replies that it cannot open applications. Windows app lookup now checks standard Chrome/Edge/VS Code install folders (they are not on PATH). System prompt updated to match.

## 0.3.2 — 2026-12-24

- Fix: launcher could not open Backend/Frontend windows when the ULTRON folder path contained parentheses/comma (e.g. Downloads\ULTRON (3) ,ETA\ULTRON). Launcher now starts them with relative paths.

## 0.3.1 — 2026-12-24

- Fix: Python 3.14 on Windows could not install pinned Pillow 11.0.0 / pydantic 2.10.4 (no prebuilt wheels, source build failed). Bumped to Pillow 12.0.0 and pydantic 2.12.5, both verified to ship cp314 Windows wheels. No other changes.


## 0.3.0 "Brain" — 2026-12-24
ULTRON gets its own built-in local brain: chatbot + autonomous Operator
control from the same app, no separate Ollama install, no API key.
- New **ULTRON Brain** page: model cards with download size + RAM guidance,
  live progress bar, cancel/resume, Start/Stop, delete, and one-click
  "Use for Chat + Operator". Starting a model wires it to AI Chat and
  (for the vision model) Operator automatically.
- Brain manager (`backend/app/brain/local.py`, original code): downloads
  the official llama.cpp engine archive for your OS/arch from
  github.com/ggml-org/llama.cpp releases (newest nightly `bNNNNN` build
  with a matching asset, pinned verified fallback `b13683`) and open Qwen
  GGUF models from Hugging Face. Only hardcoded official URLs; model files
  are size- and SHA-256-verified; downloads resume from `.part` files;
  disk-space check before starting; archive extraction is
  path-traversal-safe. Everything lands in `brain_data/` (not in the zip).
- Model catalog: **Qwen2.5-VL 3B Q4_K_M + mmproj (Chat + Vision,
  recommended, ~2.8 GB, 8 GB RAM)** powers both chat and Operator screen
  vision; Qwen2.5 1.5B (~1.1 GB, 4 GB RAM) fast text chat; Qwen2.5 3B
  (~2.1 GB) smarter text chat. Text-only models cannot see the screen and
  ULTRON says so clearly instead of guessing.
- Engine runtime: llama.cpp server subprocess bound to 127.0.0.1:8081
  only, argument-list spawn (no shell), health-checked startup, log file
  at `brain_data/logs/brain-server.log`, clean stop (process-tree kill on
  Windows if needed), clear port-busy error. Supports both `llama-server`
  and the unified `llama serve` binary.
- New provider **"ULTRON Brain (built-in, free)"** is first in Settings and
  the default for new installs; existing saved settings are untouched.
  Chat and Operator vision use its OpenAI-compatible
  `/v1/chat/completions` (image_url data URI for screenshots). Ollama and
  API-key providers keep working. Demo mode still works before any
  download; the app never requires the brain download to open.
- API: `GET /api/brain/status`, `POST /api/brain/download`,
  `POST /api/brain/download/cancel`, `POST /api/brain/start`,
  `POST /api/brain/stop`, `POST /api/brain/use`,
  `DELETE /api/brain/models/{id}`. `/api/status` and diagnostics now
  include brain state. `stop-ultron.bat` also stops the brain port 8081.
- Live-tested on Linux: engine + 1.5B model downloaded through the
  manager (checksum-verified), started, real chat reply; Qwen2.5-VL 3B +
  mmproj started and a real Operator-planner vision call returned valid
  JSON click coordinates inside a synthetic test button. Vision steps on
  the shared-CPU test VM took minutes — PC speed will vary.
- Honest limits: first download is a few GB and needs internet; CPU build,
  so speed/quality depend on the PC; a 3B model is not ChatGPT-level and
  Operator clicking can miss (Ask mode + small goals recommended); no
  `.exe` installer or wake word yet; live-tested on Linux, first Windows
  run still to be proven on Moulish's PC.

## 0.2.0 "Operator" — 2026-12-24
ULTRON becomes a ChatGPT-style assistant plus a computer operator.
- Operator: real screen screenshot, mouse move/click, typing, key presses,
  and scrolling via pyautogui, with a big STOP button, Ask-mode approvals
  for risky steps, and a top-left-corner mouse emergency abort.
- Operator goal mode: give ULTRON a goal; it plans steps, shows each step,
  and executes with approvals. With a vision model connected (Ollama
  `qwen2.5vl` or a vision API model) it uses screenshots to decide actions.
  With no model connected it uses a clearly labelled demo planner; manual
  screenshot/click/type controls are always real.
- Settings: provider and vision-model selection, connection test.
- Launcher rewritten (`start-ultron.bat`): checks Python >= 3.10 and
  Node/npm with clear install guidance, creates the venv if missing,
  installs backend packages on every run (so upgrades pick up new
  dependencies like pyautogui automatically), installs frontend packages
  on first run, starts backend/frontend in their own windows via
  `scripts\run-backend.bat` / `scripts\run-frontend.bat`, and polls the
  backend health endpoint (then the frontend) for up to 60 seconds.
  The browser opens only after both answer — no more silent
  "Backend offline" page. On failure the launcher stays open, shows the
  last 30 log lines, and points to `diagnose-ultron.bat`.
- New `stop-ultron.bat` (stops only what listens on ports 8000/5173) and
  `diagnose-ultron.bat` (versions, venv/packages presence, health checks,
  log tails; changes nothing). Backend/frontend output now goes to
  `logs\backend.log` and `logs\frontend.log`.
- `start-ultron.sh` rewritten with the same checks and health polling for
  Linux/macOS, log files, and Ctrl+C cleanup of the processes it started.
- README rewritten for beginners: install, first Operator test, free
  Ollama brain option, own-API-key option, demo mode, safety, and
  backend-offline troubleshooting.

## 0.1.0 — 2026-12-23
First working ULTRON build.
- Backend: FastAPI + SQLite/SQLAlchemy; modular core orchestrator, brain/providers (OpenAI, OpenRouter, Gemini, Anthropic, Ollama), 7-agent registry with real tools, tool allowlist, security (workspace restriction, approval gate, audit log, secret redaction), memory (conversations, memories, projects, tasks), task engine with plan/verify/retry/cancel, automation scheduler, WebSocket task channel, SSE chat streaming, local demo brain when no API key is configured.
- Frontend: React + TypeScript + Vite + Tailwind + Lucide; 11 pages (Command Center, AI Chat with voice in/out, Agents, Projects, Research, Browser, Files, Computer Control, Automations, Memory, Settings); dark navy/cyan/violet glass design; backend-offline guidance; approval prompts.
- Tauri 2 desktop scaffold in `src-tauri/` (not built — requires Rust/MSVC on Windows).
- Windows `start-ultron.bat` + Linux/macOS `start-ultron.sh`, README, DEVELOPMENT_STATUS.
- Tests: 16 backend pytest tests passing; frontend production build passing.
