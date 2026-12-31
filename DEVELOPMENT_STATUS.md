# ULTRON — Development Status

Last updated: 2026-12-24 · Version 0.7.0
Built on Linux (Python 3.12, Node 24). Target: Sir's Windows laptop
(Core Ultra 5 125H, 16 GB RAM, Intel Arc iGPU, Python 3.14.6, Node 24,
Edge available; current install reported under nested Downloads path
with parentheses/comma, so launchers use relative paths + fallbacks).
**Verified here:** backend pytest 383 passed, pet 89, setup helpers 21 (v0.6.0), frontend production build,
pet/app `--check` logic, mocked TTS/Gemini vision, static dist serving.
**Not proven on Sir's Windows PC:** signed `.exe` (not built), pywebview/
WebView2 window, Edge `--app` fallback, Desktop shortcut creation, live
edge-tts/Tamil voices, pet winmm playback, PowerShell System.Speech wake
listener + mic/English recognizer, HUD continuous wake in app/Edge,
Tamil speech quality, pet transparency/always-on-top, nested-path spawn.
Batch/PowerShell files are CRLF and inspected/unit-tested where possible;
first Windows run is the real test.


## What changed in 0.6.0 — "Opensky Bridge" (2026-12-24)

Opensky (MIT, Saad Kamal) integrated as an optional separate Skydive
Mode engine ULTRON detects/downloads-with-approval (SHA-256 verified
official installer v0.9.13, 192,479,384 bytes)/launches; switch
commands EN/Tanglish/Tamil both ways; active-engine state in HUD/pet.
OpenUltron-inspired (Apache-2.0) original features: instant commands,
reminders/morning brief, Pilot alias, screen explain, NVIDIA provider.
agentring (Apache-2.0) Call Me via hosted MCP: call/message commands,
completion-call arming, quiet hours/cap, transcripts. Roadmap:
Android companion/QR-Tailscale, Telegram, Voice ID, webcam palm-stop.
Not proven on Sir's PC/phone: Opensky install/focus, global hotkey,
volume/brightness/lock, NVIDIA live, agentring live call.

## What changed in 0.5.0 — "Sir" (app, voice, wake, Gemini hybrid)

User asks folded into one build: understand/speak Tamil + English, wake
on "Hey Ultron" and "Daddy is home", address him only as Sir, edge-tts
Ryan voice, app on laptop not browser; plus screenshot-retention cleanup
and Gemini cloud brain for Skydive-like Operator speed (Gemini Premium
separate from API key).

- **Desktop app mode**: FastAPI serves `frontend/dist` static + SPA
  fallback after API routers; unknown `/api/*` stays JSON 404; path
  traversal contained; Vite 5173 dev unchanged. Release zip includes
  fresh `frontend/dist`. `app/ultron_app.py`: pywebview primary
  (1280x820, min 900x600, icon), Edge/Chrome `--app` fallback, default
  browser last resort; backend wait, single-instance PID, `logs/app.log`,
  `--check`. `app/requirements-app.txt` separate pywebview only;
  `start-ultron-app.bat` installs backend reqs, waits health, starts pet,
  tries app deps once (`logs/.app-deps-tried`), spawns pythonw via
  relative path. `create-desktop-shortcut.bat` uses WScript.Shell +
  `app/ultron.ico`. Pet double-click/menu opens app shell. Old
  `start-ultron.bat` browser flow preserved and labelled fallback.
  Honest: app window + shortcut, not signed `.exe`.
