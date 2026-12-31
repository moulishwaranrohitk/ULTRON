# ULTRON v0.7.0 "Builder"

ULTRON is your personal AI assistant that runs as a **desktop app window**
on your own laptop — with its **own built-in brain**, a Jarvis-style HUD,
a small **desktop pet**, English/Tamil/Tanglish understanding, a neural
spoken voice, wake phrases, and optional fast **Gemini cloud vision** for
the Operator. ULTRON addresses you as **Sir**.

It has five main parts, all in the same app:

1. **Desktop app + pet** — double-click the Desktop **ULTRON** icon (after
   one shortcut setup) or `start-ultron-app.bat`. ULTRON opens as an app
   window, not a browser tab. The pet stays on screen after you close the
   app window; click him for commands, double-click to reopen the app,
   right-click for Brain, voice replies, wake listening, Mini mode, Quit.
2. **ULTRON Brain** — ULTRON downloads an open AI model once (a few GB),
   then runs it on your PC, offline. This can power private local Chat
   and local Operator vision.
3. **AI Chat + voice** — talk or type in English, Tamil script, or
   Tanglish: "open chrome", "chrome open pannu", "குரோம் திற",
   "nyabagam vechuko ...", "enna nyabagam iruku", "Hey Ultron",
   "Daddy is home". Action commands are executed by ULTRON itself, not
   just answered by the model. Spoken replies use edge-tts neural voices
   (Ryan by default; Tamil voices for Tamil script).
4. **Operator** — ULTRON can see your screen and use mouse/keyboard step
   by step, with approvals and a big STOP. Operator vision can stay local
   (ULTRON Brain/Ollama) or use **Google Gemini cloud** for speed while
   Chat stays local.
5. **Wake phrases** — "Hey Ultron" and "Daddy is home" in chat, HUD wake
   listening, or pet wake listening. Listening is **off by default** until
   you turn it on.

In app mode the backend serves the built HUD itself at
http://127.0.0.1:8000/ — no browser tab and no Vite/frontend window are
needed. The brain engine is http://127.0.0.1:8081 (this PC only). The old
browser/Vite flow at http://127.0.0.1:5173 still works as a fallback/dev
mode via `start-ultron.bat`.

> **Honest status:** This is version 0.6.0. It is a desktop **app window +
> Desktop shortcut**, not yet a signed `.exe` installer. Primary app
> window is pywebview (native WebView2 window); if that package/window
> fails on your PC, ULTRON automatically falls back to an Edge/Chrome
> `--app` window (app-like, no tabs/address bar), and only then to a
> default browser tab with a clear log message. The local brain is an
> open Qwen model on llama.cpp — ULTRON Brain is the runner/manager, not
> a newly trained model and not a copy of Ollama. Neural voice needs
> internet; Gemini cloud Operator needs internet and sends screenshots
> to Google. Local Chat/Brain remain offline/private.

---

## v0.6.1 — Safe Lab (2026-12-24)

Say **"lab mode. open chrome"** or use Operator → **Try in Safe Lab**:
ULTRON plans, simulates and assesses the goal without touching mouse,
keyboard or apps, then shows a Lab Report (verdict safe-to-run /
ask-first / blocked). **Run for real** stays behind Ask-mode approval.
Past runs replay step-by-step with an assessor verdict. Say
**"self test"** for a safe score card. Ideas inspired by NVIDIA NOCA
(Apache-2.0); original code, no VM/Docker needed.

**Upgrading to v0.6.1, Sir?** Close ULTRON app + pet, extract the zip
into `the parent folder of your ULTRON folder` and Replace (keys/brain/memory
preserved), run `create-desktop-shortcut.bat` once, open Desktop
ULTRON icon, then try Safe Lab + self test.

## v0.6.0 — Opensky Bridge, instant commands, Call Me (2026-12-24)

