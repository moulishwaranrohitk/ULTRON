# ULTRON Backend

FastAPI + SQLite backend for ULTRON v0.5.1 "Sir".

In desktop app mode this backend also serves the built frontend from
`../frontend/dist` at http://127.0.0.1:8000/ (SPA fallback; `/api/*`
routes take priority). Vite dev mode on http://127.0.0.1:5173 still works.

No API key is required for local mode: **ULTRON Brain**
(`app/brain/local.py`) downloads the official llama.cpp engine + an open
Qwen GGUF model into `brain_data/` and runs it on 127.0.0.1:8081,
powering private local Chat and local Operator vision offline. Without a
model downloaded, ULTRON uses clearly labelled demo mode while
screenshot/manual control, memory, tasks, files, projects, automations,
assistant actions, and wake replies remain real.

Normally do not start this by hand — use the Desktop ULTRON icon or
`start-ultron-app.bat` in the ULTRON folder. It creates/uses the venv,
installs `requirements.txt`, starts this backend, waits for health,
starts the pet, and opens the app window (pywebview primary, Edge/Chrome
`--app` fallback). `start-ultron.bat` is the browser/Vite fallback.

## Run by hand (Windows)

```bat
cd C:\Users\mouli\Documents\ULTRON\backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open http://127.0.0.1:8000/api/health — you should see
`{"status":"ok","version":"0.5.1",...}`. `GET /health` works too.
Interactive API docs: http://127.0.0.1:8000/docs

When started by the launcher, output goes to `..\logs\backend.log`.

## Chat vs Operator providers (hybrid)

Settings are separate:

- `provider` / `model` — Chat brain.
- `operator_provider` — Operator vision provider. Empty means same as
  Chat (backward compatible). Set `gemini` to keep Chat on local ULTRON
  Brain while Operator screenshots use fast Gemini cloud vision.
- `vision_model` — Operator vision model override. Empty means Operator
  provider default (see the model table below). Any exact custom model
  ID can be typed in Settings and is kept as-is; a stale model ID that
  belongs to a *different* provider (including retired IDs such as
  `gpt-4o-mini` or `claude-3-5-sonnet-latest` left over after switching
  Operator provider) falls back to the new provider's default instead
  of a guaranteed model-not-found error.
- `tts_voice` — edge-tts voice, default `en-GB-RyanNeural`.
- `speech_lang` — `en-IN` (English+Tanglish) or `ta-IN` (Tamil).
- `brain_engine` — `cpu` (default) or `gpu` (llama.cpp Vulkan build
  in `brain_data/engine-vulkan/` + `-ngl 99` offload). If the GPU
  engine is missing or fails to start, the brain falls back to the
  CPU engine and says so in `GET /api/brain/status`
  (`engine.message`, `engine.active` vs `engine.preference`) — never
  silently.
- `brain_autostart` — bool, **default on**: a downloaded brain starts
  itself in a background thread on backend startup (failures are
  logged and shown in brain status, never block startup).
  `ULTRON_BRAIN_AUTOSTART=0` in `.env` overrides it off.

Any Chat/Operator combination works: Chat always uses
`provider`/`model`, the Operator loop always uses the effective
Operator provider + `vision_model` (verified end to end with
Chat=Anthropic Claude, Operator=OpenAI in
`tests/test_provider_readiness.py`).

### Provider models (checked 2026-12-24)

Defaults are each provider's fast, cheap, image-capable tier, used for
both Chat and Operator vision; stronger options are in the catalog
(`GET /api/providers`) and any exact custom ID can be typed instead.

| Provider | Default (fast vision) | Stronger catalog options |
| --- | --- | --- |
| ULTRON Brain | `qwen2.5-vl-3b` (local) | other Brain catalog models |
| Google Gemini | `gemini-3.5-flash-lite` | `gemini-3.6-flash` |
| OpenAI | `gpt-6-luna` | `gpt-6.1-terra`, `gpt-6.1-sol` |
| Anthropic Claude | `claude-haiku-5-5` | `claude-sonnet-5-6` |
| OpenRouter | `openai/gpt-6-luna` | `anthropic/claude-haiku-5.5`, `google/gemini-3.5-flash-lite`, `anthropic/claude-sonnet-5.6` |

Sources checked 2026-12-24: OpenAI model docs
(https://developers.openai.com/api/docs/models/compare?model=gpt-6.1-terra
and https://developers.openai.com/api/docs/pricing — GPT-6 Luna is the
efficient image-input tier, Terra/Sol stronger); Anthropic models
overview (https://platform.claude.com/docs/en/models/overview — all
current models take text+image input; Haiku 5.5 fastest, Sonnet 5.6
the speed/intelligence balance); OpenRouter catalog/compare pages
(https://openrouter.ai/compare/openai/gpt-6-luna/openai/gpt-6-sol and
https://openrouter.ai/anthropic/claude-sonnet-5.6-20261221 — slugs
above). Request-shape notes from the same docs: current Claude models
reject `temperature`/`top_p`/`top_k` (HTTP 400), OpenAI GPT-6 reasoning
models reject sampling params while reasoning and deprecate
`max_tokens` (ULTRON sends `max_completion_tokens`), so ULTRON omits
temperature on every cloud vision call.

### Provider readiness (`providers_status` + proof test)

- `providers_status` is exposed by `GET /api/status`,
  `GET`/`PUT /api/settings`, `GET /api/diagnostics` and
  `GET /api/operator/status`, keyed by `ultron-brain`, `gemini`,
  `openai`, `anthropic`, `openrouter`. Each entry is exactly
  `{key_saved, selected_chat, selected_operator, model,
  operator_model, last_test}`. `key_saved` is presence only — never
  the key value; for ULTRON Brain it means a model is downloaded.
  `model` is the model a Chat/test call for that provider would use,
  `operator_model` its effective Operator vision model (default when
  not selected for Operator), `last_test` the persisted proof result
  or `null`.
- `POST /api/settings/test-provider {provider?, model?}` tests Chat by
  default or a named provider (Operator vision model when testing the
  Operator provider, Chat model when testing the Chat provider, else
  the provider default). Every cloud provider runs BOTH a tiny text
  call and a tiny vision call (generated red-circle image); ULTRON
  Brain reports downloaded/running/vision state; Ollama runs text
  plus vision for known vision models. Returns `{ok, text_ok,
  vision_ok, message, hint, model, key_saved, tested_at, provider}`
  and persists the result per provider in the `provider_last_tests`
  settings JSON (exposed in Settings; the legacy `gemini_last_test`
  row is kept in sync). No key saved = no network call.
- Error hints are simple Tanglish-friendly fixes mapped from the
  structured HTTP status + provider error code (never message text
  alone): invalid key (401 / `invalid_api_key` /
  `authentication_error`), no billing/credits (OpenAI 429
  `insufficient_quota`/spend limits, Anthropic credit-balance, 
  OpenRouter 402 — with the note that a ChatGPT/Gemini subscription
  is not API credit), model unavailable (404 — hint gives the exact
  default model ID to type), quota/rate limit (429), provider server
  error (5xx/529), and offline/network. OpenRouter errors embedded
  in an HTTP 200 body are detected too. Keys are scrubbed from every
  result, error message and log line.

Operator status/diagnostics also expose effective Operator
provider/model and `operator_cloud` so the UI can show the screenshot
privacy banner.

## Brain + Gemini proof endpoints (HUD checklist)

- `GET /api/status` — everything the HUD checklist needs in one call:
  `brain{state, downloaded, running, starting, installed_models,
  running_model, error, log_tail, log_path, pending_start_model,
  autostart}`, top-level `operator_provider` (`""` = Same-as-Chat),
  `operator_provider_effective`, `operator_model`,
  `gemini{key_saved, is_operator, operator_provider, operator_model,
  model, last_test}` and `providers_status{...}` (above).
  `key_saved` is presence only — never the key.
- `GET /api/brain/status` — full brain status incl. `downloaded`,
  `running`, `starting`, `error`, `log_tail` (engine log is
  `logs/brain.log` relative to the ULTRON root), `autostart`.
- `POST /api/brain/download-and-start {model_id}` — one click:
  downloads if needed, then starts automatically
  (`pending_start_model` in status while downloading). Also
  `POST /api/brain/download {model_id, start_after:true}`.
  Existing `download` / `start` / `stop` / `use` unchanged.
- `POST /api/settings/test-gemini {model?}` — Gemini proof: tiny text
  call **and** tiny vision call (generated test image). Returns
  `{ok, text_ok, vision_ok, message, hint, model, key_saved,
  tested_at}`; `hint` explains 400/403 (invalid key), 404 (type
  `gemini-3.5-flash-lite`), 429 (quota) and network failures in simple
  Tanglish-friendly words. The result is persisted as
  `gemini_last_test` (and `provider_last_tests.gemini`) and exposed
  in `/api/status`, `/api/operator/status` (`gemini`,
  `gemini_key_saved`, `gemini_last_test`, `providers_status`) and
  Settings. `test-provider` with `provider:"gemini"` runs the same
  proof; the other cloud providers behave identically.
- `POST /api/chat` replies carry `action_hint` (null normally). When
  Chat is the local brain but it is not downloaded/stopped/starting,
  the reply gives exact press-this guidance in Sir's language
  (English/Tanglish/Tamil), mode stays `local-demo`, and
  `action_hint{type, brain_state, endpoint, model_id,
  gemini_available, choices}` lets the HUD render the right button.
  Chat is never silently switched to cloud Gemini.
- Deterministic chat commands (open app/site, remember/recall, wake,
  greeting) run before any LLM and work with the brain stopped/not
  downloaded and with every chat provider. App launching verifies the
  process actually started (Chrome hand-off exit 0 = success) and
  reports honest, language-matched failures with audit/activity logs.

## Operator speed + Brain+ (v0.5.1 backend)

- Direct-action fast paths bypass the screenshot/vision round-trip
  when the goal is fully determined by its words, in Chat, the pet,
  the HUD command bar and Operator goals alike: `search youtube for X`
  / `search google for X` / `play X` (opens YouTube **search results**;
  playback is not claimed), Tanglish forms (`youtube la X search
  pannu`, `X play pannu`), and `open notepad and type X`. Anything the
  safety classifier calls risky (e.g. typed text containing
  "password") is not fast-pathed and goes through Operator approval.
- The planner may return a batch (`actions: [...]`, max 5) of
  predictable actions (click field -> type -> Enter) in one vision
  call. One Ask-mode approval covers the batch; every action is
  validated before any runs; execution stops at the first failure.
  Batches may not click after `open_app`/`open_url` (stale
  coordinates) or contain screenshot/clipboard reads. Single-action
  replies keep working unchanged. The prompt prefers keyboard
  shortcuts (Ctrl+L/Ctrl+F/Tab+Enter) and direct search-result URLs
  over mouse hunting. This narrows the latency gap to real-time
  computer-use agents; it is not parity with them.
- Every Operator step persists `planning_ms` (screenshot+vision),
  `duration_ms` (execution only; approval waiting excluded) and a
  `narration` line ("Step 2: clicking the search box, Sir."), all
  returned by the run API plus run-level totals. Existing databases
  gain the columns in place on startup.
- Stuck recovery: if the screen is unchanged after a mutating step,
  the planner is told and must change approach; repeating the
  identical step into an unchanged screen stops the run honestly
  instead of burning max steps (default 25, unchanged). Screenshot
  width stays 1280px (see `app/config.py` for why 1152 was rejected).
- Brain catalog adds `qwen2.5-vl-7b` (Q4_K_M + Q8_0 mmproj, ~5.5 GB,
  16 GB RAM recommended, smarter/slower on CPU; sizes/SHA-256 verified
  against the Hugging Face API 2026-12-24). The 3B stays default.
- `POST /api/brain/benchmark` runs a short generation on the running
  brain and returns tokens/sec + model + active engine; 400 with an
  honest message when the brain is stopped.

## Gemini cloud Operator

Gemini Premium is separate from the Gemini API. Create a free API key in
Google AI Studio with the same Google account, run `setup-gemini.bat` in
the ULTRON folder (masked prompt; writes only `GEMINI_API_KEY` in
`backend\.env`, preserving other lines, never echoing/logging it),
restart the backend, then Settings → Operator provider = Google Gemini →
Save → Test Operator provider.

Free-tier API limits apply separately; AI Studio may offer credits to
eligible accounts — check there, not promised by ULTRON. Cloud Operator
needs internet and sends planning screenshots (1280px JPEG) plus
goal/step context to Google. Local ULTRON Brain/Ollama Operator keeps
screenshots on the PC.

Other keys (`OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`)
go in `backend\.env` the same way (create the key in that provider's
console, paste it only into `.env`, restart the backend, then use
Settings -> Test); Ollama (`OLLAMA_BASE_URL`) remains optional.
**Never share/commit `.env`, paste keys in chat, or put keys in
frontend files.**

## Voice and wake

- `GET /api/tts/voices` lists Ryan/Thomas/Sonia/Valluvar/Pallavi.
- `POST /api/tts {text, voice?}` returns `audio/mpeg` via edge-tts.
  Tamil script auto-selects a Tamil voice. Text is markdown-stripped and
  capped; MP3s are cached under `../logs/tts-cache` with pruning.
  Edge-tts needs internet (Microsoft service, no API key); unavailable
  service returns 503 and UI/pet fall back gracefully. `edge_tts` is
  imported lazily/optionally so a broken voice package cannot stop the
  backend.
- Wake matcher (`app/core/wake.py`, mirrored in frontend/pet) handles
  "Hey Ultron", "Hey Ultra" (mis-hearing), "Hey Ultron wake up",
  "Ultron wake up" and "Daddy is home" plus follow-up commands, only
  at the start of an utterance. Listening is off by default in
  HUD/pet; pet listener is fixed phrase-grammar PowerShell with no
  audio storage.

## Operator notes

- Screenshot + mouse/keyboard use pyautogui. Ask mode is default; risky
  steps wait for approval. Emergency abort: mouse to top-left corner or
  Operator STOP.
- Planning screenshot width default remains 1280px JPEG
  (`ULTRON_SCREENSHOT_WIDTH` override). Stored step thumbnails are 960px
  JPEG, roughly a few MB per goal depending on steps/detail.
- Screenshot retention cleanup runs on backend startup and after a run
  finishes: clears only `screenshot_b64` for finished runs beyond newest
  20 or older than 7 days since last activity. Text history stays;
  active/paused runs exempt.

## Data & safety

- Database: `backend/ultron.db` (override `ULTRON_DB_URL`). Existing
  v0.4 databases/settings remain compatible; new settings default safely.
- Workspace root defaults to project folder; override
  `ULTRON_WORKSPACE` or Settings. File/project access stays inside it.
- Destructive tasks/actions wait for approval. Audit log redacts secrets.
  API keys are read only from environment / `backend\.env` and never
  returned by health/diagnostics/providers/settings endpoints.

## Tests

```bat
cd C:\Users\mouli\Documents\ULTRON\backend
.venv\Scripts\python -m pytest -q
```

v0.5.1 verification in build VM: **155 passed**. Frontend:
`cd ..\frontend && npm run build`. (v0.5.1 backend fixes add
`tests/test_v051_backend.py` and provider readiness adds
`tests/test_provider_readiness.py`; see the coordinator's release
notes for the final count.)