- **Voice**: `backend/app/voice/tts.py`, `api/voice_routes.py`,
  `edge-tts==7.4.2` (PyPI deps checked for cp314/pure wheels; lazy
  optional import so backend starts if broken). Allowlist Ryan default,
  Thomas, Sonia, Valluvar, Pallavi. Tamil script auto-selects Tamil
  voice; explicit/saved voice logic; markdown strip, 1200-char cap,
  hash cache in `logs/tts-cache`, prune 200 files/50 MB, 400 invalid/
  empty, 503 offline/service. Settings `tts_voice` + `speech_lang`
  persisted/validated. Frontend `voice.ts` neural audio + speechSynthesis
  fallback; Settings picker/test; HUD/Chat neural replies. Pet
  `fetch_tts_mp3` + Windows winmm playback, silent failure, persisted
  voice toggle. Live edge-tts from VM failed certificate verification to
  Microsoft speech host (proxy/MITM), so synthesis/IDs unproven live.
- **Language/Sir**: wake matcher backend/JS/pet; Tanglish/Tamil open
  parser + aliases; remember/recall Tanglish/Tamil; language-matched Sir
  replies; system prompt English/Tamil/Tanglish same-style + Sir-only +
  action capability; demo/operator templates Sir. HUD greeting Sir,
  EN/Tanglish vs Tamil mic toggle persisted, Chat examples. Frontend/
  backend user-facing Moulish/macha sweep clean except prompt forbidding
  those forms and historical comments/docs.
- **Wake**: chat deterministic; HUD continuous Web Speech toggle off by
  default, final-result only, non-wake ignored/not shown, bare wake
  captures next command 12s, wake+command executes via backend, auto-
  restart, permission errors disable with note, unmount stops. Privacy:
  HUD recognition may be online in Edge/Chrome. Pet toggle off by
  default, fixed `pet/wake_listener.ps1` System.Speech grammar only,
  stdout WAKE lines, reader thread, stop on toggle/quit, error bubble;
  Hey opens command box, Daddy opens app + may start downloaded brain.
  No audio stored/general transcription in pet listener. PS syntax not
  executable in VM (no pwsh/powershell).
- **Gemini hybrid**: `operator_provider` setting (empty=same as Chat),
  effective resolution in store/loop/status/diagnostics; Settings
  separate Operator provider/vision + Test Chat/Operator; Computer/HUD
  cloud privacy banner; Brain start/use preserves explicit cloud
  Operator; changing operator/chat-follow clears stale vision model.
  Gemini catalog checked against official Google docs search results
  2026-12-24: `gemini-3.5-flash-lite` GA multimodal default,
  `gemini-3.6-flash` stronger; custom vision ID allowed; vision payload
  omits deprecated temperature. `setup-gemini.bat` CRLF relative path ->
  `scripts/setup-gemini.ps1` masked SecureString prompt, creates `.env`
  from example, preserves other lines, replaces/dedupes GEMINI_API_KEY,
  never prints/logs key, restart + Settings test instructions. Docs:
  Premium != API key, AI Studio free key, free-tier separate, possible
  credits check in AI Studio only, screenshots leave PC, local fallback.
  No live Gemini call (no key in build env); payload/loop mocked.
- **Screenshot retention**: 1280px JPEG planning image unchanged, 960px
  stored thumbnail unchanged. `prune_old_screenshots` clears only
  `screenshot_b64` for terminal runs beyond newest 20 or >7 days since
  last activity; startup lifespan + `_finish` after terminal run;
  best-effort, never blocks backend/run; text history preserved; active/
  paused exempt. Docs/UI state roughly few MB/goal + auto-clean.
- **Verification**: `backend/.venv/bin/python -m pytest -q` = **155
  passed** (115 existing + 40 new in `test_sir_voice.py`). Frontend
  `npm run build` passes (tsc + Vite). Pet/app check and live backend
  smoke to be recorded in final packaging report if rerun. Windows-only
  paths above remain first-run verification on Sir's PC.

## What changed in 0.4.0 — Presence (HUD + desktop pet)

User ask: Jarvis-style UI/UX but ULTRON, plus "window close panna oru
small pet screen la varanum" with his black/red chibi-robot reference
image. PC: Core Ultra 5 125H, 16 GB RAM, Intel Arc iGPU, ~444 GB free.