**Skydive Mode:** Opensky (by Saad Kamal, MIT License,
https://github.com/saadkamal/opensky) is a separate open-source
Skydive-style voice desktop agent. ULTRON manages it: HUD/Operator/
Settings/pet show whether it is installed/running and which engine is
active. Install happens only with your approval: ULTRON downloads the
official signed Windows installer from GitHub Releases, verifies its
SHA-256, and starts Setup only after a second confirmation. Then say
**"switch to opensky"** (or "skydive mode", "opensky open pannu") and
press **Ctrl+Space** in Opensky to speak. **"Switch to ultron"**
brings ULTRON back; Opensky stays ready and is never killed. Inside
Opensky choose ChatGPT sign-in (counts toward your plan), a Gemini
key (Live streams mic + screen to Google), or local mode (~1.9 GB,
private). Opensky auto-updates itself (130-190 MB) — change that in
its Settings if you prefer.

**Instant commands (no AI call):** "time enna", "volume 40", "sound
kammi pannu", "paatu pause pannu", "brightness kammi pannu", "lock
pannu" (asks first), "weather today" (asks your city once), "remind
me to call Mom at 7", "20 minutes-la remind pannu", "morning brief",
"pilot mode. open calculator", "screen-la enna iruku", "point to the
search button", "scroll down", "next tab". ULTRON hotkey is
**Ctrl+Alt+Space** (pet command box anywhere).

**Call Me:** ULTRON can ring your phone through agentring
(Apache-2.0, https://github.com/mutonby/agentring). Install the
agentring app, sign in at agentring.io (free: 1 phone, 10 call
minutes/month, 100 messages/day), scan the QR code, run
`setup-agentring.bat` and paste your key only there (never in chat).
Then say **"call me"** / **"enakku call pannu"**, or **"call me when
done"**. Automatic calls are OFF until you enable them in Settings;
quiet hours and a daily cap protect you. The hosted voice AI hears
the call; transcripts appear in ULTRON.

**Upgrading to v0.6.0, Sir?** Close the ULTRON app and pet, extract
the zip into `the parent folder of your ULTRON folder` and choose Replace (your
keys, brain and memory stay safe), run `create-desktop-shortcut.bat`
once, then open the Desktop ULTRON icon. In the HUD press **Check
latest** on the Skydive Mode card if you want Opensky.

## v0.5.1 — silent launch, checklist, living pet (2026-12-24)

Update: close ULTRON/pet, extract zip into the **parent** of your current
ULTRON folder (e.g. `the parent folder of your ULTRON folder`), Replace, then run
`create-desktop-shortcut.bat` once (shortcut target changed), then the
Desktop ULTRON icon. First launch may show one install window; after
that opening ULTRON shows only the app window + pet — no CMD, no pip.
Your `backend\.env` (Gemini key), brain download, memory and database
are preserved. HUD setup checklist guides: Brain running (auto-starts),
Operator -> Gemini one-click + Test, Wake on. Pet right-click: Wake
test, Roam On/Off, Quit ULTRON. API keys: `setup-gemini.bat` (free
tier), `setup-openai.bat`, `setup-claude.bat`, `setup-openrouter.bat`
(paid API billing separate from ChatGPT Plus/Claude Pro). Never paste a
key in chat or a screenshot. Brain page: 3B fast, 7B smart, GPU toggle,
benchmark. Logs: `logs\backend.log`, `logs\wake.log`, `logs\brain.log`,
`logs\launcher.log`.

## 1. What you need (one time only)

| Tool | Why | Get it |
|---|---|---|
| Python 3.11 or newer | Runs the backend | https://www.python.org/downloads/ — during install, tick **"Add python.exe to PATH"** |
| Node.js LTS | Only for the old browser/dev launcher; app mode uses the built frontend in the zip | https://nodejs.org/ — pick the **LTS** version |
| Windows | ULTRON is made for Windows first | You already have it |
| ~3 GB free disk + internet (first time) | One-time local brain download | After that, local chat/vision work offline. Neural voice and Gemini cloud need internet when used |

You already installed Python and Node for v0.1.0, so you can skip those.

## 2. Put ULTRON in the right folder

1. Download `ULTRON.zip`.
2. Extract it into your **Documents** folder.
3. The folder must look like this:

   ```
   C:\Users\YourName\Documents\ULTRON
   ```

   Inside it you should see `backend`, `frontend`, `start-ultron.bat`, and
   other files. If you see another `ULTRON` folder inside the `ULTRON`
   folder, move the inner one's contents up one level.

**Upgrading to v0.5.1, Sir?** Close the ULTRON app window, Backend and
Frontend windows, and quit the pet (right-click → Quit pet) if it is
running. Then extract the new zip into the **parent of your current
ULTRON folder** — the folder that contains `ULTRON` — and say yes to
replacing files. Example: if ULTRON lives at
`the parent folder of your ULTRON folder\ULTRON`, extract into
`the parent folder of your ULTRON folder` (not inside the inner `ULTRON` folder).
Your data (`backend\ultron.db`), your key file (`backend\.env`), any
downloaded brain (`brain_data\`), `backend\.venv`, and
`frontend\node_modules` are not in the zip, so they stay safe. After
extracting, run `create-desktop-shortcut.bat` once, then use the Desktop
**ULTRON** icon or `start-ultron-app.bat`.

## 3. Start ULTRON as an app (not a browser tab)

First time only:

1. Open your ULTRON folder.
2. Double-click **`create-desktop-shortcut.bat`** once. It puts an
   **ULTRON** icon with the robot picture on your Desktop.
3. Double-click the Desktop **ULTRON** icon. (Or double-click
   **`start-ultron-app.bat`** in the ULTRON folder — same thing.)

What happens:

- A launcher window checks Python and backend packages. First run can
  take a few minutes while packages install; later runs are faster.
- It starts the Backend window if needed and waits until the backend
  really answers. The backend serves the built HUD, so **no Frontend
  window and no browser tab are needed** in app mode.
- It starts the desktop pet.
- It opens the ULTRON app window. First app run may install the small
  pywebview app-window package separately (`app\requirements-app.txt`).
  If pywebview/pythonnet fails on your Python, ULTRON still opens as an
  Edge/Chrome `--app` window automatically — that is a real fallback,
  not a fake button. Only if both fail does it use a browser tab.
- Wait for `ULTRON IS READY, SIR`, then the app window + pet should be
  visible. Start the Brain from the Brain page/pet if it is not running.

Keep the **ULTRON Backend** window open while you use ULTRON. Closing the
**app window** is fine — pet + backend keep running, and pet commands /
wake listening still work. Closing the Backend window puts the pet
offline; he cannot think or act until ULTRON is started again. If the pet
does not appear, double-click **`pet\start-pet.bat`**.

**Browser fallback/dev mode:** `start-ultron.bat` still works as before:
Backend + Frontend windows + browser at http://127.0.0.1:5173. Use it only
if app mode fails or you are developing the frontend.

**To stop ULTRON:** right-click pet → **Quit pet** (or leave him offline),
press **Stop** on the Brain page if needed, close the app window, then
close the Backend window — or double-click **`stop-ultron.bat`** (stops
pet, backend, frontend dev server, and anything on brain port 8081; close
the app window by hand if it remains).

> If app mode fails, photograph the app launcher window and the Backend
> window/log tail. If pywebview installation failed once and you want to
> retry it after fixing internet/Python, delete `logs\.app-deps-tried`
> and run `start-ultron-app.bat` again; until then Edge `--app` fallback
> is used.

## 4. Give ULTRON its brain (the new part — 3 clicks)

1. In ULTRON, open the **ULTRON Brain** page (left menu).
2. On the **Qwen2.5-VL 3B (Chat + Vision)** card — the recommended one —
   press **Download**. One-time download, about **2.8 GB** (model + vision
   part) plus a ~28 MB engine. Watch the progress bar; you can cancel and
   resume later. Needs internet this one time.
3. When it says downloaded, press **Start**. Loading into memory can take
   up to a minute on CPU. Wait for the green **Running** badge.
4. Done. ULTRON wires this brain to **AI Chat**. Operator vision uses it
   too **unless** you selected a separate Operator provider in Settings
   (for example Gemini cloud for speed) — starting the local brain does
   not overwrite that choice. Go chat, or give the Operator a small goal.

That's it for local mode — no Ollama, no API key, no `.env` editing.
After the download, Chat and **local** Operator vision work **fully
offline** on your PC. If you later choose Gemini as Operator provider,
only Operator screenshots go to Google; Chat can stay local.

### Which model should I pick?

| Model | Download | RAM | Can do |
|---|---|---|---|
| **Qwen2.5-VL 3B (Chat + Vision)** ⭐ recommended | ~2.8 GB | 8 GB+ | Chat **and** Operator screen vision |
| Qwen2.5 1.5B (Fast Chat) | ~1.1 GB | 4 GB+ | Fast chat only — cannot see the screen |
| Qwen2.5 3B (Smarter Chat) | ~2.1 GB | 8 GB+ | Smarter chat only — cannot see the screen |

Only the VL (vision) model can power autonomous Operator control. With a
text-only model running, ULTRON will tell you clearly instead of guessing,
and the Operator stays in its labelled demo planner.

Brain files live in `Documents\ULTRON\brain_data\` (engine + models + logs).
Delete a model anytime from the Brain page to free disk space. Downloads
come only from the official llama.cpp GitHub releases and Hugging Face
model repos, and model files are checksum-verified before use.

**Everyday use:** Desktop **ULTRON** icon (or `start-ultron-app.bat`) →
Brain page/pet → **Start** if needed → chat / Operator. The brain does
not auto-start with Windows. Saying "Daddy is home" to the pet can open
the app and start a downloaded-but-stopped brain.

## 5. First Operator test (2 minutes)

Do this after the brain is Running. It proves the Operator can see and
touch your PC.

1. Open the **Operator** page. Press **Refresh screenshot** — you should
   see a picture of your own screen.
2. Try the manual controls: type an X and Y position and press **Click**,
   or type some text and press **Type**. Watch your real mouse move.
   (Tip: first open Notepad, so the typing test goes somewhere harmless.)
3. Give ULTRON a small goal, for example:
   *"Open Notepad and type hello from ULTRON"*
   Keep the mode on **Ask** (see Safety). ULTRON looks at the screen,
   plans one step at a time, shows you each step, and waits for your
   approval where needed.

A 3B model on CPU can take a while per step (on the slow shared-CPU test
VM, one vision step took about 3 minutes; a normal desktop CPU should be
faster, but expect patience, not instant) and it can misclick — small,
clear goals work best. It is a real autonomous loop, not ChatGPT-level.
For Skydive-like speed, use Gemini cloud Operator below while keeping
Chat local.

**Screenshot size/storage:** planning screenshots are resized to
**1280px JPEG** before going to the vision model. Stored step thumbnails
are **960px JPEG** in SQLite. A goal is roughly a few MB depending on
step count and screen detail. ULTRON auto-cleans stored thumbnails:
only the **newest 20 finished runs** and screenshots up to **7 days**
after last run activity keep images; older/beyond-20 thumbnails are
cleared on backend startup and after runs finish. Goal/step text history
stays. Active/paused runs are exempt so cleanup never removes a
screenshot mid-run.

## 6. Fast cloud Operator: Gemini hybrid (optional, recommended for speed)

ULTRON can split brains:

- **Chat provider = ULTRON Brain** — private, local, offline chat.
- **Operator provider = Google Gemini** — fast cloud vision for
  screenshots/Operator planning.

That is the recommended hybrid if local Operator steps feel slow.

### Gemini Premium is not an API key

Gemini Premium / AI Pro subscription and the Gemini API are separate.
ULTRON cannot use your Premium login directly. You must create a **free
API key in Google AI Studio** with the same Google account, then give
that key to ULTRON only through the hidden setup prompt:

1. Open Google AI Studio and create/get a Gemini API key.
2. In the ULTRON folder, double-click **`setup-gemini.bat`**.
3. Paste the key into the **hidden** prompt and press Enter. It is not
   echoed, printed, or logged. The helper creates `backend\.env` from
   `.env.example` if needed, preserves other lines, and updates only
   `GEMINI_API_KEY`.
4. Close the Backend window and start ULTRON again (Desktop icon or
   `start-ultron-app.bat`) so the backend reads the new key.
5. Open **Settings**: keep **Chat provider = ULTRON Brain**, set
   **Operator provider = Google Gemini**, leave **Operator vision model**
   empty, press **Save settings**, then **Test Operator provider**.
6. Open Operator. It should show Google Gemini, the vision model, and a
   cloud privacy banner. Start with a small goal in Ask mode.

Default Gemini model is **`gemini-3.5-flash-lite`** (fast, multimodal,
checked against Google model docs on 2026-12-24). **`gemini-3.6-flash`**
is the stronger option in the vision-model list. You can also type any
exact model ID shown in AI Studio into **Operator vision model** if your
account shows a different one. Empty means ULTRON's default.

**Limits/credits:** free-tier API limits apply separately from Gemini
Premium. AI Studio may offer monthly API credits to claim for eligible
AI Pro/Premium accounts — check inside AI Studio; ULTRON cannot promise
eligibility or credits. If limits are hit, Operator will show the API
error; switch Operator back to ULTRON Brain for local fallback.

**Privacy:** cloud Operator needs internet. Every non-demo planning
screenshot (1280px JPEG) plus goal/recent step context is sent to
Google. Chat can remain local, but Operator screenshots leave this PC.
For fully private vision, set Operator provider to ULTRON Brain/Ollama.

> **Key safety:** never paste the Gemini key in chat, frontend files, or
> screenshots. Only `setup-gemini.bat`'s hidden prompt / `backend\.env`
> on your PC.

### Ollama (separate local app, optional)

Install Ollama from https://ollama.com/, run `ollama pull qwen2.5vl`,
put `OLLAMA_BASE_URL=http://127.0.0.1:11434` in `backend\.env`, restart
ULTRON, choose Ollama as Chat and/or Operator provider in Settings, and
press the matching Test button.

### Other API keys (OpenAI / OpenRouter / Anthropic)

Copy `backend\.env.example` to `backend\.env` if needed, fill in one
provider line, restart ULTRON, choose it as Chat and/or Operator provider
in Settings, and test it. Cloud Operator privacy applies to these too:
screenshots are sent to that provider.

### Demo mode (no Operator provider configured)

- Chat uses the local brain if running, otherwise a clearly labelled
  local demo brain (time, date, status, remember/recall, create tasks,
  open commands, wake replies). It is not a real AI model.
- The Operator uses a simple labelled demo planner for goals if its
  provider is not configured. It never pretends to be Gemini/local AI.
- Screenshot, manual click/type, memory, tasks, files, and automations
  are still 100% real.

## 7. "Sir": HUD, voice, Tamil/English, wake phrases, pet

**HUD home (Command Center):** greeting is "Good morning/afternoon/
evening, Sir." A living ULTRON core shows real state — Ready, Listening,
Thinking, Speaking, Working (Operator run active), Brain stopped,
Backend offline. Panels show only real data: brain state/model, memory
count, backend version, Operator provider/model (including cloud warning
when Gemini/cloud vision is selected), tasks, free disk. No fake stats.

**Command bar:** type or use the mic. Examples that really work through
the assistant action layer:

- English: `open chrome`, `open youtube`, `remember my favourite colour is cyan`
- Tanglish: `chrome open pannu`, `chrome thira`, `youtube podu`,
  `nyabagam vechuko en favourite colour cyan`, `enna nyabagam iruku`
- Tamil: `குரோம் திற`, `ஓபன் பண்ணு யூடியூப்`, `என்ன நினைவில் இருக்கு`
- Wake: `Hey Ultron`, `Hey Ultron open chrome`, `Daddy is home`

Deterministic replies match your language and address you as Sir, e.g.
"Opening Google Chrome, Sir." / "Google Chrome open pandren, Sir." /
"Google Chrome திறக்கிறேன், Sir." Free-form chat quality in Tamil/Tanglish
depends on the selected brain; the local Qwen 3B understands some, Gemini
cloud chat (if you select it for Chat) is usually stronger.

**Mic language:** HUD has **EN · Tanglish** (`en-IN`, default) and
**தமிழ்** (`ta-IN`) buttons; Settings has the same choice. Use en-IN for
English + Tanglish names/commands, ta-IN for Tamil-script dictation.
Wake phrases themselves are English in both modes.

**Spoken voice:** Settings → Voice. Default **en-GB-RyanNeural** (British
masculine, Jarvis-like). Alternatives: `en-GB-ThomasNeural`,
`en-GB-SoniaNeural`, Tamil `ta-IN-ValluvarNeural` and
`ta-IN-PallaviNeural`. Tamil-script replies automatically use a Tamil
voice. Press **Test voice** to really call the voice service and play a
sample, then **Save settings**. Voice uses **edge-tts**: Microsoft neural
speech, **no API key, but internet is required** for neural speech.
Chat/local brain stay offline; if neural voice is unreachable, the app
falls back to a built-in voice and the pet stays silent rather than
crashing. HUD/Chat speaker toggles control normal voice replies; wake
replies speak even if normal voice replies are off.

**Wake listening — HUD/app window:** off by default. Turn on
**Wake listening** in the HUD; a red mic indicator shows it is listening.
Say "Hey Ultron" (ULTRON replies "At your service, Sir." and listens for
your next command for a few seconds), "Hey Ultron open chrome" (executes),
or "Daddy is home" ("Welcome home, Sir. ULTRON is online."). Non-wake
speech is ignored by ULTRON and not shown/stored. Honest privacy note:
HUD speech recognition is the app/browser Web Speech API, which in
Edge/Chrome may use an online speech service. Turn wake listening off
when you do not want the mic listened to; leaving the HUD stops it.

**Wake listening — desktop pet (app closed):** off by default. Right-click
pet → **Wake listening On/Off**. The pet starts a fixed PowerShell
listener using Windows System.Speech grammar limited to the wake phrases
only — no general transcription, no audio stored, nothing sent anywhere
by that listener. It needs microphone permission and an English speech
recognizer installed in Windows. "Hey Ultron" shows/speaks the reply and
opens the pet command box. "Daddy is home" shows/speaks the welcome,
opens the app window, and can start a downloaded-but-stopped brain.
If mic/recognizer is unavailable, the pet shows an honest error bubble.

**Desktop pet:** starts with the app launcher, floats always-on-top,
gently bobs over a hologram ring whose colour matches real state.
- **Click** — command box; type or type a wake phrase. Reply bubble shows
  text and, if **Voice replies** is on in the right-click menu, speaks it
  via edge-tts/Windows playback. Voice failure = silent bubble, no crash.
- **Double-click** — opens the ULTRON **app window** (not a browser tab).
- **Right-click** — Open ULTRON app, Command, Start/Stop Brain,
  Voice replies On/Off, Wake listening On/Off, Mini mode, Quit pet.
  Voice/wake toggles persist in `pet\pet-config.json`.
- **Drag** — move him anywhere; position is not remembered between
  restarts (starts bottom-right each time).
- Backend closed = dim pet + honest "Backend offline, Sir" bubble.
- Only one pet runs at a time.
- Pet files: `pet\ultron_pet.py`, `pet\start-pet.bat`,
  `pet\wake_listener.ps1`, `pet\assets\ultron-pet.png`.

## 8. Safety — you are in control

- **Ask mode is the default.** ULTRON shows each Operator step and asks
  before doing risky things.
- Risky actions always need your approval: deleting or overwriting files,
  installing software, changing system settings, sending messages or
  emails, purchases, and opening sensitive accounts.
- There is a big **STOP** button on the Operator page. Press it any time.
- **Emergency abort:** slam your mouse pointer into the **top-left corner**
  of the screen. The Operator stops immediately.
- The brain engine listens only on `127.0.0.1:8081` — your PC only, never
  the internet. Chat with the built-in brain sends nothing to the cloud.
- **Cloud Operator exception:** if Operator provider is Gemini/OpenAI/
  OpenRouter/Anthropic, planning screenshots + goal/step context are sent
  to that provider. The Operator page and Settings show a cloud privacy
  banner. Local ULTRON Brain/Ollama Operator keeps screenshots on this PC.
- **Wake listening is off by default** in HUD and pet. Pet wake listening
  is local phrase-grammar only, no audio stored. HUD wake listening uses
  browser/app speech recognition, which may be online in Edge/Chrome.
- **Neural voice** sends only the reply text to Microsoft's edge-tts
  service when speaking; it needs internet and no API key. Turn voice
  replies off if you do not want that.
- Everything ULTRON does is written to an activity/audit log you can read.

Start with small, harmless goals (Notepad, Calculator, opening a folder)
until you trust how it behaves on your PC.

## 9. If something goes wrong

**Brain download fails or stops:** press **Download** again — it resumes
from the partial file instead of restarting. Check internet and free disk
space (the Brain page shows free disk). The error message on the Brain
page says what happened.

**Brain says "Port 8081 is already used":** an old brain or another program
is on that port. Double-click `stop-ultron.bat`, start ULTRON again, then
press Start on the Brain page.

**Brain starts then errors:** read the message on the Brain page (it
includes the last engine log lines). Full log: `brain_data\logs\brain-server.log`.
Antivirus sometimes blocks new `.exe` files — if Windows asks, allow
`llama-server.exe` inside `brain_data\engine\`.

**Chat says brain not started:** open the Brain page and press **Start**,
wait for the green Running badge, then chat again.

**"Backend did not answer" / backend offline:**

1. Look at the launcher window error and the log lines it printed.
2. Double-click **`diagnose-ultron.bat`** — it checks Python, Node, folders,
   backend health, frontend, and log tails. It changes nothing.
3. Photograph the whole diagnose window and send the photo for help.
4. Common causes: Python not on PATH (reinstall, tick "Add python.exe to
   PATH"); ports 8000/5173 busy (run `stop-ultron.bat`, start again);
   antivirus/firewall blocked Python (allow it); no internet on first run.

**App window does not open / opens browser instead:** ULTRON tries
pywebview first, then Edge/Chrome `--app`, then default browser. Check
`logs\app.log`. If pywebview install failed once, delete
`logs\.app-deps-tried` and run `start-ultron-app.bat` again to retry.
Photograph the app launcher window + `logs\app.log` tail if it still
fails. Edge `--app` window is a supported fallback, not an error by
itself.

**Desktop shortcut missing/wrong:** run `create-desktop-shortcut.bat`
again from the current ULTRON folder (needed after moving the folder).
If it fails, `start-ultron-app.bat` still works; photograph the shortcut
window.

**Voice test fails / no sound:** neural voice needs internet. Settings →
Voice → **Test voice** shows whether the neural service was reached or
the built-in fallback was used. Check Windows volume/output device.
Tamil voice IDs are Microsoft neural IDs; if one fails on your account/
region, try the other Tamil voice and photograph the Settings voice note.

**Wake listening does not hear you:** HUD — allow microphone permission
for ULTRON/Edge, keep the HUD open, turn Wake listening ON, speak the
English phrase clearly at the start: "Hey Ultron". Pet — right-click →
Wake listening On; Windows needs mic permission and an English speech
recognizer (Windows Settings → Time & language → Speech). Photograph the
pet bubble/HUD voice note. Typed wake phrases always work in chat/pet.

**Gemini test fails:** run `setup-gemini.bat` again with a fresh AI Studio
key, restart backend, Settings → Operator provider = Google Gemini →
Save → **Test Operator provider**. Gemini Premium alone is not enough;
free-tier limits/credits are separate in AI Studio. If the error says
model not found, type the exact model ID shown in AI Studio into
Operator vision model. Photograph the Settings test result (never the key).

**Operator screenshots taking space:** they auto-clean (newest 20 finished
runs / 7 days keep thumbnails; text history stays). Restarting the
backend also runs cleanup. Do not delete `backend\ultron.db` unless you
want to lose memory/conversations/history.

**Logs:** `logs\backend.log`, `logs\app.log`, `logs\frontend.log` (dev
mode), and `brain_data\logs\brain-server.log`. All safe to photograph;
API keys are not printed there by ULTRON.

## 10. What is inside

- **Desktop app** (`app\`, `start-ultron-app.bat`,
  `create-desktop-shortcut.bat`) — pywebview native window, Edge/Chrome
  `--app` fallback, Desktop shortcut; backend serves built `frontend\dist`.
- **Command Center (HUD)** — "Sir" greeting, living core with real state,
  English/Tamil/Tanglish command bar, mic language toggle, wake listening,
  neural voice replies, quick chips, real status panels, approvals waiting.
- **Desktop pet** (`pet\`) — always-on-top companion; click to command,
  double-click for app window, right-click for Brain, voice replies,
  wake listening, Mini/Quit.
- **AI Chat** — local ULTRON Brain or another Chat provider / labelled
  demo, saved conversations, Tamil/Tanglish action commands, wake
  phrases, mic input and edge-tts spoken replies.
- **ULTRON Brain** — download/start/stop/delete local models, progress
  bars, "Use for Chat (+ local Operator)"; preserves a separate Gemini/
  cloud Operator choice.
- **Operator** — screenshot, manual mouse/keyboard control, autonomous
  goal mode with approvals and STOP. Separate Operator provider: local
  Brain/Ollama for privacy or Gemini cloud (`gemini-3.5-flash-lite`
  default) for speed, with cloud privacy banner and screenshot retention
  cleanup (1280px planning JPEG, 960px stored thumbnails, newest 20
  finished runs / 7 days).
- **Gemini setup** (`setup-gemini.bat`, `scripts\setup-gemini.ps1`) —
  hidden-input API key helper; Premium ≠ API key.
- **Agents / Tasks** — specialist agents and a task engine with approval gates.
- **Memory** — see, edit, and delete everything ULTRON remembers.
- **Files / Projects** — browse and ask questions about files inside the
  approved workspace folder only.
- **Research / Browser** — web search and page reading.
- **Automations** — scheduled recurring actions while the backend runs.
- **Settings** — separate Chat provider/model and Operator provider/
  vision model, voice picker/test, mic language, Chat/Operator provider
  tests, diagnostics.

Your data lives in `backend\ultron.db`; downloaded brains live in
`brain_data\`. Back up `ultron.db` to keep memory and conversations.

## 11. Honest limits

- **Not a signed `.exe` installer yet.** v0.5.1 is a desktop app window
  (pywebview primary, Edge/Chrome `--app` automatic fallback, browser
  last resort) + Desktop shortcut + pet. A Tauri scaffold exists in
  `src-tauri\`, but it is not the shipped app shell in this build.
- The Backend window must stay open. Closing the app window leaves pet +
  backend running; closing Backend makes ULTRON offline.
- Local brain is a small open model (3B) on CPU: private and offline, but
  slower/less smart than cloud models. Tamil/Tanglish free-form quality
  depends on the selected brain; deterministic open/remember/recall/wake
  commands are tested, general Tamil conversation with Qwen 3B may be
  imperfect.
- Gemini cloud Operator is faster but needs internet, a separate AI
  Studio API key, and sends planning screenshots to Google. Free-tier
  limits/credits are controlled by Google/AI Studio, not ULTRON. Gemini
  Premium alone does not provide API access.
- Neural voice (edge-tts) needs internet and Microsoft's speech service;
  no API key. Offline fallback is a plainer built-in voice in the app and
  silence in the pet. Ryan/Thomas/Sonia were requested voice IDs;
  Valluvar/Pallavi are Microsoft Tamil neural IDs. Live synthesis was not
  verified from the build VM (certificate/proxy failure reaching the
  speech service), so first Test voice on your PC is the real check.
- Wake listening is off by default. HUD wake uses Web Speech recognition
  (may be online in Edge/Chrome, quality varies). Pet wake uses Windows
  System.Speech phrase grammar and needs mic permission + English
  recognizer; that PowerShell path, pet MP3 playback via Windows winmm,
  pywebview/WebView2 window, Edge `--app` fallback, Desktop shortcut
  creation, and pet transparency/always-on-top still need first-run
  verification on your Windows PC. Send a photo of any error bubble/
  launcher/Settings note.
- First local brain download is a few GB and needs internet; no GPU
  acceleration in this build yet. Operator clicking can misclick — Ask
  mode + small goals, especially first Gemini/local tests.
- Windows-first. Linux/macOS can use `./start-ultron.sh` for dev/browser
  mode; pet transparency and Windows wake listener are Windows features.
- ULTRON will not send messages, buy things, delete important files, or
  change system settings without your approval. That is by design.

## 12. For developers

Manual start (Windows PowerShell):

```powershell
cd C:\Users\YourName\Documents\ULTRON\backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

App mode needs no second window if `frontend\dist` exists (it is included
in the release zip and served by the backend at http://127.0.0.1:8000/).
For frontend development, second window:

```powershell
cd C:\Users\YourName\Documents\ULTRON\frontend
npm install
npm run dev
```

Tests:

```powershell
cd C:\Users\YourName\Documents\ULTRON\backend
.venv\Scripts\python -m pytest -q
cd ..\frontend
npm run build
```

Linux/macOS: `./start-ultron.sh`

Optional env: `ULTRON_BRAIN_DIR` (brain download folder),
`ULTRON_BRAIN_PORT` (default 8081).

Project layout:

```
ULTRON/
  start-ultron-app.bat  desktop app window + backend + pet (preferred)
  create-desktop-shortcut.bat  one-time Desktop ULTRON icon
  setup-gemini.bat      hidden-input Gemini API key setup
  start-ultron.bat      browser/Vite fallback launcher
  stop-ultron.bat       stops pet + backend + frontend + brain port
  diagnose-ultron.bat   checks everything, changes nothing
  app/                  pywebview app shell + requirements + icon
  pet/                  desktop pet + wake_listener.ps1
  scripts/              backend/frontend helpers + setup-gemini.ps1
  backend/              FastAPI + SQLite (keys only in backend\.env)
  frontend/             React + TypeScript + Vite; dist/ is built and
                        included so app mode needs no Node/Vite window
  brain_data/           downloaded brain engine + models (not in zip)
  logs/                 backend/app/frontend logs + TTS cache (not in zip)
  src-tauri/            desktop shell scaffold (not shipped app shell yet)
  DEVELOPMENT_STATUS.md honest status, phase by phase
  CHANGELOG.md          what changed in each version
```