- **HUD home** (`frontend/src/pages/CommandCenter.tsx` rewritten):
  animated SVG core (rings/waveform/pet image) driven by real state
  (idle/listening/thinking/speaking/working/brain-stopped/offline),
  greeting + real clock, real-data panels only (brain, memory count,
  backend, operator, tasks, disk free via new `/api/status` fields
  `memory_count` + `disk_free_bytes`), voice/text command bar to
  `/api/chat` with reply card + TTS toggle + working quick chips.
  Approvals/create-task/tasks/activity preserved. CSS animations in
  `index.css` with prefers-reduced-motion support. Stacks below xl.
- **Desktop pet** (`pet/ultron_pet.py`): Tkinter + Pillow, frameless,
  topmost, Windows transparentcolor (magenta key; asset pre-flattened
  over black with alpha cut so armor edges stay dark, no magenta in the
  robot), draggable, click=command popover+bubble, double-click=HUD,
  right-click menu (Open/Command/Brain toggle/Mini/Quit), 3s polling of
  health+brain+operator, single-instance pid file in `logs/pet.pid`,
  drawn fallback if asset missing, `--check` headless self-test.
  Logic (state map, click threshold, HTTP client, brain toggle, key
  flattening, pid guard) unit-tested with mock HTTP in
  `backend/tests/test_pet.py`.
- **Asset**: reference image matted by edge flood-fill over near-black
  pixels + morphological closing to refill visor/armor-shadow pockets
  that leaked through dark seams; alpha feather + slight erosion to
  trim halo. `pet/assets/ultron-pet.png` 348x560 RGBA ~308 KB,
  transparent corners + opaque centre verified; 261x420 copy in
  `frontend/public/ultron-pet.png` for the HUD. Dark-desktop composite
  looks clean; on light backgrounds a faint dark halo remains (honest).
- **Lifecycle**: `start-ultron.bat` calls `pet\start-pet.bat` after
  READY (relative paths; pythonw spawned from inside
  `backend\.venv\Scripts` so parenthesis/comma paths cannot break
  spawning; failure only prints the manual fallback, launcher still
  succeeds). `stop-ultron.bat` stops the pet via its pid file
  (python* process check) before the port sweep.
- **Not verified here**: real Windows transparency/always-on-top/
  click-through, Tkinter rendering, pet spawn from his nested Downloads
  path, HUD in his Edge. Needs his first run + photo if anything is off.

## What changed in 0.3.0 — ULTRON Brain (built-in local model)

User ask: an Ollama-like brain *inside* ULTRON so the chatbot and the
autonomous Operator run from the same app, no separate Ollama install.
Implemented as original ULTRON code on open-source parts (no Ollama code
or branding copied; ULTRON Brain is the runner/manager, the model weights
are open Qwen models — not a newly trained model).

- **Manager** `backend/app/brain/local.py`: catalog, download manager,
  engine runtime, status. Downloads only from hardcoded official URLs:
  llama.cpp release archives from github.com/ggml-org/llama.cpp and GGUF
  models from huggingface.co. Verified 2026-12-24 via GitHub/HF APIs and
  archive listings: nightly `bNNNNN` prereleases carry the binaries
  (versioned vX.Y.Z releases do not); archives contain both
  `llama-server` and unified `llama` (`serve` subcommand) — both
  supported, llama-server preferred. Asset resolution asks the GitHub API
  for the newest release with a matching asset
  (`llama-bNNNNN-bin-win-cpu-x64.zip`, `...-ubuntu-x64.tar.gz`,
  `...-macos-arm64.tar.gz`, arm64 variants) and falls back to pinned
  verified build `b13683` if the API is unreachable/rate-limited.
- **Catalog** (sizes + SHA-256 verified against HF API/HEAD 2026-12-24):
  Qwen2.5-VL-3B-Instruct Q4_K_M (1,929,901,056 B) + mmproj Q8_0
  (844,757,728 B) from ggml-org — recommended, Chat + Vision, 8 GB RAM;
  Qwen2.5-1.5B-Instruct Q4_K_M (1,117,320,736 B) from Qwen — fast text,
  4 GB RAM; Qwen2.5-3B-Instruct Q4_K_M (2,104,932,768 B) — text, 8 GB RAM.
- **Downloads**: background thread, progress (bytes/total/percent/phase),
  resume via `.part` + HTTP Range, cancel (keeps partial), disk-space
  pre-check, size + SHA-256 verification before use (bad checksum deletes
  the file), path-traversal-safe zip/tar extraction (relative symlinks
  allowed), stored under `brain_data/` (engine/, models/, logs/),
  excluded from the zip and git. Delete-model only touches catalog
  filenames inside `brain_data/models/`.
- **Runtime**: engine subprocess, argument list only (no shell), bound to
  127.0.0.1:8081 (`ULTRON_BRAIN_PORT` override), `-m` model + `--mmproj`
  for vision, `-c 8192`, `--alias <catalog-id>`, `--jinja`, stdout/stderr
  to `brain_data/logs/brain-server.log`, background health polling
  (`/health`, up to 180 s) with log tail in the error message, port-busy
  pre-check with a clear message, terminate → wait → process-tree kill
  (`taskkill /T /F` on Windows). Backend shutdown stops the brain so it
  is not orphaned; `stop-ultron.bat` also clears port 8081.
- **Provider integration**: `ultron-brain` provider first in the list and
  default for new installs (existing saved settings untouched; demo mode
  until a model is downloaded, app opens without the download). Chat and
  Operator vision POST OpenAI-compatible `/v1/chat/completions` on
  127.0.0.1:8081 (vision: `image_url` data URI, temperature 0). Clear
  errors for not-downloaded / downloaded-but-stopped / model mismatch /
  text-only-model-can't-see. Ollama + API-key providers unchanged.
  CPU-slow timeouts raised to 300 s for brain chat/vision.
- **Frontend**: new ULTRON Brain page (nav after AI Chat) — status badge,
  3-step guide, model cards (size, RAM, Chat+Vision/Chat-only badges),
  Download/Resume/Cancel with progress bar polling every 1.5 s,
  Start/Stop, "Use for Chat + Operator", Delete with confirm, honest
  notes. Every control wired to a real `/api/brain/*` endpoint.
  Settings/Chat/Command Center text made brain-aware (no "add a key"
  nagging for the built-in brain). Premium navy/cyan/violet glass kept.
- **API**: `GET /api/brain/status`, `POST /api/brain/download`,
  `POST /api/brain/download/cancel`, `POST /api/brain/start` (also wires
  Settings provider/model/vision to the started model),
  `POST /api/brain/stop`, `POST /api/brain/use`,
  `DELETE /api/brain/models/{id}`. `/api/status` + diagnostics include
  brain state. All brain actions audit-logged. Safety approval behaviour
  for the Operator is unchanged.

### Verification (0.3.0)
- Backend pytest: 101 passed (82 existing + 19 new brain tests: catalog
  integrity/official URLs, asset mapping, API resolve + pinned fallback,
  resume download, checksum rejection, cancel-keeps-partial, archive
  traversal refusal, full mocked engine+model download worker, disk-space
  guard, status transitions, delete safety, command construction for
  vision/text/unified binary, port-busy, real subprocess start/stop with
  a fake llama-server + provider chat/vision calls, payload shaping,
  text-only guard, clear errors, API routes). Frontend `npm run build`
  passes.
- Live smoke on this Linux VM through the real manager code path
  (2026-12-24): downloaded engine `llama-b13683-bin-ubuntu-x64.tar.gz`
  + Qwen2.5-1.5B Q4_K_M (1,117,320,736 B, SHA-256 verified by the
  manager), extracted, started `llama-server` on 127.0.0.1:8081
  (healthy/running after 36.2 s including model load on this shared-CPU
  VM), real chat completion via `providers.chat_llm("ultron-brain", ...)`
  replied in 7.6 s: "I am ULTRON, Moulish's personal AI assistant, and I
  can help with a wide range of tasks and provide information to assist
  him." Then stopped cleanly (state `stopped`).
- **Needs Moulish's Windows PC**: extract zip, `start-ultron.bat`,
  Brain page → Download Qwen2.5-VL 3B (~2.8 GB) → Start → chat reply →
  Operator screenshot goal in Ask mode. Windows engine zip
  (`llama-b13683-bin-win-cpu-x64.zip`, 27,768,909 B) contents verified by
  listing (`llama-server.exe` + `llama.exe` + DLLs present); not executed
  on Windows here.
- Live vision smoke (2026-12-24, same VM): Qwen2.5-VL-3B Q4_K_M +
  mmproj Q8_0 downloaded and SHA-256-verified against the catalog
  hashes, engine started with `--mmproj` (healthy after 93.2 s model
  load), then `providers.vision_chat` with the real Operator planner
  prompt + a synthetic 800x500 screenshot (red "CLICK ME" button,
  centre 400,240) replied in 176.5 s with strict JSON
  `{"action": "click", "params": {"x": 380, "y": 240}, ...}` — inside
  the button — and `planner.parse_plan` accepted it. A description call
  (128.3 s) correctly read the image text. Stopped cleanly. NOTE: this
  VM is shared-CPU throttled (1.5 CPU), so per-step vision took minutes;
  Moulish's PC speed depends on its CPU/RAM and may differ a lot.
  Brain vision timeout is 600 s for this reason. (The VL files were
  fetched with a parallel-range helper after this VM's proxy kept
  dropping long single connections; the manager's own sequential
  download path was proven end-to-end by the 1.5B smoke above, and it
  correctly rejected + deleted a corrupted partial file by checksum
  during testing.)

## What changed in 0.2.0 (carried over)


### Operator (computer control) — new
- Real screenshot, mouse move/click, typing, key presses, scroll via
  pyautogui (new backend dependencies, installed automatically by the
  launcher on every run).
- Goal mode: plan → show steps → execute with approvals. Ask mode is the
  default; risky actions (delete/overwrite, install, system changes,
  send, purchase, sensitive accounts) require explicit approval.
- Big STOP button in the UI; mouse to top-left corner = emergency abort
  (pyautogui failsafe).
- Vision: with a vision model connected (Ollama `qwen2.5vl` or a vision
  API model) the Operator uses screenshots to decide actions. With no
  model connected, a clearly labelled demo planner is used; manual
  screenshot/click/type controls are always real, never faked.
- Settings gained provider/vision-model selection and connection test.

### Launcher + docs — rewritten (the v0.1.0 "Backend offline" fix)
- `start-ultron.bat`: one double-click. Checks Python >= 3.10 (with
  Microsoft Store stub guidance) and Node/npm, creates `backend\.venv`
  if missing, runs `pip install -r backend\requirements.txt` on **every**
  run (fast when satisfied; this is how pyautogui arrives on upgrade),
  `npm install` only when `frontend\node_modules` is missing. Every step
  is error-checked and stops in-window with a readable error + `pause`.
- Backend/frontend start in their own windows via
  `scripts\run-backend.bat` / `scripts\run-frontend.bat`, output to
  `logs\backend.log` / `logs\frontend.log`. If a service already answers,
  it is reused instead of starting a duplicate.
- The launcher polls `GET http://127.0.0.1:8000/api/health` (~1s, up to
  60 tries), then `http://127.0.0.1:5173/`, and opens the browser **only**
  after both answer. On timeout it prints the last 30 log lines, likely
  causes, and points to `diagnose-ultron.bat` — no silent broken page.
- New `stop-ultron.bat`: stops only processes listening on ports
  8000/5173, with a warning that it stops whatever is on those ports.
- New `diagnose-ultron.bat`: Python/Node/npm versions (or NOT FOUND),
  venv/packages/scripts presence, backend health body or FAILED,
  frontend check, last 30 lines of both logs. Changes nothing; ends with
  "photograph this whole window".
- `start-ultron.sh`: same checks/polling/logging for Linux/macOS,
  curl with python3-urllib fallback, Ctrl+C cleanup of only the
  processes it started, best-effort browser open. `bash -n` passes;
  full run is smoke-tested at integration, not during parallel build.
- README rewritten for a beginner: install/upgrade, first Operator test
  (screenshot → manual click/type → small goal in Ask mode), free Ollama
  option (`qwen2.5vl` vision, `llama3.1` chat), own-key option via
  `backend\.env`, demo mode, safety, backend-offline troubleshooting,
  honest limits.

### Verification split (honest)
- **Verified on Linux VM:** backend tests and frontend build (see
  integration notes), `bash -n start-ultron.sh`, docs/launcher inspection.
- **Needs Moulish's Windows PC:** double-click `start-ultron.bat` end to
  end (venv creation or reuse, pip installing pyautogui, health polling,
  browser open), Operator screenshot/click/type on real Windows,
  `stop-ultron.bat` / `diagnose-ultron.bat`, and any live model call
  (Ollama or API key) — no key/model was available in the build
  environment, so live LLM/vision calls remain untested there.

## Carried over from 0.1.0 (still true)

- **Brain:** provider abstraction (ULTRON Brain built-in, OpenAI,
  OpenRouter, Gemini, Anthropic, Ollama), settings in SQLite, keys only
  from `backend\.env`. No model → clearly labelled local demo brain,
  never presented as an LLM. Chat streaming is server-chunked, not
  provider token streaming.
- **Agents/tasks:** registry, tool allowlist, orchestrator, task engine
  with approval gate, audit log with secret redaction, workspace path
  restriction, WebSocket task channel + UI polling.
- **Memory:** SQLite conversations, memories, projects, tasks, settings;
  Memory UI to inspect/edit/delete. No secrets stored in memory.
- **Browser/research:** fetch + extract text from approved URLs, web
  search. No login/form-filling/CAPTCHA bypass by design. Research
  summaries are extractive.
- **Files/projects:** inside the approved workspace only; coding agent
  reads/analyzes and runs allowlisted tests with approval; autonomous
  code writing is not enabled yet.
- **Automations:** interval schedules (every N minutes), run-now, history;
  no event/cron triggers yet.
- **Voice/wake:** edge-tts neural replies (internet, fallback built-in/
  silent pet), en-IN/ta-IN mic, HUD + pet wake listening off by default.
- **Desktop shell:** shipped v0.5 app shell is pywebview/Edge `--app`
  fallback + shortcut; Tauri 2 scaffold in `src-tauri/` remains unbuilt
  future option. Backend window still required.

## Known limitations (plain list)
1. No signed Windows `.exe` installer yet; v0.5 is app window + Desktop
   shortcut + pet, Backend window must stay open.
2. Local Operator goal quality/speed depends on Qwen 3B CPU vision;
   Gemini cloud Operator is faster but needs internet/API key/limits and
   sends screenshots to Google. Demo planner labelled when unconfigured.
3. Batch/PowerShell/pywebview/Edge-app/shortcut/pet transparency/winmm/
   System.Speech wake paths need first real Windows run; build VM cannot
   execute them. Launchers fail loudly with logs/photos requested.
4. Live edge-tts and live Gemini calls untested in build environment
   (speech-service cert/proxy failure; no Gemini key). Payloads, errors,
   settings, loop selection mocked/unit-tested.
5. Tamil/Tanglish deterministic commands tested; free-form Tamil quality
   depends on brain (local 3B imperfect). HUD wake recognition may be
   online in Edge/Chrome; pet wake needs Windows English recognizer.
6. Streaming server-chunked; research extractive; some task execution
   synchronous. No autonomous code writing/email/purchase without
   approval — gated or not-yet-available, never faked.
