#!/usr/bin/env python3
"""ULTRON desktop pet — a small always-on-top companion for Sir's PC.

The pet stays on screen after the ULTRON browser window is closed. It is a
thin client of the local ULTRON backend (127.0.0.1 only):

- Single click: command box. Type "open chrome" / "chrome open pannu" and
  ULTRON does it via the same chat assistant-action layer as the app UI.
  Reply shows in a bubble and is spoken (edge-tts neural voice via the
  backend, toggleable in the menu).
- Double click: open the ULTRON app window (not a browser tab).
- Right click: menu (Open ULTRON app, Command, Hotkey toggle,
  Skydive Mode (Opensky) / Back to ULTRON, Brain Start/Stop,
  Voice replies On/Off, wake status, Wake listening On/Off, Wake test,
  Mini mode, Quit ULTRON, Quit pet).
- Skydive Mode (v0.6.0 Opensky bridge): the menu switches the active
  engine via the backend (/api/opensky/switch); the state label shows
  "· ULTRON" or "· Skydive Mode" from the polled engine. If Opensky is
  not installed the pet only guides Sir to the HUD install button and
  opens the ULTRON app — the pet never downloads anything itself.
- Global hotkey Ctrl+Alt+Space (Windows, toggleable in the menu,
  persisted): toggles the command box from anywhere. Opensky itself
  uses Ctrl+Space, so ULTRON deliberately uses Ctrl+Alt+Space to
  avoid clashing with Skydive Mode's push-to-talk.
- Reminders: the status poll also checks /api/reminders/due; a due
  reminder is announced once (bubble + spoken + wake jump), deduped
  by reminder id persisted in pet-config.json.
- Wake listening (off by default): a grammar-limited Windows speech
  recogniser (pet/wake_listener.ps1) listens only for "Hey Ultron" and
  "Daddy is home" (plus close mishearings like "hey ultra"). No general
  transcription, no audio stored. Listener/pet wake events are logged
  with timestamps to logs/wake.log so failures are never silent; the
  menu "Wake test" item checks the microphone/recogniser on demand.
- Drag: move the pet anywhere.
- Reactions: poke it and it jumps with a glow pulse (and occasionally
  answers, Sir); hover and it tilts toward your cursor; drag it and it
  squashes, then bounces on landing. It bobs faster while thinking,
  bounces while speaking, hops when it hears its wake phrase or a
  command succeeds, droops/shakes on error or when the backend drops,
  and goes sleepy (dim + Zzz) after a few idle minutes until your
  cursor comes near or you give it a command.
- Roam (on by default, right-click > Roam: On/Off): every so often it
  gently floats a short way along its edge inside the screen work
  area, pauses, and wanders back. It never roams while the command
  box or a bubble is open, while dragged/hovered, during an Operator
  run, just after a wake phrase, or while sleepy; clicking/dragging
  it pauses roaming for a while. All sprite poses (tilt/squash/glow/
  dim/flip) are pre-rendered once with Pillow and cached — animation
  only swaps cached images and moves the window, so CPU stays low.

Honest limits: the pet needs the ULTRON backend window running to think or
act (the brain too, for real AI replies; internet for the spoken voice).
If the backend is closed the pet turns dim and says so; it never pretends.
Closing the app window is fine — that is the whole point of the pet.

Run with the backend venv python (has Pillow):
    backend\\.venv\\Scripts\\pythonw.exe pet\\ultron_pet.py
or double-click pet\\start-pet.bat. Importing this module does not open a
window; UI starts only from main().
"""
import ctypes
import datetime
import hashlib
import json
import math
import os
import platform
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path

API_BASE = os.environ.get("ULTRON_API_BASE", "http://127.0.0.1:8000").rstrip("/")
# App window URL (backend serves the built HUD). ULTRON_HUD_URL overrides
# to a plain browser page for development; unset = desktop app window.
HUD_URL = os.environ.get("ULTRON_HUD_URL", "")
APP_URL = os.environ.get("ULTRON_APP_URL", "http://127.0.0.1:8000/")
PET_DIR = Path(__file__).resolve().parent
ROOT_DIR = PET_DIR.parent
ASSET_PATH = PET_DIR / "assets" / "ultron-pet.png"
PID_PATH = ROOT_DIR / "logs" / "pet.pid"
BACKEND_PID_PATH = ROOT_DIR / "logs" / "backend.pid"
WAKE_LOG_PATH = ROOT_DIR / "logs" / "wake.log"
PET_LOG_PATH = ROOT_DIR / "logs" / "pet.log"
CONFIG_PATH = PET_DIR / "pet-config.json"
WAKE_SCRIPT = PET_DIR / "wake_listener.ps1"
# Wake-listener supervision: restart a crashed listener with backoff,
# then surface an error state instead of failing silently.
WAKE_MAX_RESTARTS = 5
WAKE_RESTART_BASE_SECONDS = 1.0
WAKE_RESTART_MAX_SECONDS = 30.0
WAKE_STABLE_SECONDS = 60.0  # listening this long resets the retry count
WAKE_LOG_MAX_BYTES = 1_000_000
# Tried in order by "Quit ULTRON" before any PID/port kill. A 404/405
# (older backend without a shutdown route) just falls through.
SHUTDOWN_PATHS = ("/api/shutdown", "/api/system/shutdown")
APP_SCRIPT = ROOT_DIR / "app" / "ultron_app.py"
KEY_COLOR = "#ff00ff"  # transparent key; robot has no pure magenta pixels
CLICK_MAX_DIST = 6     # px of movement still counted as a click, not a drag
POLL_SECONDS = 3.0

# state -> (ring colour, short label)
STATE_STYLE = {
    "offline": ("#7f1d1d", "Backend offline"),
    "brain_stopped": ("#f59e0b", "Brain stopped"),
    "idle": ("#ef4444", "Ready"),
    "thinking": ("#22d3ee", "Thinking"),
    "speaking": ("#a78bfa", "Speaking"),
    "working": ("#34d399", "Working"),
}


# --------------------------------------------------------------------------
# Pure logic (unit-tested headlessly)
# --------------------------------------------------------------------------
def map_state(health_ok, brain_state=None, operator_active=False,
              thinking=False, speaking=False):
    """Map real backend signals to a pet state. Thinking/speaking are local
    pet activity and win over polled state; offline wins over everything."""
    if thinking:
        return "thinking"
    if not health_ok:
        return "offline"
    if speaking:
        return "speaking"
    if operator_active:
        return "working"
    if brain_state and brain_state not in ("running", "starting"):
        return "brain_stopped"
    return "idle"


def is_click(dx, dy, max_dist=CLICK_MAX_DIST):
    return math.hypot(dx, dy) <= max_dist


def bubble_seconds(text):
    """How long a reply bubble stays up: readable, capped."""
    return max(6.0, min(25.0, 4.0 + len(text or "") / 18.0))


# Wake phrases — mirror of backend/app/core/wake.py + frontend/src/wake.ts.
# Longest first. The "ultra" forms are deliberate mishearing variants:
# "Ultron" is a coined word and speech recognisers very often hear
# "hey ultra" instead, which used to make the wake call fail silently.
WAKE_PHRASES = [
    ("daddy is home", "home"),
    ("daddys home", "home"),
    ("hey ultron wake up", "hey"),
    ("hey ultra wake up", "hey"),
    ("ultron wake up", "hey"),
    ("ultra wake up", "hey"),
    ("wake up ultron", "hey"),
    ("wake up ultra", "hey"),
    ("hey ultron", "hey"),
    ("hey ultra", "hey"),
]
WAKE_REPLIES = {
    "home": "Welcome home, Sir. ULTRON is online.",
    "hey": "At your service, Sir.",
}
DEFAULT_CONFIG = {"voice_replies": True, "wake_listening": False,
                  "roam": True, "hotkey": True,
                  "announced_reminder_ids": []}
# Announced reminder ids are capped so pet-config.json stays tiny;
# ids are assumed unique per reminder (backend-generated).
MAX_ANNOUNCED_REMINDERS = 200


def match_wake(text):
    """('hey'|'home', command) if text starts with a wake phrase, else None."""
    norm = " ".join(re.sub(r"[^a-z0-9\u0b80-\u0bff ]+", " ",
                           (text or "").lower().replace("'", "")).split())
    for phrase, kind in WAKE_PHRASES:
        if norm == phrase:
            return kind, ""
        if norm.startswith(phrase + " "):
            return kind, norm[len(phrase):].strip()
    return None


def _sanitize_reminder_ids(value):
    """Announced reminder ids from config: list of unique strings,
    capped to the most recent MAX_ANNOUNCED_REMINDERS. Never raises."""
    ids = []
    if isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, (str, int)) and str(item) != "":
                sid = str(item)
                if sid not in ids:
                    ids.append(sid)
    return ids[-MAX_ANNOUNCED_REMINDERS:]


def load_config(path=CONFIG_PATH):
    """Pet toggles persisted next to the pet script. Never raises."""
    config = {k: (list(v) if isinstance(v, list) else v)
              for k, v in DEFAULT_CONFIG.items()}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key, default in DEFAULT_CONFIG.items():
                if isinstance(default, bool):
                    if isinstance(data.get(key), bool):
                        config[key] = data[key]
                elif key == "announced_reminder_ids":
                    config[key] = _sanitize_reminder_ids(data.get(key))
    except Exception:
        pass
    return config


def save_config(config, path=CONFIG_PATH):
    try:
        data = {}
        for key, default in DEFAULT_CONFIG.items():
            if isinstance(default, bool):
                data[key] = bool((config or {}).get(key, default))
            elif key == "announced_reminder_ids":
                data[key] = _sanitize_reminder_ids(
                    (config or {}).get(key))
        Path(path).write_text(json.dumps(data, indent=2),
                              encoding="utf-8")
        return True
    except Exception:
        return False


def pet_log(event, detail="", path=None):
    """Timestamped pet event line in logs/pet.log (hotkey/engine/
    reminder events). Same writer as wake_log; never raises."""
    return wake_log(event, detail,
                    path=PET_LOG_PATH if path is None else path)


# --------------------------------------------------------------------------
# Opensky (Skydive Mode) bridge + reminders + global hotkey
# (pure logic / unit-tested headlessly; client calls are further down)
#
# Backend API (v0.6.0, built in parallel):
#   GET  /api/opensky/status -> {installed, running, version,
#                                active_engine, ...}
#   POST /api/opensky/open
#   POST /api/opensky/switch {engine: "opensky"|"ultron"}
#        -> {active_engine, reply, installed}
#   GET  /api/reminders/due  -> due reminders (list or {reminders:[...]})
# Older backends 404 these routes: the pet treats that as "unknown /
# nothing due" and stays silent — never an error bubble on poll.
# --------------------------------------------------------------------------
ENGINES = ("ultron", "opensky")
SKYDIVE_SWITCH_BUBBLE = ("Switching to Skydive Mode, Sir. "
                         "Press Ctrl+Space and speak.")
OPENSKY_NOT_INSTALLED_BUBBLE = ("Opensky innum install pannala, Sir. "
                                "HUD-la Install Opensky press pannunga.")


def normalize_engine(value, default="ultron"):
    """'opensky'|'skydive' -> 'opensky', 'ultron' -> 'ultron',
    anything else/missing -> default (None allowed)."""
    text = str(value or "").strip().lower()
    if text in ("opensky", "skydive", "skydive mode"):
        return "opensky"
    if text == "ultron":
        return "ultron"
    return default


def normalize_opensky_status(payload):
    """Raw /api/opensky/status -> tidy dict, or None if unusable
    (404 body, non-dict, ...). Extra backend fields are preserved."""
    if not isinstance(payload, dict):
        return None
    status = dict(payload)
    status["installed"] = bool(payload.get("installed"))
    status["running"] = bool(payload.get("running"))
    status["version"] = payload.get("version")
    status["active_engine"] = normalize_engine(
        payload.get("active_engine"))
    return status


def engine_label(active_engine):
    return ("Skydive Mode" if normalize_engine(active_engine, None)
            == "opensky" else "ULTRON")


def engine_indicator_suffix(opensky):
    """State-label suffix distinguishing the active engine, e.g.
    ' · Skydive Mode'. Empty when the engine is unknown (offline /
    older backend without the bridge) so the label never guesses.
    State ring/dot colours are untouched by the engine."""
    if not isinstance(opensky, dict):
        return ""
    return " · " + engine_label(opensky.get("active_engine"))


def opensky_menu_items(opensky):
    """(skydive_label, skydive_state, back_label, back_state) for the
    right-click menu. 'Back to ULTRON' is only enabled while
    Skydive Mode is the active engine; 'Skydive Mode (Opensky)' is
    disabled (ticked) while already there. Unknown engine (offline /
    old backend): Skydive stays clickable so Sir gets guidance."""
    active = (normalize_engine(opensky.get("active_engine"), None)
              if isinstance(opensky, dict) else None)
    if active == "opensky":
        return ("Skydive Mode (Opensky) ✓", "disabled",
                "Back to ULTRON", "normal")
    return ("Skydive Mode (Opensky)", "normal",
            "Back to ULTRON", "disabled")


def opensky_switch_outcome(target, result):
    """What the pet does after POST /api/opensky/switch answers.
    Returns {bubble, reaction, open_app, active_engine, installed}.
    The pet NEVER downloads/installs Opensky: not-installed means
    Tanglish guidance + open the ULTRON app (HUD install button)."""
    target = normalize_engine(target)
    result = result if isinstance(result, dict) else {}
    installed = bool(result.get("installed"))
    active = normalize_engine(result.get("active_engine"),
                              default=target)
    if target == "opensky":
        if installed:
            return {"bubble": SKYDIVE_SWITCH_BUBBLE,
                    "reaction": "wake", "open_app": False,
                    "active_engine": "opensky", "installed": True}
        return {"bubble": OPENSKY_NOT_INSTALLED_BUBBLE,
                "reaction": None, "open_app": True,
                "active_engine": active, "installed": False}
    reply = str(result.get("reply") or "").strip()
    return {"bubble": reply or ("Back to ULTRON, Sir. "
                                "I am your operator again."),
            "reaction": "celebrate", "open_app": False,
            "active_engine": "ultron", "installed": installed}


def parse_due_reminders(payload):
    """Normalise GET /api/reminders/due payloads -> [{id, text,
    due_at}]. Accepts a bare list, {reminders|due|items|results|data:
    [...]}, or a single reminder dict. Items without an id get a
    stable synthetic id (hash of text+due) so dedupe still works.
    Junk in -> [] out; never raises."""
    items = None
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("reminders", "due", "items", "results", "data"):
            if isinstance(payload.get(key), list):
                items = payload[key]
                break
        if items is None and any(
                payload.get(k) for k in
                ("text", "message", "title", "body", "reminder")):
            items = [payload]
    reminders = []
    for item in items or []:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        text = ""
        for key in ("text", "message", "title", "body", "reminder",
                    "content"):
            if item.get(key):
                text = str(item[key]).strip()
                break
        if not text:
            continue
        due_at = None
        for key in ("due_at", "due", "time", "at", "remind_at"):
            if item.get(key):
                due_at = item[key]
                break
        rid = None
        for key in ("id", "reminder_id", "uuid"):
            if item.get(key) not in (None, ""):
                rid = str(item[key])
                break
        if rid is None:
            rid = "auto-" + hashlib.sha256(
                f"{text}|{due_at}".encode("utf-8")).hexdigest()[:16]
        reminders.append({"id": rid, "text": text, "due_at": due_at})
    return reminders


def filter_new_reminders(reminders, announced_ids):
    """(new_reminders, updated_announced_ids): due reminders whose id
    was never announced (and not repeated inside this batch), plus the
    capped id list to persist. This is the announce-once dedupe."""
    announced = _sanitize_reminder_ids(announced_ids)
    seen = set(announced)
    new = []
    for reminder in reminders or []:
        rid = str((reminder or {}).get("id") or "")
        if not rid or rid in seen:
            continue
        seen.add(rid)
        announced.append(rid)
        new.append(reminder)
    return new, announced[-MAX_ANNOUNCED_REMINDERS:]


def reminder_bubble(reminders):
    """One bubble for one or more newly-due reminders."""
    texts = [str(r.get("text") or "").strip() for r in reminders or []]
    texts = [t for t in texts if t]
    if not texts:
        return ""
    if len(texts) == 1:
        return f"Reminder, Sir: {texts[0]}"
    joined = "; ".join(texts)
    return f"Reminders, Sir: {joined}"


# Global hotkey. IMPORTANT: Opensky (Skydive Mode) push-to-talk is
# Ctrl+Space, so ULTRON's pet hotkey is Ctrl+Alt+Space — same hand
# position, no clash when both are running.
HOTKEY_SPEC = "Ctrl+Alt+Space"
HOTKEY_ID = 0x554C  # 'UL'; app hotkey ids must be 0x0000-0xBFFF
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000  # holding the keys must not toggle repeatedly
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
_HOTKEY_MODIFIERS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL,
                     "alt": MOD_ALT, "shift": MOD_SHIFT,
                     "win": MOD_WIN, "windows": MOD_WIN,
                     "super": MOD_WIN}
_HOTKEY_VK = {"space": 0x20, "enter": 0x0D, "return": 0x0D,
              "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
              "backspace": 0x08, "delete": 0x2E, "insert": 0x2D,
              "home": 0x24, "end": 0x23, "pageup": 0x21,
              "pagedown": 0x22, "left": 0x25, "up": 0x26,
              "right": 0x27, "down": 0x28}
_HOTKEY_VK.update({chr(c).lower(): c for c in range(ord("A"),
                                                    ord("Z") + 1)})
_HOTKEY_VK.update({str(d): 0x30 + d for d in range(10)})
_HOTKEY_VK.update({f"f{n}": 0x70 + n - 1 for n in range(1, 25)})


def parse_hotkey(spec=HOTKEY_SPEC):
    """'Ctrl+Alt+Space' -> (modifier_mask, virtual_key, label).
    Raises ValueError on an unknown modifier/key or a bare key with
    no modifier (a global bare key would hijack typing)."""
    parts = [p.strip().lower() for p in str(spec or "").split("+")
             if p.strip()]
    if not parts:
        raise ValueError("empty hotkey spec")
    modifiers = 0
    label_parts = []
    for part in parts[:-1]:
        if part not in _HOTKEY_MODIFIERS:
            raise ValueError(f"unknown hotkey modifier: {part}")
        modifiers |= _HOTKEY_MODIFIERS[part]
        label_parts.append({"ctrl": "Ctrl", "control": "Ctrl",
                            "alt": "Alt", "shift": "Shift"}.get(
                                part, "Win"))
    key = parts[-1]
    if key in _HOTKEY_MODIFIERS or key not in _HOTKEY_VK:
        raise ValueError(f"unknown hotkey key: {key}")
    if not modifiers:
        raise ValueError("hotkey needs at least one modifier")
    label_parts.append(key.capitalize() if len(key) > 1
                       else key.upper())
    return modifiers, _HOTKEY_VK[key], "+".join(label_parts)


def hotkey_menu_label(enabled, status="off", system=None):
    """Menu toggle label, honest about platform/failure state."""
    system = system or platform.system()
    label = f"Hotkey {HOTKEY_SPEC}: " + ("On" if enabled else "Off")
    if enabled and system != "Windows":
        label += " (Windows only)"
    elif enabled and status == "taken":
        label += " (in use by another app)"
    elif enabled and status == "error":
        label += " (error)"
    return label


class _WinMSG(ctypes.Structure):
    # Win32 MSG (x64 = 48 bytes); trailing reserved keeps the buffer
    # at least as large as the real struct GetMessageW writes into.
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint),
                ("wParam", ctypes.c_size_t),
                ("lParam", ctypes.c_ssize_t),
                ("time", ctypes.c_uint), ("pt_x", ctypes.c_long),
                ("pt_y", ctypes.c_long),
                ("_reserved", ctypes.c_void_p)]


class GlobalHotkey:
    """Windows global hotkey via ctypes RegisterHotKey + a dedicated
    thread running a GetMessage loop (WM_HOTKEY must be received on
    the thread that registered it). The callback runs on that thread
    — callers must marshal to the UI thread themselves (root.after).

    status: off | starting | active | taken | unsupported | error.
    'taken' = RegisterHotKey failed, almost always because another
    app already owns the combination. Non-Windows: start() is a
    no-op returning False with status 'unsupported'. user32/system
    are injectable so the loop is unit-testable without Windows."""

    def __init__(self, callback, spec=HOTKEY_SPEC, system=None,
                 user32=None, on_status=None, logger=None):
        self.callback = callback
        self.spec = spec
        self.modifiers, self.vk, self.label = parse_hotkey(spec)
        self.system = system or platform.system()
        self._user32 = user32
        self.on_status = on_status
        self._log = logger or pet_log
        self.status = "off"
        self._thread = None
        self._thread_id = None
        self._stop_requested = False

    def _set_status(self, status, detail=""):
        self.status = status
        try:
            self._log("pet-hotkey", f"{self.label} status={status} "
                      f"{detail}".strip())
        except Exception:
            pass
        if self.on_status is not None:
            try:
                self.on_status(status, detail)
            except Exception:
                pass

    def _load_user32(self):
        if self._user32 is not None:
            return self._user32
        user32 = ctypes.windll.user32  # Windows only; guarded by caller
        try:
            user32.RegisterHotKey.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                ctypes.c_uint]
            user32.RegisterHotKey.restype = ctypes.c_int
            user32.UnregisterHotKey.argtypes = [ctypes.c_void_p,
                                                ctypes.c_int]
            user32.UnregisterHotKey.restype = ctypes.c_int
            user32.GetMessageW.argtypes = [
                ctypes.POINTER(_WinMSG), ctypes.c_void_p,
                ctypes.c_uint, ctypes.c_uint]
            user32.GetMessageW.restype = ctypes.c_int
            user32.PostThreadMessageW.argtypes = [
                ctypes.c_uint, ctypes.c_uint, ctypes.c_size_t,
                ctypes.c_ssize_t]
            user32.PostThreadMessageW.restype = ctypes.c_int
        except Exception:
            pass  # argtypes are hardening, not required to function
        self._user32 = user32
        return user32

    def start(self):
        """Begin listening (background thread). True if starting/
        active; False on non-Windows or if the thread cannot start.
        Registration failure surfaces asynchronously via status /
        on_status('taken'|'error') so the UI can bubble guidance."""
        if self.system != "Windows":
            self._set_status("unsupported",
                             f"system={self.system}")
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop_requested = False
        self._thread_id = None  # never post WM_QUIT to a stale tid
        self.status = "starting"
        try:
            user32 = self._load_user32()
        except Exception as e:
            self._set_status("error", f"user32 unavailable: {e}")
            return False
        self._thread = threading.Thread(
            target=self._run, args=(user32,), daemon=True,
            name="ultron-pet-hotkey")
        self._thread.start()
        return True

    def _run(self, user32):
        """Hotkey thread body: register, pump messages, unregister.
        Synchronous and injectable for tests with a fake user32."""
        self._thread_id = threading.get_native_id()
        try:
            registered = user32.RegisterHotKey(
                None, HOTKEY_ID, self.modifiers | MOD_NOREPEAT, self.vk)
        except Exception as e:
            self._set_status("error", f"RegisterHotKey failed: {e}")
            self._thread_id = None
            return
        if not registered:
            # Graceful: another app owns Ctrl+Alt+Space. Pet keeps
            # working by click/menu; UI bubbles guidance via on_status.
            self._set_status(
                "taken",
                "RegisterHotKey returned 0 (combination in use?)")
            self._thread_id = None
            return
        self._set_status("active")
        try:
            if self._stop_requested:
                return
            msg = _WinMSG()
            while True:
                result = user32.GetMessageW(ctypes.byref(msg), None,
                                            0, 0)
                if result == 0:      # WM_QUIT: stop() asked us out
                    break
                if result == -1:     # GetMessage error
                    self._set_status("error", "GetMessageW failed")
                    break
                if msg.message == WM_HOTKEY \
                        and int(msg.wParam) == HOTKEY_ID:
                    try:
                        self.callback()
                    except Exception:
                        pass  # a UI hiccup must not kill the hotkey
        except Exception as e:
            self._set_status("error", f"message loop failed: {e}")
        finally:
            try:
                user32.UnregisterHotKey(None, HOTKEY_ID)
            except Exception:
                pass
            if self.status == "active":
                self.status = "off"
            self._thread_id = None

    def stop(self, timeout=2.0):
        """Post WM_QUIT to the hotkey thread and join it. Safe to
        call when never started / already stopped / non-Windows."""
        self._stop_requested = True
        thread, self._thread = self._thread, None
        if thread is None:
            if self.status not in ("unsupported", "taken", "error"):
                self.status = "off"
            return True
        user32 = self._user32
        if user32 is not None and self._thread_id:
            try:
                user32.PostThreadMessageW(self._thread_id, WM_QUIT,
                                          0, 0)
            except Exception:
                pass
        thread.join(timeout=timeout)
        if self.status == "active":
            self.status = "off"
        return not thread.is_alive()


# --------------------------------------------------------------------------
# Wake listener protocol, logging, supervision (pure / unit-tested)
#
# Listener stdout protocol (one line per event, flushed immediately):
#   READY[:<recognizer culture>|<recognizer name>]   listening now
#   WAKE:hey[:<heard phrase>:<confidence>]           "hey ultron" family
#   WAKE:home[:<heard phrase>:<confidence>]          "daddy is home"
#   LOW:<heard phrase>:<confidence>                  grammar match below
#                                                    the confidence floor
#   ERROR:<CODE>:<message>                           fatal, then exits
#   TIMEOUT                                          test mode, no wake
#   INFO:<message>                                   diagnostics
# Anything else on stdout, and everything on stderr, is logged verbatim
# to logs/wake.log — a listener must never die without a trace.
# --------------------------------------------------------------------------
WAKE_FATAL_CODES = frozenset({
    "NO_ENGLISH_RECOGNIZER", "NO_RECOGNIZER", "MIC_UNAVAILABLE",
    "MIC_PERMISSION", "GRAMMAR_FAILED", "ASSEMBLY_MISSING",
})


def wake_log(event, detail="", path=None, now=None,
             max_bytes=WAKE_LOG_MAX_BYTES):
    """Append one timestamped line to logs/wake.log. Never raises.
    No audio is ever stored — only event names, phrases from the fixed
    grammar, confidences and error text."""
    path = Path(path) if path is not None else WAKE_LOG_PATH
    try:
        stamp = (now or datetime.datetime.now().astimezone()).isoformat(
            timespec="seconds")
        clean = " ".join(str(detail or "").split())[:500]
        line = f"{stamp} {event}" + (f" {clean}" if clean else "") + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.is_file() and path.stat().st_size > max_bytes:
                path.replace(path.with_suffix(".log.1"))
        except Exception:
            pass
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)
        return True
    except Exception:
        return False


def parse_wake_line(line):
    """Parse one listener stdout line -> dict or None (blank line).
    Unknown lines come back as type 'unknown' so callers log them."""
    text = (line or "").strip()
    if not text:
        return None
    if text == "READY" or text.startswith("READY:"):
        return {"type": "ready", "kind": None, "code": None,
                "detail": text[len("READY:"):].strip()
                if text.startswith("READY:") else ""}
    if text.startswith("WAKE:"):
        rest = text[len("WAKE:"):]
        kind, _, detail = rest.partition(":")
        kind = kind.strip().lower()
        if kind in ("hey", "home"):
            return {"type": "wake", "kind": kind, "code": None,
                    "detail": detail.strip()}
        return {"type": "unknown", "kind": None, "code": None,
                "detail": text}
    if text.startswith("ERROR:"):
        rest = text[len("ERROR:"):].strip()
        code, sep, message = rest.partition(":")
        code = code.strip().upper()
        if sep and re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", code):
            return {"type": "error", "kind": None, "code": code,
                    "detail": message.strip()}
        return {"type": "error", "kind": None, "code": None,
                "detail": rest}
    if text == "TIMEOUT" or text.startswith("TIMEOUT:"):
        return {"type": "timeout", "kind": None, "code": None,
                "detail": text[len("TIMEOUT:"):].strip()
                if text.startswith("TIMEOUT:") else ""}
    for prefix, kind in (("LOW:", "low"), ("INFO:", "info")):
        if text.startswith(prefix):
            return {"type": kind, "kind": None, "code": None,
                    "detail": text[len(prefix):].strip()}
    return {"type": "unknown", "kind": None, "code": None, "detail": text}


def is_fatal_wake_error(code):
    """Fatal = retrying cannot help until Sir fixes mic/recogniser."""
    return (code or "").upper() in WAKE_FATAL_CODES


def wake_guidance(code=None, message=""):
    """Simple, actionable bubble text for a wake failure."""
    code = (code or "").upper()
    if code in ("NO_ENGLISH_RECOGNIZER", "NO_RECOGNIZER"):
        head = ("Wake listening cannot start, Sir: no English speech "
                "recogniser is installed in Windows.")
    elif code in ("MIC_UNAVAILABLE", "MIC_PERMISSION"):
        head = ("Wake listening cannot start, Sir: the microphone is "
                "unavailable or blocked.")
    elif code == "TIMEOUT":
        head = "Wake test heard nothing, Sir."
    elif code == "GAVE_UP":
        head = ("Wake listener kept stopping, Sir, so I stopped "
                "restarting it. Details are in logs\\wake.log.")
    else:
        head = "Wake listening stopped, Sir."
    detail = f" ({message[:140]})" if message else ""
    return (head + detail + " Please check: 1) Windows Settings > "
            "Privacy & security > Microphone — allow desktop apps. "
            "2) Settings > Time & language > Speech — an English "
            "recogniser is installed. 3) Speak close to the mic: "
            "'Hey Ultron'. Then right-click me > Wake test.")


def wake_status_label(state, detail="", error=""):
    """Dynamic menu label for the wake listener state."""
    if state == "listening":
        culture = (detail or "").split("|")[0].strip()
        suffix = f" ({culture})" if culture else ""
        return f"Wake: Listening{suffix} — say 'Hey Ultron'"
    if state == "starting":
        return "Wake: Starting…"
    if state == "testing":
        return "Wake: Testing — say 'Hey Ultron' now"
    if state == "restarting":
        return "Wake: Restarting…"
    if state == "error":
        short = " ".join(str(error or "unknown error").split())[:56]
        return f"Wake: Error — {short}"
    return "Wake: Off"


def restart_delay(attempt, base=WAKE_RESTART_BASE_SECONDS,
                  cap=WAKE_RESTART_MAX_SECONDS):
    """Exponential backoff for restart attempt 0,1,2,… (seconds)."""
    return min(cap, base * (2 ** max(0, attempt)))


class WakeRestartPolicy:
    """Bounded auto-restart: at most max_restarts crashes in a row.
    A listener that stayed up >= stable_seconds earns a fresh budget,
    so a rare crash next week still restarts, while a crash loop
    (dies right after READY, or never reaches READY) gives up and
    surfaces an error instead of spinning silently forever."""

    def __init__(self, max_restarts=WAKE_MAX_RESTARTS,
                 base=WAKE_RESTART_BASE_SECONDS,
                 cap=WAKE_RESTART_MAX_SECONDS,
                 stable_seconds=WAKE_STABLE_SECONDS):
        self.max_restarts = max_restarts
        self.base = base
        self.cap = cap
        self.stable_seconds = stable_seconds
        self.attempts = 0
        self._ready_at = None

    def reset(self):
        self.attempts = 0
        self._ready_at = None

    def note_ready(self, now=None):
        self._ready_at = time.monotonic() if now is None else now

    def note_exit(self, now=None):
        """Delay before the next restart, or None to give up."""
        now = time.monotonic() if now is None else now
        if (self._ready_at is not None
                and now - self._ready_at >= self.stable_seconds):
            self.attempts = 0
        self._ready_at = None
        if self.attempts >= self.max_restarts:
            return None
        delay = restart_delay(self.attempts, self.base, self.cap)
        self.attempts += 1
        return delay


def flatten_on_key(image, key_rgb=(255, 0, 255), alpha_cut=48):
    """Flatten an RGBA PIL image for Tk transparentcolor windows.

    Semi-transparent pixels are blended over black (dark fringe matches the
    robot), pixels below alpha_cut become the exact key colour so Windows
    makes them see-through. Returns an RGB PIL image.
    """
    from PIL import Image
    img = image.convert("RGBA")
    black = Image.new("RGBA", img.size, (0, 0, 0, 255))
    blended = Image.alpha_composite(black, img).convert("RGB")
    alpha = img.split()[3]
    key_img = Image.new("RGB", img.size, key_rgb)
    mask = alpha.point(lambda a: 255 if a >= alpha_cut else 0)
    return Image.composite(blended, key_img, mask)


# --------------------------------------------------------------------------
# Reactions + roaming (pure logic, unit-tested headlessly)
#
# PetAnimator is the reaction state machine: callers feed it events
# (poke / hover / drag / wake / success / error / cursor) and a base
# backend state, and tick() returns a PetFrame describing which
# pre-rendered sprite variant to show and where to offset it.
# PetRoamer decides gentle idle wandering inside the work area.
# Neither touches Tk, the clock (callers pass monotonic `now`), or
# Pillow, so both are fully testable without a window.
# --------------------------------------------------------------------------
IDLE_SLEEP_SECONDS = 180.0     # long idle -> sleepy dim + Zzz
WAKE_ROAM_PAUSE_SECONDS = 20.0  # never roam just after a wake phrase
CURSOR_WAKE_RADIUS = 190       # px from pet centre: cursor is "near"
POKE_LINES = (
    "Yes, Sir?",
    "At your service, Sir.",
    "I am awake, Sir.",
    "Ready when you are, Sir.",
)
REACTION_DURATIONS = {
    "poke": 0.55,       # jump + glow pulse
    "wake": 0.9,        # excited double jump
    "celebrate": 1.0,   # success hop-hop
    "landing": 0.5,     # squash then bounce after a drag
    "error": 0.9,       # droop + shake
}


@dataclass(frozen=True)
class PetFrame:
    variant: str = "normal"   # key into the pre-rendered sprite cache
    dx: float = 0.0           # sprite offset inside the canvas, px
    dy: float = 0.0
    ring_scale: float = 1.0   # hologram ring pulse multiplier
    phase: float = 0.0
    reaction: str = "idle"
    sleepy: bool = False
    zzz: bool = False
    label_suffix: str = ""


class PetAnimator:
    """Reaction state machine. Priority in tick(): dragging >
    transient reaction (poke/wake/celebrate/landing/error) >
    thinking/speaking/working > sleepy > hover > roaming lean >
    offline droop > idle (with an occasional glance sideways)."""

    def __init__(self, now=0.0):
        self.last_activity = now
        self._last_tick = now
        self.phase = 0.0
        self.reaction = "idle"
        self._reaction_started = now
        self._reaction_until = now
        self._last_trigger = {}
        self.poke_count = 0
        self.hover = None        # (dx_norm, dy_norm) each in [-1, 1]
        self.dragging = False
        self.drag_dir = 0
        self.roaming_dir = 0
        self.sleepy = False
        self._last_cursor = None

    # -- events ---------------------------------------------------------
    def note_activity(self, now):
        self.last_activity = now
        self.sleepy = False

    def trigger(self, name, now, cooldown=0.0):
        """Start a transient reaction. Returns a short Sir line for an
        occasional poke (every 3rd), else None."""
        if name not in REACTION_DURATIONS:
            return None
        if cooldown and now - self._last_trigger.get(name, -1e9) < cooldown:
            return None
        self._last_trigger[name] = now
        self.reaction = name
        self._reaction_started = now
        self._reaction_until = now + REACTION_DURATIONS[name]
        self.note_activity(now)
        if name == "poke":
            self.poke_count += 1
            if self.poke_count % 3 == 0:
                return POKE_LINES[(self.poke_count // 3 - 1)
                                  % len(POKE_LINES)]
        return None

    def set_hover(self, dx_norm, dy_norm, now):
        clamp = lambda v: max(-1.0, min(1.0, float(v)))  # noqa: E731
        self.hover = (clamp(dx_norm), clamp(dy_norm))
        self.note_activity(now)

    def clear_hover(self):
        self.hover = None

    def set_dragging(self, on, direction=0, now=0.0):
        if on:
            self.dragging = True
            if direction:
                self.drag_dir = 1 if direction > 0 else -1
            self.note_activity(now)
        elif self.dragging:
            self.dragging = False
            self.trigger("landing", now)
        else:
            self.dragging = False

    def set_roaming(self, direction):
        self.roaming_dir = (1 if direction > 0 else
                            -1 if direction < 0 else 0)

    def note_cursor(self, x, y, centre_x, centre_y, now,
                    radius=CURSOR_WAKE_RADIUS):
        """Cursor moved near the pet = presence: resets the idle timer
        and wakes a sleepy pet. A parked cursor does not keep it awake
        forever (movement is required), and roaming past a parked
        cursor does not fake activity (only cursor motion counts).
        Returns True if this woke a sleepy pet."""
        moved = (self._last_cursor is None or
                 math.hypot(x - self._last_cursor[0],
                            y - self._last_cursor[1]) >= 4)
        self._last_cursor = (x, y)
        if not moved:
            return False
        if math.hypot(x - centre_x, y - centre_y) > radius:
            return False
        was_sleepy = self.sleepy
        self.note_activity(now)
        return was_sleepy

    # -- per-frame --------------------------------------------------------
    def tick(self, now, base_state="idle", prevent_sleep=False):
        dt = max(0.0, min(0.5, now - self._last_tick))
        self._last_tick = now
        transient = (self.reaction if now < self._reaction_until
                     else "idle")
        if transient == "idle":
            self.reaction = "idle"
        busy = base_state in ("thinking", "speaking", "working")
        if busy or prevent_sleep or self.hover is not None \
                or self.dragging or transient != "idle":
            # Actively doing something / being looked at: not idle.
            self.last_activity = now
            self.sleepy = False
        elif base_state in ("idle", "brain_stopped") \
                and now - self.last_activity >= IDLE_SLEEP_SECONDS:
            self.sleepy = True
        elif base_state == "offline":
            self.sleepy = False  # droop instead of Zzz when offline

        rate = {"thinking": 5.2, "speaking": 6.0, "working": 3.4,
                "offline": 0.8}.get(base_state, 1.6)
        if transient in ("wake", "celebrate", "poke"):
            rate = 7.0
        elif self.sleepy:
            rate = 0.7
        elif self.roaming_dir:
            rate = 2.4
        self.phase += rate * dt
        phase = self.phase
        bob = math.sin(phase) * 4.0
        ring = 1.0 + 0.06 * math.sin(phase * 1.7)

        def frame(variant, dx=0.0, dy=bob, ring_scale=ring,
                  reaction="idle", zzz=False, suffix=""):
            return PetFrame(variant=variant, dx=dx, dy=dy,
                            ring_scale=ring_scale, phase=phase,
                            reaction=reaction, sleepy=self.sleepy,
                            zzz=zzz, label_suffix=suffix)

        if self.dragging:
            variant = ("squash_right" if self.drag_dir > 0 else
                       "squash_left" if self.drag_dir < 0 else "squash")
            return frame(variant, dx=self.drag_dir * 3.0, dy=3.0,
                         reaction="dragging")
        if transient != "idle":
            dur = REACTION_DURATIONS[transient]
            p = max(0.0, min(1.0, (now - self._reaction_started) / dur))
            glow = math.sin(phase * 2.0) > 0
            if transient == "poke":
                return frame("poke" if glow else "glow",
                             dy=-math.sin(math.pi * p) * 18.0,
                             ring_scale=1.12 + 0.10 * math.sin(math.pi * p),
                             reaction="poke")
            if transient == "wake":
                return frame("celebrate" if glow else "glow",
                             dy=-abs(math.sin(math.pi * 2 * p)) * 26.0,
                             ring_scale=1.18, reaction="wake")
            if transient == "celebrate":
                return frame("celebrate" if glow else "stretch",
                             dy=-abs(math.sin(math.pi * 2 * p)) * 20.0,
                             ring_scale=1.14, reaction="celebrate")
            if transient == "landing":
                if p < 0.4:  # squash on touchdown
                    return frame("squash", dy=2.0, ring_scale=0.94,
                                 reaction="landing")
                q = (p - 0.4) / 0.6  # then a small bounce back up
                return frame("stretch" if q < 0.5 else "normal",
                             dy=-math.sin(math.pi * q) * 9.0,
                             reaction="landing")
            if transient == "error":
                shake = math.sin(p * math.pi * 6) * 5.0 * (1.0 - p)
                return frame("droop", dx=shake, dy=4.0, ring_scale=0.9,
                             reaction="error")
        if base_state == "thinking":
            return frame("glow" if math.sin(phase * 2.0) > 0.3
                         else "normal",
                         dy=math.sin(phase) * 6.0,
                         ring_scale=1.0 + 0.14 * math.sin(phase * 2.2),
                         reaction="thinking")
        if base_state == "speaking":
            bounce = abs(math.sin(phase * 1.4))
            return frame("stretch" if bounce > 0.72 else "normal",
                         dy=-bounce * 9.0,
                         ring_scale=1.0 + 0.10 * bounce,
                         reaction="speaking")
        if base_state == "working":
            lean = math.sin(phase * 0.5)
            return frame("tilt_right" if lean > 0.35 else
                         "tilt_left" if lean < -0.35 else "normal",
                         dy=math.sin(phase) * 3.0, reaction="working")
        if self.sleepy:
            return frame("sleepy", dy=2.0 + math.sin(phase) * 1.2,
                         ring_scale=0.94, reaction="sleepy", zzz=True,
                         suffix=" · sleepy")
        if self.hover is not None:
            dx_n, dy_n = self.hover
            if dx_n <= -0.7:
                variant = "tilt_left_hard"
            elif dx_n <= -0.25:
                variant = "tilt_left"
            elif dx_n >= 0.7:
                variant = "tilt_right_hard"
            elif dx_n >= 0.25:
                variant = "tilt_right"
            else:
                variant = "glow"
            return frame(variant, dx=dx_n * 4.0,
                         dy=-2.0 + dy_n * 3.0 + math.sin(phase) * 1.5,
                         reaction="hover")
        if self.roaming_dir:
            return frame("roam_left" if self.roaming_dir < 0
                         else "roam_right",
                         dy=-abs(math.sin(phase * 1.6)) * 3.0,
                         reaction="roaming")
        if base_state == "offline":
            # Droop when still; hover/roaming above still lean/flip
            # so a wandering offline pet looks alive, not frozen.
            return frame("droop", dy=3.0 + math.sin(phase) * 1.0,
                         ring_scale=0.92, reaction="offline")
        if base_state == "brain_stopped":
            return frame("dim", dy=math.sin(phase) * 2.5,
                         ring_scale=0.96, reaction="idle")
        # Idle: gentle bob, plus a brief glance sideways every ~16s.
        cycle = now % 16.0
        if 13.5 <= cycle < 14.7:
            variant = ("tilt_left" if int(now // 16) % 2 == 0
                       else "tilt_right")
            return frame(variant, reaction="idle")
        return frame("normal", reaction="idle")


def roam_block_reason(enabled=True, entry_open=False, bubble_showing=False,
                      dragging=False, operator_active=False,
                      seconds_since_wake=None, sleepy=False,
                      menu_open=False, hovering=False):
    """Why roaming must not move right now, or None if it may.
    'hovering' is a soft block (freeze timers, resume soon after);
    everything else is a hard block (cancel the wander, pause)."""
    if not enabled:
        return "disabled"
    if entry_open:
        return "command-open"
    if bubble_showing:
        return "bubble"
    if dragging:
        return "dragging"
    if operator_active:
        return "operator"
    if seconds_since_wake is not None \
            and seconds_since_wake < WAKE_ROAM_PAUSE_SECONDS:
        return "just-woke"
    if sleepy:
        return "sleepy"
    if menu_open:
        return "menu"
    if hovering:
        return "hovering"
    return None


def clamp_position(x, y, width, height, bounds, margin=8):
    """Clamp a window's top-left so it sits fully inside bounds
    (x, y, w, h) with a margin. A window bigger than the bounds is
    pinned to the bounds origin rather than pushed off-screen."""
    bx, by, bw, bh = bounds
    max_x = bx + bw - width - margin
    max_y = by + bh - height - margin
    cx = bx + margin if max_x < bx + margin else \
        max(bx + margin, min(x, max_x))
    cy = by + margin if max_y < by + margin else \
        max(by + margin, min(y, max_y))
    return cx, cy


class PetRoamer:
    """Gentle idle wandering along the pet's current edge.

    Pauses a long while, floats a short distance left or right at a
    slow speed inside the work-area bounds, pauses again, and turns
    around at the edges. Vertical position only ever drifts back
    on-screen if the pet was left partly off the work area. If the
    pet's centre is outside the bounds (e.g. dragged to a second
    monitor Tk cannot see), it stays put instead of being yanked
    back to the primary screen."""

    def __init__(self, now=0.0, rng=None, speed=26.0,
                 pause_range=(18.0, 45.0), distance_range=(140.0, 340.0),
                 initial_pause=16.0, margin=8):
        self.rng = rng or random.Random()
        self.speed = speed
        self.pause_range = pause_range
        self.distance_range = distance_range
        self.margin = margin
        self.mode = "pause"          # pause | move
        self.until = now + initial_pause
        self.direction = 1
        self.target_x = None
        self._x = None               # float position (window is int)
        self._y = None
        self._last_step = now

    def pause_for(self, seconds, now):
        """Click/drag/wake: stay put for at least `seconds`."""
        self.mode = "pause"
        self.target_x = None
        self.until = max(self.until, now + seconds)

    def schedule(self, delay, now):
        """Roam just switched on: first wander after `delay`."""
        self.mode = "pause"
        self.target_x = None
        self.until = now + delay

    def _pause(self, now):
        self.mode = "pause"
        self.target_x = None
        self.until = now + self.rng.uniform(*self.pause_range)

    def step(self, now, x, y, width, height, bounds,
             blocked=False, soft_blocked=False, enabled=True):
        """Advance one timer tick. Returns (x, y, moving, direction).
        `x`/`y` are the window's current top-left; a jump of more
        than 2px (drag, layout clamp) is adopted as the new spot."""
        dt = max(0.0, min(0.25, now - self._last_step))
        self._last_step = now
        if self._x is None or abs(x - self._x) > 2:
            self._x = float(x)
        if self._y is None or abs(y - self._y) > 2:
            self._y = float(y)
        if not enabled:
            self.mode = "pause"
            self.target_x = None
            return self._x, self._y, False, self.direction
        if soft_blocked:
            self.until += dt  # freeze the pause/move timers
            return self._x, self._y, False, self.direction
        if blocked:
            if self.mode == "move":
                self._pause(now)  # abandon this wander, rest a while
            else:
                self.until = max(self.until, now + 3.0)
            return self._x, self._y, False, self.direction
        bx, by, bw, bh = bounds
        centre_x = self._x + width / 2.0
        centre_y = self._y + height / 2.0
        if not (bx <= centre_x <= bx + bw and by <= centre_y <= by + bh):
            self.until = max(self.until, now + 5.0)
            return self._x, self._y, False, self.direction
        min_x = bx + self.margin
        max_x = bx + bw - width - self.margin
        if max_x < min_x:
            max_x = min_x
        if self.mode == "pause":
            if now < self.until:
                return self._x, self._y, False, self.direction
            # Pick a direction: turn around near an edge, else mostly
            # keep going with an occasional change of mind.
            if self._x <= min_x + 24:
                self.direction = 1
            elif self._x >= max_x - 24:
                self.direction = -1
            elif self.rng.random() < 0.35:
                self.direction = -self.direction
            distance = self.rng.uniform(*self.distance_range)
            target = max(min_x, min(max_x,
                                    self._x + self.direction * distance))
            if abs(target - self._x) < 40:
                self.direction = -self.direction
                target = max(min_x, min(max_x,
                                        self._x
                                        + self.direction * distance))
            if abs(target - self._x) < 40:
                self._pause(now)  # nowhere to go (tiny work area)
                return self._x, self._y, False, self.direction
            self.target_x = target
            self.mode = "move"
        # Moving: glide toward the target, easing y back on-screen.
        step_px = self.speed * dt
        remaining = self.target_x - self._x
        self.direction = 1 if remaining > 0 else -1
        arrived = abs(remaining) <= step_px
        self._x = self.target_x if arrived \
            else self._x + self.direction * step_px
        _, clamped_y = clamp_position(self._x, self._y, width, height,
                                      bounds, self.margin)
        if abs(clamped_y - self._y) <= step_px:
            self._y = float(clamped_y)
        elif clamped_y > self._y:
            self._y += step_px
        else:
            self._y -= step_px
        if arrived:
            self._pause(now)
            return self._x, self._y, False, self.direction
        return self._x, self._y, True, self.direction


# --------------------------------------------------------------------------
# Pre-rendered sprite variants (Pillow, once at startup, then cached)
#
# Every variant is transformed in RGBA (transparent padding gives the
# jump/tilt headroom so nothing clips) and flattened onto the magenta
# transparentcolor key LAST via flatten_on_key, exactly like the
# original single sprite — so see-through pixels stay exact #ff00ff
# in every pose and Windows transparency survives all of them.
# --------------------------------------------------------------------------
SPRITE_VARIANTS = (
    "normal", "glow", "dim", "droop", "sleepy",
    "tilt_left", "tilt_right", "tilt_left_hard", "tilt_right_hard",
    "squash", "squash_left", "squash_right", "stretch",
    "flip", "roam_left", "roam_right", "poke", "celebrate",
)


def padded_sprite_base(image, height):
    """Scale the robot into a `height`-tall transparent canvas with
    headroom above (jumps) and side padding (tilts/glow). Feet stay
    anchored to the bottom edge. Returns an RGBA PIL image."""
    from PIL import Image
    img = image.convert("RGBA")
    robot_h = max(40, height - 28)
    scale = robot_h / img.height
    robot = img.resize((max(1, round(img.width * scale)), robot_h),
                       Image.LANCZOS)
    canvas = Image.new("RGBA", (robot.width + 18, height), (0, 0, 0, 0))
    canvas.alpha_composite(robot, (9, height - robot_h))
    return canvas


def _enhance_rgba(img, brightness=1.0, colour=1.0):
    """Brightness/colour without touching alpha (ImageEnhance on an
    RGBA image would scale the alpha channel too)."""
    from PIL import Image, ImageEnhance
    r, g, b, a = img.convert("RGBA").split()
    rgb = Image.merge("RGB", (r, g, b))
    if brightness != 1.0:
        rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
    if colour != 1.0:
        rgb = ImageEnhance.Color(rgb).enhance(colour)
    out = rgb.convert("RGBA")
    out.putalpha(a)
    return out


def _glow_rgba(img):
    """Red halo from the robot's own silhouette + a brightness lift."""
    from PIL import Image, ImageFilter
    img = img.convert("RGBA")
    alpha = img.split()[3].filter(
        ImageFilter.GaussianBlur(max(3, img.width // 24)))
    alpha = alpha.point(lambda a: int(a * 0.55))
    halo = Image.new("RGBA", img.size, (239, 68, 68, 0))
    halo.putalpha(alpha)
    halo.alpha_composite(_enhance_rgba(img, brightness=1.18,
                                       colour=1.15))
    return halo


def _rescale_anchored(img, width_factor, height_factor):
    """Squash/stretch keeping the feet (bottom centre) planted."""
    from PIL import Image
    img = img.convert("RGBA")
    new_w = max(1, round(img.width * width_factor))
    new_h = max(1, round(img.height * height_factor))
    resized = img.resize((new_w, new_h), Image.LANCZOS)
    canvas = Image.new("RGBA", img.size, (0, 0, 0, 0))
    canvas.alpha_composite(resized,
                           ((img.width - new_w) // 2,
                            img.height - new_h))
    return canvas


def _tilt(img, degrees):
    """Rotate around the robot's centre (not the padded canvas
    centre). Positive degrees lean the head left."""
    from PIL import Image
    img = img.convert("RGBA")
    centre = (img.width / 2.0, img.height * 0.62)
    return img.rotate(degrees, resample=Image.BICUBIC, center=centre,
                      fillcolor=(0, 0, 0, 0))


def make_sprite_variants(base):
    """All poses for one padded RGBA base, flattened onto the magenta
    key. Returns {name: RGB PIL image}, every image the same size.
    Called once per size (normal + mini) at startup; animation then
    only swaps cached PhotoImages — no per-frame transforms."""
    from PIL import Image
    base = base.convert("RGBA")
    flipped = base.transpose(Image.FLIP_LEFT_RIGHT)
    squash = _rescale_anchored(base, 1.08, 0.88)
    stretch = _rescale_anchored(base, 0.96, 1.06)
    rgba = {
        "normal": base,
        "glow": _glow_rgba(base),
        "dim": _enhance_rgba(base, brightness=0.55, colour=0.7),
        "droop": _tilt(_enhance_rgba(base, brightness=0.6, colour=0.75),
                       5),
        "sleepy": _tilt(_enhance_rgba(base, brightness=0.65,
                                      colour=0.8), 8),
        "tilt_left": _tilt(base, 7),
        "tilt_right": _tilt(base, -7),
        "tilt_left_hard": _tilt(base, 13),
        "tilt_right_hard": _tilt(base, -13),
        "squash": squash,
        "squash_left": _tilt(squash, 10),
        "squash_right": _tilt(squash, -10),
        "stretch": stretch,
        "flip": flipped,
        "roam_left": _tilt(flipped, 7),
        "roam_right": _tilt(base, -7),
        "poke": _glow_rgba(_rescale_anchored(base, 0.98, 1.04)),
        "celebrate": _glow_rgba(stretch),
    }
    return {name: flatten_on_key(img) for name, img in rgba.items()}


def work_area_bounds(root):
    """Screen work area (x, y, w, h) excluding the Windows taskbar,
    best Tk/Win32 allows. Falls back to the full primary screen.
    Multi-monitor note: Tk only reports the primary screen, so the
    roamer treats a pet dragged off this area as 'stay put'."""
    if platform.system() == "Windows":
        try:
            import ctypes

            class RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long),
                            ("top", ctypes.c_long),
                            ("right", ctypes.c_long),
                            ("bottom", ctypes.c_long)]

            rect = RECT()
            # SPI_GETWORKAREA = 0x0030
            if ctypes.windll.user32.SystemParametersInfoW(
                    0x0030, 0, ctypes.byref(rect), 0):
                width = rect.right - rect.left
                height = rect.bottom - rect.top
                if width > 200 and height > 200:
                    return rect.left, rect.top, width, height
        except Exception:
            pass
    try:
        return (0, 0, root.winfo_screenwidth(),
                root.winfo_screenheight())
    except Exception:
        return (0, 0, 1920, 1080)


def pid_alive(pid):
    if not pid or pid <= 0:
        return False
    if platform.system() == "Windows":
        try:
            import ctypes
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def acquire_single_instance(pid_path=PID_PATH):
    """Write our pid unless a live pet already owns the pid file."""
    try:
        if pid_path.exists():
            old = int(pid_path.read_text().strip() or 0)
            if old != os.getpid() and pid_alive(old):
                return False
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(os.getpid()))
        return True
    except Exception:
        return True  # never block the pet on pid-file trouble


def release_single_instance(pid_path=PID_PATH):
    try:
        if pid_path.exists() and \
                int(pid_path.read_text().strip() or 0) == os.getpid():
            pid_path.unlink()
    except Exception:
        pass


def kill_process_tree(proc_or_pid, system=None, runner=None, timeout=5):
    """Kill a process AND its children. On Windows that is
    taskkill /PID <pid> /T /F (terminate() alone orphans the
    PowerShell listener's children / the uvicorn worker). Returns
    True if the process is gone or was already gone."""
    system = system or platform.system()
    runner = runner or subprocess.run
    proc = proc_or_pid if hasattr(proc_or_pid, "poll") else None
    pid = getattr(proc, "pid", proc_or_pid)
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or pid == os.getpid():
        return False
    if proc is not None:
        try:
            if proc.poll() is not None:
                return True
        except Exception:
            pass
    if system == "Windows":
        try:
            result = runner(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True, text=True, timeout=timeout)
            if getattr(result, "returncode", 1) == 0:
                return True
        except Exception:
            pass
        # taskkill failed (already gone / access): fall back to proc.
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=timeout)
                return True
            except Exception:
                try:
                    proc.kill()
                    return True
                except Exception:
                    return False
        return not pid_alive(pid)
    # POSIX (development/tests; Sir's PC is Windows)
    if proc is not None:
        try:
            proc.terminate()
            proc.wait(timeout=timeout)
            return True
        except Exception:
            try:
                proc.kill()
                return True
            except Exception:
                return False
    try:
        os.kill(pid, 15)
        return True
    except OSError:
        return not pid_alive(pid)


def read_pid_file(path):
    """Positive int pid from a pid file, else None. Never raises."""
    try:
        pid = int(Path(path).read_text(encoding="utf-8").strip() or 0)
        return pid if pid > 0 else None
    except Exception:
        return None


def _process_image_windows(pid, runner):
    """Lowercase image name (e.g. 'python.exe') or '' if unknown."""
    try:
        result = runner(
            ["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=5)
        out = (getattr(result, "stdout", "") or "").strip()
        if out and "INFO:" not in out:
            return out.split(",")[0].strip().strip('"').lower()
    except Exception:
        pass
    return ""


def _port_owner_pid_windows(port, runner):
    """PID listening on a TCP port via PowerShell, else None.
    Fixed command; only the integer port is interpolated."""
    cmd = ("$c = Get-NetTCPConnection -LocalPort %d -State Listen "
           "-ErrorAction SilentlyContinue | Select-Object -First 1; "
           "if ($c) { $c.OwningProcess }" % int(port))
    try:
        result = runner(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True, text=True, timeout=10)
        for token in (getattr(result, "stdout", "") or "").split():
            if token.isdigit() and int(token) > 0:
                return int(token)
    except Exception:
        pass
    return None


def _backend_health_ok(opener=None):
    try:
        return _request("/api/health", timeout=3,
                        opener=opener).get("status") == "ok"
    except Exception:
        return False


def stop_backend(pid_path=BACKEND_PID_PATH, opener=None, runner=None,
                 system=None, alive=None, sleep=None):
    """Stop ONLY the ULTRON backend, gentlest method first:

    1. POST a shutdown endpoint if the backend offers one.
    2. logs/backend.pid — killed only if that pid is alive and (on
       Windows) still a python process, so a stale pid file whose pid
       was reused by another app is never killed.
    3. Port owner — only if /api/health proves ULTRON itself is the
       thing answering on the API port AND the owner is python.
       A stranger program on port 8000 is never touched.

    Returns {stopped, method, pid, detail}; stopped=True also when
    the backend was already offline. Injectables are for tests."""
    system = system or platform.system()
    runner = runner or subprocess.run
    alive = alive or pid_alive
    sleep = sleep or time.sleep
    pid = read_pid_file(pid_path)
    health_ok = _backend_health_ok(opener)

    if health_ok:
        for path in SHUTDOWN_PATHS:
            try:
                _request(path, {}, timeout=3, opener=opener)
            except urllib.error.HTTPError:
                continue  # 404/405: older backend, try next / fall back
            except Exception:
                continue
            for _ in range(6):
                if not _backend_health_ok(opener):
                    return {"stopped": True, "method": "shutdown-endpoint",
                            "pid": pid,
                            "detail": f"Backend shut down via {path}."}
                sleep(0.5)
            break  # endpoint answered but backend lives: fall through

    if pid and alive(pid):
        if system == "Windows":
            image = _process_image_windows(pid, runner)
            if image and not image.startswith("python"):
                return {"stopped": False, "method": None, "pid": pid,
                        "detail": (f"logs\\backend.pid points at {image} "
                                   f"(PID {pid}), not ULTRON — not "
                                   "killing it. Use stop-ultron.bat.")}
        if kill_process_tree(pid, system=system, runner=runner):
            return {"stopped": True, "method": "backend-pid", "pid": pid,
                    "detail": f"Backend stopped (PID {pid})."}
        return {"stopped": False, "method": None, "pid": pid,
                "detail": f"Could not stop backend PID {pid}."}

    if health_ok and system == "Windows":
        port = urllib.parse.urlparse(API_BASE).port or 8000
        owner = _port_owner_pid_windows(port, runner)
        if owner and alive(owner):
            image = _process_image_windows(owner, runner)
            if image.startswith("python"):
                if kill_process_tree(owner, system=system, runner=runner):
                    return {"stopped": True, "method": "port-owner",
                            "pid": owner,
                            "detail": (f"Backend stopped (port {port}, "
                                       f"PID {owner}).")}
            return {"stopped": False, "method": None, "pid": owner,
                    "detail": (f"Port {port} owner is {image or 'unknown'}"
                               f" (PID {owner}), not ULTRON python — "
                               "not killing it.")}
        return {"stopped": False, "method": None, "pid": None,
                "detail": "Backend answers but its PID was not found."}

    if not health_ok:
        return {"stopped": True, "method": "already-offline", "pid": pid,
                "detail": "Backend was already offline."}
    return {"stopped": False, "method": None, "pid": pid,
            "detail": "Backend is running but could not be stopped here."}


# --------------------------------------------------------------------------
# Backend client (urllib only; opener injectable for tests)
# --------------------------------------------------------------------------
def _request(path, payload=None, timeout=10, opener=None):
    url = API_BASE + path
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if data is not None else "GET")
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", "replace")
    return json.loads(body) if body.strip() else {}


def fetch_opensky_status(opener=None):
    """GET /api/opensky/status -> normalised dict or None.
    404 (older backend) / offline / junk all fail silently to None:
    the engine indicator simply hides instead of erroring."""
    try:
        return normalize_opensky_status(
            _request("/api/opensky/status", timeout=3, opener=opener))
    except Exception:
        return None


def switch_engine(engine, opener=None, timeout=30):
    """POST /api/opensky/switch {engine}. Returns the backend result
    {active_engine, reply, installed}. Raises ValueError for a bad
    engine, ConnectionError/urllib errors for offline/404 — the UI
    turns those into guidance bubbles. Switch is authoritative: the
    backend opens Opensky itself when installed, so the pet does not
    also call /api/opensky/open (no double-launch)."""
    engine = normalize_engine(engine, default=None)
    if engine not in ENGINES:
        raise ValueError(f"unknown engine: {engine!r}")
    return _request("/api/opensky/switch", {"engine": engine},
                    timeout=timeout, opener=opener)


def fetch_due_reminders(opener=None):
    """GET /api/reminders/due -> normalised due list. 404 (older
    backend) / offline fail silently to [] — polling must never
    bubble an error every few seconds."""
    try:
        return parse_due_reminders(
            _request("/api/reminders/due", timeout=3, opener=opener))
    except Exception:
        return []


def fetch_snapshot(opener=None):
    """One poll: health + brain + operator + opensky engine +
    due reminders. Never raises; opensky/reminders fail silently
    (None / []) on older backends without those routes."""
    snap = {"health_ok": False, "brain_state": None, "brain": {},
            "operator_active": False, "version": None,
            "opensky": None, "active_engine": None,
            "reminders_due": []}
    try:
        health = _request("/api/health", timeout=3, opener=opener)
        snap["health_ok"] = health.get("status") == "ok"
        snap["version"] = health.get("version")
    except Exception:
        return snap
    if not snap["health_ok"]:
        return snap
    try:
        brain = _request("/api/brain/status", timeout=3, opener=opener)
        snap["brain"] = brain
        snap["brain_state"] = brain.get("state")
    except Exception:
        pass
    try:
        op = _request("/api/operator/status", timeout=3, opener=opener)
        snap["operator_active"] = bool(op.get("active_run_id"))
    except Exception:
        pass
    snap["opensky"] = fetch_opensky_status(opener=opener)
    if snap["opensky"] is not None:
        snap["active_engine"] = snap["opensky"]["active_engine"]
    snap["reminders_due"] = fetch_due_reminders(opener=opener)
    return snap


def send_chat(message, opener=None, timeout=300):
    """Send a command to ULTRON chat; returns reply text. Raises on failure
    with a user-safe message (backend offline vs other errors)."""
    try:
        result = _request("/api/chat", {"message": message},
                          timeout=timeout, opener=opener)
    except (urllib.error.URLError, OSError):
        raise ConnectionError(
            "Backend offline, Sir. Keep the ULTRON Backend window open "
            "(or double-click start-ultron-app.bat), then try again.")
    except Exception as e:
        raise ConnectionError(f"ULTRON could not answer, Sir: {e}")
    reply = (result or {}).get("reply") or "(empty reply)"
    return reply


def brain_toggle(snapshot, opener=None):
    """Start the brain if stopped (recommended installed model), stop it if
    running. Returns a user-safe status sentence."""
    brain = (snapshot or {}).get("brain") or {}
    state = brain.get("state")
    if state == "running":
        _request("/api/brain/stop", {}, timeout=30, opener=opener)
        return "Brain stopping, Sir. Chat actions like 'open chrome' still work."
    models = brain.get("models") or []
    installed = [m for m in models if m.get("installed")]
    if not installed:
        return ("No brain model downloaded yet, Sir. Open ULTRON "
                "(double-click me) -> ULTRON Brain page -> Download, "
                "then Start.")
    chosen = next((m for m in installed if m.get("recommended")),
                  installed[0])
    _request("/api/brain/start", {"model_id": chosen["id"]},
             timeout=30, opener=opener)
    return f"Brain starting, Sir ({chosen.get('name', chosen['id'])}). Give it a minute."


def fetch_tts_mp3(text, opener=None, timeout=30):
    """POST /api/tts -> MP3 bytes (edge-tts neural voice). Raises on
    failure; caller stays silent (voice needs internet, chat does not)."""
    req = urllib.request.Request(
        API_BASE + "/api/tts",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=timeout) as resp:
        audio = resp.read()
    if not audio:
        raise ConnectionError("empty audio")
    return audio


def play_mp3_windows(path):
    """Play an MP3 via Windows winmm (no new deps). True if started.
    Playback is asynchronous; the file is left for the OS to finish with
    (cache files are small and reused by hash)."""
    if platform.system() != "Windows":
        return False
    try:
        import ctypes
        winmm = ctypes.windll.winmm
        alias = "ultron_voice"
        winmm.mciSendStringW(f"close {alias}", None, 0, None)
        cmd = f'open "{path}" type mpegvideo alias {alias}'
        if winmm.mciSendStringW(cmd, None, 0, None) != 0:
            return False
        return winmm.mciSendStringW(f"play {alias}", None, 0, None) == 0
    except Exception:
        return False


def speak_text(text, opener=None):
    """Fetch neural-voice MP3 from the backend and play it. Returns True
    if playback started; False (silence) on any failure. Blocking — call
    from a worker thread."""
    try:
        audio = fetch_tts_mp3(text, opener=opener)
        cache = ROOT_DIR / "logs" / "tts-pet"
        cache.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha256(audio).hexdigest()[:24]
        path = cache / f"{key}.mp3"
        if not path.is_file():
            path.write_bytes(audio)
        return play_mp3_windows(str(path))
    except Exception:
        return False


def app_python_executable():
    """pythonw next to the running interpreter (no console flash)."""
    exe = Path(sys.executable)
    if platform.system() == "Windows":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.is_file():
            return str(pythonw)
    return sys.executable


def open_ultron_app(spawn=None, browser_open=None):
    """Open the ULTRON desktop app window. Returns how it was opened:
    'app' (app shell), 'browser' (explicit HUD URL override / fallback).
    Raises OSError only if even the browser fallback fails."""
    spawn = spawn or subprocess.Popen
    browser_open = browser_open or webbrowser.open
    if HUD_URL:
        browser_open(HUD_URL)
        return "browser"
    if APP_SCRIPT.is_file():
        kwargs = {"cwd": str(ROOT_DIR)}
        if platform.system() == "Windows":
            kwargs["creationflags"] = getattr(
                subprocess, "CREATE_NO_WINDOW", 0)
        spawn([app_python_executable(), str(APP_SCRIPT),
               "--url", APP_URL], **kwargs)
        return "app"
    browser_open(APP_URL)
    return "browser"


def wake_listener_command(which=None, test=False, parent_pid=None):
    """Argv for the fixed wake-listener script, or None if unavailable.
    No user text is ever interpolated into this command; the only
    arguments are our own -Test flag and the pet's integer pid (the
    listener exits by itself if the pet dies, so it never orphans)."""
    which = which or shutil.which
    powershell = which("powershell") or which("powershell.exe")
    if not powershell or not WAKE_SCRIPT.is_file():
        return None
    argv = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(WAKE_SCRIPT)]
    if test:
        argv.append("-Test")
    if parent_pid:
        argv += ["-ParentPid", str(int(parent_pid))]
    return argv


# --------------------------------------------------------------------------
# Tkinter UI (only built from main())
# --------------------------------------------------------------------------
class UltronPet:
    PET_H = 240
    MINI_SCALE = 0.55

    def __init__(self, root):
        import tkinter as tk
        self.tk = tk
        self.root = root
        self.state = "offline"
        self.snapshot = {"health_ok": False, "brain_state": None,
                         "brain": {}, "operator_active": False,
                         "opensky": None, "active_engine": None,
                         "reminders_due": []}
        self._switching_engine = False
        self.thinking = False
        self.speaking_until = 0.0
        self.mini = False
        self._press = None
        self._dragged = False
        self._click_job = None
        self._bubble_job = None
        self._bubble_shown = False
        self._entry_shown = False
        self._pos = None  # tracked ourselves; winfo_x lies before mapping
        self._phase = 0.0
        self._photo = None
        self._photo_mini = None
        self._sprites = {}       # variant -> PhotoImage (normal size)
        self._sprites_mini = {}  # variant -> PhotoImage (mini size)
        self._frame = PetFrame()
        self._animator = PetAnimator(now=time.monotonic())
        self._roamer = PetRoamer(now=time.monotonic())
        self._last_wake_at = None  # monotonic; roam stays put after wake
        self._menu_open = False
        self._bubble_kind = None
        self._next_pointer_check = 0.0
        self._bounds_cache = None
        self._bounds_at = 0.0
        self.config = load_config()
        self._wake_proc = None
        self._wake_wanted = False
        self._wake_state = "off"  # off|starting|listening|testing|
        #                           restarting|error
        self._wake_detail = ""    # recognizer culture|name from READY
        self._wake_error = ""
        self._wake_error_code = None
        self._wake_error_announced = False
        self._wake_test_mode = False
        self._wake_test_pending = False
        self._wake_announce = False
        self._wake_generation = 0  # stale reader/exit events check this
        self._wake_restart_job = None
        self._wake_policy = WakeRestartPolicy()
        self._wake_last_stderr = ""
        self._menu_idx = {}
        self._quitting = False
        # Ctrl+Alt+Space global hotkey (Windows). Callback fires on
        # the hotkey thread, so it only schedules onto the Tk loop.
        self._hotkey = GlobalHotkey(
            callback=lambda: self._schedule(self._hotkey_pressed),
            on_status=lambda status, detail: self._schedule(
                self._hotkey_status, status, detail))

        root.title("ULTRON Pet")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        if platform.system() == "Windows":
            try:
                root.attributes("-transparentcolor", KEY_COLOR)
            except Exception:
                pass
        root.configure(bg=KEY_COLOR)

        # Speech bubble (hidden until a reply / notice)
        self.bubble = tk.Label(
            root, text="", bg="#0b1226", fg="#e2e8f0", wraplength=270,
            justify="left", font=("Segoe UI", 10), padx=10, pady=8,
            relief="solid", borderwidth=1)
        # Pet canvas
        self.canvas = tk.Canvas(root, bg=KEY_COLOR, highlightthickness=0,
                                cursor="hand2")
        self.canvas.pack()
        # Command popover (hidden until click)
        self.entry_frame = tk.Frame(root, bg="#0b1226", padx=6, pady=6)
        self.entry = tk.Entry(self.entry_frame, bg="#020617", fg="#e2e8f0",
                              insertbackground="#22d3ee", relief="flat",
                              font=("Segoe UI", 11), width=26)
        self.entry.pack(side="left", fill="x", expand=True)
        send_btn = tk.Button(self.entry_frame, text="Send", command=self._send,
                             bg="#0891b2", fg="white", relief="flat",
                             font=("Segoe UI", 10, "bold"), padx=10)
        send_btn.pack(side="left", padx=(6, 0))
        self.entry.bind("<Return>", lambda e: self._send())
        self.entry.bind("<Escape>", lambda e: self._toggle_entry(False))

        self._load_image()
        self._build_menu()
        self._bind_mouse()
        self._layout()
        self._place_bottom_right()
        self._animate()
        threading.Thread(target=self._poll_loop, daemon=True).start()
        self._show_bubble("ULTRON pet ready, Sir. Click me to command, "
                          "double-click for the app. Say 'Hey Ultron' "
                          "after enabling Wake listening (right-click).",
                          seconds=8)
        if self.config.get("wake_listening"):
            self.root.after(800, lambda: self._set_wake_listening(True,
                                                                  announce=False))
        if self.config.get("hotkey", True):
            # Slight delay so a 'hotkey taken' bubble does not fight
            # the ready bubble; silent no-op off Windows.
            self.root.after(600, lambda: self._set_hotkey(True,
                                                          announce=False))

    def _schedule(self, fn, *args):
        """root.after from any thread; False if the window is gone."""
        try:
            self.root.after(0, fn, *args)
            return True
        except Exception:
            return False

    # -- reaction helpers (getattr-guarded so bare test objects and
    #    any partially-built pet never crash on animation) ---------------
    def _react(self, name, cooldown=0.0):
        animator = getattr(self, "_animator", None)
        if animator is None:
            return None
        return animator.trigger(name, time.monotonic(),
                                cooldown=cooldown)

    def _note_activity(self):
        animator = getattr(self, "_animator", None)
        if animator is not None:
            animator.note_activity(time.monotonic())

    def _pause_roam(self, seconds):
        roamer = getattr(self, "_roamer", None)
        if roamer is not None:
            roamer.pause_for(seconds, time.monotonic())

    def _mark_wake(self):
        """Wake phrase heard/typed: excited jump, and stay put a while
        so Sir can talk to a pet that is not wandering off."""
        self._last_wake_at = time.monotonic()
        self._pause_roam(WAKE_ROAM_PAUSE_SECONDS)
        self._react("wake")

    # -- image -------------------------------------------------------------
    def _load_image(self):
        self.img_w = int(self.PET_H * 0.62)
        self._sprites = {}
        self._sprites_mini = {}
        try:
            from PIL import Image, ImageTk
            img = Image.open(ASSET_PATH).convert("RGBA")
            # Pre-render every pose once (tilt/squash/glow/dim/flip),
            # flattened onto the magenta key last so transparency
            # survives. Animation only swaps these cached images.
            base = padded_sprite_base(img, self.PET_H)
            self.img_w = base.width
            self._sprites = {name: ImageTk.PhotoImage(variant)
                             for name, variant
                             in make_sprite_variants(base).items()}
            mini_base = base.resize(
                (round(base.width * self.MINI_SCALE),
                 round(base.height * self.MINI_SCALE)), Image.LANCZOS)
            self._sprites_mini = {name: ImageTk.PhotoImage(variant)
                                  for name, variant
                                  in make_sprite_variants(
                                      mini_base).items()}
            self._photo = self._sprites.get("normal")
            self._photo_mini = self._sprites_mini.get("normal")
        except Exception:
            self._photo = None  # drawn fallback in _draw
            self._photo_mini = None
            self._sprites = {}
            self._sprites_mini = {}

    def _pet_size(self):
        if self.mini:
            return (round(self.img_w * self.MINI_SCALE),
                    round(self.PET_H * self.MINI_SCALE))
        return self.img_w, self.PET_H

    # -- layout ------------------------------------------------------------
    def _layout(self):
        """Size the window to exactly what is visible (transparent areas
        should stay small so they do not block desktop clicks)."""
        pet_w, pet_h = self._pet_size()
        width = max(pet_w + 16, 300 if self._entry_visible() else 0,
                    292 if self._bubble_visible() else 0)
        height = pet_h + 26  # ring + label space
        if self._bubble_visible():
            height += self.bubble.winfo_reqheight() + 6
        if self._entry_visible():
            height += 44
        # keep bottom edge anchored when growing/shrinking
        if self._pos is not None:
            x, old_bottom = self._pos
            # growing wider (bubble/entry) must not push us off-screen
            x = max(0, min(x, self.root.winfo_screenwidth() - width - 8))
            y = max(old_bottom - height, 0)
            self._pos = (x, y + height)
            self.root.geometry(f"{width}x{height}+{x}+{y}")
        else:
            self.root.geometry(f"{width}x{height}")
        self.canvas.configure(width=width, height=pet_h + 26)
        self._draw()

    def _bubble_visible(self):
        return self._bubble_shown

    def _entry_visible(self):
        return self._entry_shown

    def _place_bottom_right(self):
        self.root.update_idletasks()
        w = self.root.winfo_reqwidth() or 200
        h = self.root.winfo_reqheight() or 280
        # Work area excludes the taskbar on Windows; the old fixed
        # 64px bottom margin is the fallback shape on other systems.
        bx, by, bw, bh = work_area_bounds(self.root)
        if platform.system() == "Windows":
            x, y = bx + bw - w - 24, by + bh - h - 12
        else:
            x, y = bx + bw - w - 24, by + bh - h - 64
        x, y = clamp_position(x, y, w, h, (bx, by, bw, bh), margin=0)
        self._pos = (x, y + h)
        self.root.geometry(f"+{x}+{y}")

    # -- drawing / animation ----------------------------------------------
    def _draw(self):
        c = self.canvas
        c.delete("all")
        pet_w, pet_h = self._pet_size()
        width = int(c.cget("width"))
        cx = width // 2
        frame = getattr(self, "_frame", PetFrame())
        self._phase = frame.phase
        colour, label = STATE_STYLE.get(self.state, STATE_STYLE["idle"])
        if frame.sleepy:
            colour = "#475569"
        # hologram ring under the pet, pulsing (faster/bigger when
        # thinking or reacting — frame.ring_scale carries that)
        ring_w = pet_w * 0.78 * frame.ring_scale
        ring_y = pet_h + 12
        c.create_oval(cx - ring_w / 2, ring_y - 7, cx + ring_w / 2,
                      ring_y + 7, outline=colour, width=2)
        c.create_oval(cx - ring_w / 3, ring_y - 4, cx + ring_w / 3,
                      ring_y + 4, outline=colour, width=1)
        sprites = self._sprites_mini if self.mini else self._sprites
        photo = sprites.get(frame.variant) or sprites.get("normal") \
            or (self._photo_mini if self.mini else self._photo)
        px, py = cx + frame.dx, pet_h // 2 + frame.dy
        if photo is not None:
            c.create_image(px, py, image=photo)
        else:
            # Fallback body if the asset is missing: never crash, still
            # reacts (offsets + dimming) even without the sprite.
            r = pet_w // 3
            body = "#0b1120" if frame.variant in (
                "dim", "droop", "sleepy") else "#111827"
            c.create_oval(px - r, py - pet_h // 2 + 10, px + r,
                          py - pet_h // 2 + 10 + 2 * r,
                          fill=body, outline=colour, width=3)
            c.create_oval(px - 14, py - 14, px + 14, py + 14,
                          fill=colour, outline="")
            c.create_text(px, py + pet_h // 2 - 30, text="ULTRON",
                          fill="#e2e8f0", font=("Segoe UI", 11, "bold"))
        if frame.zzz:
            # Sleepy Zzz bubble floating by its head (drawn, not the
            # speech-bubble widget, so it never resizes the window).
            zx = cx + pet_w * 0.30
            zy = 30 + math.sin(frame.phase * 1.3) * 4
            c.create_oval(zx - 20, zy - 13, zx + 20, zy + 13,
                          fill="#0b1226", outline="#475569", width=1)
            c.create_text(zx, zy, text="Zzz", fill="#94a3b8",
                          font=("Segoe UI", 10, "bold"))
        label = label + frame.label_suffix
        # Engine indicator: label suffix only — ring/dot keep the
        # existing state colours (offline red, thinking cyan, ...).
        label = label + engine_indicator_suffix(
            (getattr(self, "snapshot", None) or {}).get("opensky"))
        wake_state = getattr(self, "_wake_state", "off")
        if wake_state == "listening":
            label = label + " · wake listening"
        elif wake_state in ("starting", "testing", "restarting"):
            label = label + f" · wake {wake_state}"
        elif wake_state == "error":
            label = label + " · wake error"
        # Dot + label as one centred group: left-anchoring at the
        # centre clipped long labels ("Ready · Skydive Mode · wake
        # listening") in the narrow pet window. The dot keeps the
        # state colour; the label carries state/engine/wake text.
        half_text = min(cx - 14, len(label) * 2.3)
        dot_x = max(6, cx - half_text - 9)
        c.create_oval(dot_x - 4, ring_y + 10, dot_x + 4, ring_y + 18,
                      fill=colour, outline="")
        c.create_text(cx, ring_y + 14, text=label,
                      fill="#cbd5e1", font=("Segoe UI", 8))

    def _animate(self):
        """One animation tick. Low CPU by design: poses are cached
        images, the timer slows right down when idle/sleepy, the
        pointer is only polled twice a second, and the window only
        moves (geometry call) while actually roaming. Keeps running
        through the Quit ULTRON farewell bubble (roaming blocked);
        destroying the root cancels the pending timer."""
        now = time.monotonic()
        # speaking state expires on its own
        if self.state == "speaking" and time.time() > self.speaking_until:
            self._refresh_state()
        animator = self._animator
        # Cursor-near presence check (wakes a sleepy pet).
        if now >= self._next_pointer_check:
            self._next_pointer_check = now + 0.5
            try:
                pointer_x, pointer_y = self.root.winfo_pointerxy()
                centre_x = self.root.winfo_x() + self.root.winfo_width() / 2
                centre_y = self.root.winfo_y() + self.root.winfo_height() / 2
                if animator.note_cursor(pointer_x, pointer_y,
                                        centre_x, centre_y, now):
                    self._pause_roam(8)  # don't walk away from Sir
            except Exception:
                pass
        # Roaming step (blocked conditions are pure + unit-tested).
        moving = False
        if self._pos is not None:
            width = self.root.winfo_width() or self.root.winfo_reqwidth()
            height = self.root.winfo_height() \
                or self.root.winfo_reqheight()
            x, bottom = self._pos
            reason = roam_block_reason(
                enabled=self.config.get("roam", True),
                entry_open=self._entry_shown,
                bubble_showing=self._bubble_shown,
                dragging=bool(self._press and self._dragged),
                operator_active=bool(
                    self.snapshot.get("operator_active")),
                seconds_since_wake=(None if self._last_wake_at is None
                                    else now - self._last_wake_at),
                sleepy=animator.sleepy,
                menu_open=self._menu_open or self._quitting,
                hovering=animator.hover is not None)
            if self._bounds_cache is None \
                    or now - self._bounds_at > 5.0:
                self._bounds_cache = work_area_bounds(self.root)
                self._bounds_at = now
            new_x, new_y, moving, direction = self._roamer.step(
                now, x, bottom - height, width, height,
                self._bounds_cache,
                blocked=reason not in (None, "hovering", "disabled"),
                soft_blocked=reason == "hovering",
                enabled=reason != "disabled")
            animator.set_roaming(direction if moving else 0)
            if moving and (round(new_x) != x
                           or round(new_y) != bottom - height):
                nx, ny = round(new_x), round(new_y)
                self._pos = (nx, ny + height)
                self.root.geometry(f"+{nx}+{ny}")
        self._frame = animator.tick(
            now, base_state=self.state,
            prevent_sleep=self._entry_shown or self._menu_open)
        self._draw()
        frame = self._frame
        if frame.sleepy:
            delay = 450
        elif moving or frame.reaction not in ("idle", "hover",
                                             "offline") \
                or self.state in ("thinking", "speaking", "working"):
            delay = 60
        elif frame.reaction == "hover":
            delay = 80
        elif self.state == "offline":
            delay = 160
        else:
            delay = 120
        self.root.after(delay, self._animate)

    # -- state polling ------------------------------------------------------
    def _poll_loop(self):
        while True:
            snap = fetch_snapshot()
            self.root.after(0, self._apply_snapshot, snap)
            time.sleep(POLL_SECONDS)

    def _apply_snapshot(self, snap):
        self.snapshot = snap
        self._refresh_state()
        self._announce_due_reminders(
            (snap or {}).get("reminders_due") or [])

    def _announce_due_reminders(self, reminders):
        """Announce newly-due reminders once: bubble + spoken (voice
        toggle respected) + wake jump. Ids are deduped against pet
        config and persisted immediately, so a reminder the backend
        keeps listing as due is never announced twice, even across
        pet restarts. Returns the newly announced reminders."""
        if getattr(self, "_quitting", False) or not reminders:
            return []
        config = getattr(self, "config", None)
        if not isinstance(config, dict):
            config = self.config = {}
        new, updated = filter_new_reminders(
            reminders, config.get("announced_reminder_ids"))
        if not new:
            return []
        config["announced_reminder_ids"] = updated
        save_config(config)
        text = reminder_bubble(new)
        pet_log("pet-reminder",
                f"ids={[r['id'] for r in new]} text={text[:120]}")
        self._pause_roam(WAKE_ROAM_PAUSE_SECONDS)
        self._react("wake")
        self._show_bubble(text, seconds=max(10.0, bubble_seconds(text)))
        self._speak(text)
        return new

    def _refresh_state(self):
        previous = getattr(self, "state", "offline")
        self.state = map_state(
            self.snapshot.get("health_ok"),
            brain_state=self.snapshot.get("brain_state"),
            operator_active=self.snapshot.get("operator_active"),
            thinking=self.thinking,
            speaking=time.time() < self.speaking_until)
        # React to real transitions only (cooldowns stop a flapping
        # backend from making the pet shake/hop on every poll).
        if self.state == "offline" and previous != "offline":
            self._react("error", cooldown=8.0)
        elif previous == "offline" and self.state in (
                "idle", "working", "brain_stopped"):
            self._react("celebrate", cooldown=8.0)

    # -- bubble / entry -----------------------------------------------------
    def _show_bubble(self, text, seconds=None, kind="info"):
        self._bubble_kind = kind
        self.bubble.configure(text=text)
        if not self._bubble_shown:
            self._bubble_shown = True
            self.bubble.pack(side="top", fill="x", padx=4, pady=(4, 0),
                             before=self.canvas)
        self.root.update_idletasks()
        self._layout()
        if self._bubble_job:
            self.root.after_cancel(self._bubble_job)
        self._bubble_job = self.root.after(
            int((seconds or bubble_seconds(text)) * 1000), self._hide_bubble)

    def _hide_bubble(self):
        self._bubble_shown = False
        self._bubble_kind = None
        self.bubble.pack_forget()
        self._layout()

    def _toggle_entry(self, show=None):
        show = (not self._entry_shown) if show is None else show
        self._entry_shown = show
        if show:
            self._note_activity()  # a command wakes a sleepy pet
            if not self.snapshot.get("health_ok"):
                self._show_bubble(
                    "Backend offline, Sir. Keep the ULTRON Backend window "
                    "open (closing the app window is fine). If ULTRON is "
                    "fully closed, double-click start-ultron-app.bat.",
                    seconds=10)
            self.entry_frame.pack(side="bottom", fill="x", padx=4, pady=4)
            self.entry.focus_set()
        else:
            self.entry_frame.pack_forget()
        self._layout()

    # -- chat ---------------------------------------------------------------
    def _send(self):
        message = self.entry.get().strip()
        if not message or self.thinking:
            return
        self.entry.delete(0, "end")
        wake_hit = match_wake(message)
        if wake_hit and not wake_hit[1]:
            self._handle_wake(wake_hit[0], typed=True)
            return
        self.thinking = True
        self._note_activity()
        self._refresh_state()
        self._show_bubble("Thinking…", seconds=120)

        def work():
            success = True
            try:
                reply = send_chat(message)
            except ConnectionError as e:
                reply, success = str(e), False
            except Exception as e:  # never crash the pet
                reply, success = f"Something went wrong: {e}", False
            self.root.after(0, self._reply_done, reply, True, success)

        threading.Thread(target=work, daemon=True).start()

    def _reply_done(self, reply, speak=True, success=True):
        self.thinking = False
        # Celebrate a real success, droop/shake on a real failure.
        # The hop plays first; speaking bounce follows if voice is on.
        self._react("celebrate" if success else "error")
        self._refresh_state()
        self._show_bubble(reply)
        if speak:
            self._speak(reply)

    def _speak(self, text):
        """Speak via backend edge-tts (Ryan/Tamil auto). Silent on any
        failure — the bubble already shows the words, Sir. The pet
        bounces only while speech is actually expected: if playback
        never starts (no internet / not Windows), the speaking state
        is cleared instead of bouncing at silence."""
        if not self.config.get("voice_replies", True):
            return
        self._note_activity()
        until = time.time() + max(
            3.0, min(30.0, len(text or "") / 14.0))
        self.speaking_until = until
        self._refresh_state()

        def work():
            if not speak_text(text):
                def clear():
                    if self.speaking_until == until:
                        self.speaking_until = 0.0
                        self._refresh_state()
                try:
                    self.root.after(0, clear)
                except Exception:
                    pass

        threading.Thread(target=work, daemon=True).start()

    # -- mouse --------------------------------------------------------------
    def _bind_mouse(self):
        c = self.canvas
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_motion)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<Double-Button-1>", self._on_double)
        c.bind("<Button-3>", self._on_menu)
        c.bind("<Motion>", self._on_hover)
        c.bind("<Leave>", self._on_leave)

    def _on_hover(self, event):
        """Cursor over the pet: tilt/look toward it (and wake up)."""
        if self._press:
            return
        animator = getattr(self, "_animator", None)
        if animator is None:
            return
        was_sleepy = animator.sleepy
        pet_w, pet_h = self._pet_size()
        width = int(self.canvas.cget("width")) or pet_w
        dx_norm = (event.x - width / 2.0) / max(1.0, pet_w / 2.0)
        dy_norm = (event.y - pet_h / 2.0) / max(1.0, pet_h / 2.0)
        animator.set_hover(dx_norm, dy_norm, time.monotonic())
        if was_sleepy:
            self._pause_roam(8)

    def _on_leave(self, event=None):
        animator = getattr(self, "_animator", None)
        if animator is not None:
            animator.clear_hover()

    def _on_press(self, event):
        self._press = (event.x_root, event.y_root,
                       self.root.winfo_x(), self.root.winfo_y())
        self._dragged = False
        # Poke reaction right away (jump + glow); a drag starting
        # from here simply overrides it with the squash pose.
        line = self._react("poke")
        self._pause_roam(20)  # clicking pauses roaming a while
        if line and not self._bubble_shown:
            # Occasional short reply — never over a real reply bubble.
            self._show_bubble(line, seconds=2.8, kind="poke")

    def _on_motion(self, event):
        if not self._press:
            return
        dx = event.x_root - self._press[0]
        dy = event.y_root - self._press[1]
        if not is_click(dx, dy):
            self._dragged = True
            animator = getattr(self, "_animator", None)
            if animator is not None:
                animator.set_dragging(True, direction=dx,
                                      now=time.monotonic())
            nx, ny = self._press[2] + dx, self._press[3] + dy
            self.root.geometry(f"+{nx}+{ny}")
            self._pos = (nx, ny + self.root.winfo_height())

    def _on_release(self, event):
        if self._press and self._dragged:
            animator = getattr(self, "_animator", None)
            if animator is not None:
                # Landing bounce where Sir put it down.
                animator.set_dragging(False, now=time.monotonic())
            self._pause_roam(35)  # dragged: stay where Sir left it
        elif self._press and not self._dragged:
            # wait briefly so a double-click can cancel the single click
            self._click_job = self.root.after(280, self._single_click)
        self._press = None

    def _single_click(self):
        self._click_job = None
        self._toggle_entry()

    def _on_double(self, event):
        if self._click_job:
            self.root.after_cancel(self._click_job)
            self._click_job = None
        self._open_hud()

    def _open_hud(self):
        """Double-click / menu: ULTRON app window, not a browser tab."""
        try:
            open_ultron_app()
        except Exception:
            try:
                webbrowser.open(APP_URL)
            except Exception:
                self._show_bubble(
                    f"Open {APP_URL} in your browser, Sir, or double-click "
                    "start-ultron-app.bat.", seconds=10)

    # -- menu ---------------------------------------------------------------
    def _build_menu(self):
        tk = self.tk
        self.menu = tk.Menu(self.root, tearoff=0, bg="#0b1226",
                            fg="#e2e8f0", activebackground="#164e63")
        idx = self._menu_idx = {}

        def add(key, **kwargs):
            idx[key] = self.menu.index("end")
            idx[key] = 0 if idx[key] is None else idx[key] + 1
            self.menu.add_command(**kwargs)

        add("open", label="Open ULTRON app", command=self._open_hud)
        add("command", label="Command…",
            command=lambda: self._toggle_entry(True))
        add("hotkey", label=hotkey_menu_label(
            self.config.get("hotkey", True)),
            command=self._toggle_hotkey)
        self.menu.add_separator()
        add("skydive", label="Skydive Mode (Opensky)",
            command=lambda: self._on_switch_engine("opensky"))
        add("back_ultron", label="Back to ULTRON", state="disabled",
            command=lambda: self._on_switch_engine("ultron"))
        add("brain", label="Brain Start/Stop", command=self._brain_toggle)
        add("voice", label="Voice replies: On", command=self._toggle_voice)
        # Dynamic wake status (disabled label, refreshed on every open
        # and every listener state change — never a stale "On").
        add("wake_status", label="Wake: Off", state="disabled")
        add("wake", label="Wake listening: Off", command=self._toggle_wake)
        add("wake_test", label="Wake test", command=self._wake_test)
        add("mini", label="Mini mode", command=self._toggle_mini)
        add("roam", label="Roam: On", command=self._toggle_roam)
        self.menu.add_separator()
        add("quit_ultron", label="Quit ULTRON", command=self._quit_ultron)
        add("quit", label="Quit pet", command=self._quit)

    def _refresh_menu_labels(self):
        brain_state = (getattr(self, "snapshot", None) or {}).get(
            "brain_state")
        idx = getattr(self, "_menu_idx", {})
        try:
            if "skydive" in idx or "back_ultron" in idx:
                (sky_label, sky_state, back_label,
                 back_state) = opensky_menu_items(
                     (getattr(self, "snapshot", None) or {}).get(
                         "opensky"))
                if "skydive" in idx:
                    self.menu.entryconfigure(
                        idx["skydive"], label=sky_label,
                        state=sky_state)
                if "back_ultron" in idx:
                    self.menu.entryconfigure(
                        idx["back_ultron"], label=back_label,
                        state=back_state)
            if "hotkey" in idx:
                hotkey = getattr(self, "_hotkey", None)
                self.menu.entryconfigure(
                    idx["hotkey"], label=hotkey_menu_label(
                        self.config.get("hotkey", True),
                        status=getattr(hotkey, "status", "off")))
            if "brain" in idx:
                self.menu.entryconfigure(
                    idx["brain"],
                    label="Stop Brain" if brain_state == "running"
                    else "Start Brain")
            if "voice" in idx:
                self.menu.entryconfigure(
                    idx["voice"], label="Voice replies: "
                    + ("On" if self.config.get("voice_replies", True)
                       else "Off"))
            if "wake_status" in idx:
                self.menu.entryconfigure(
                    idx["wake_status"],
                    label=wake_status_label(self._wake_state,
                                            self._wake_detail,
                                            self._wake_error))
            if "wake" in idx:
                if self._wake_state == "error":
                    label = "Wake listening: Error (tap for Wake test)"
                elif (self._wake_wanted or self._wake_test_mode
                        or self._wake_state in ("starting", "listening",
                                                "testing", "restarting")):
                    label = "Wake listening: On"
                else:
                    label = "Wake listening: Off"
                self.menu.entryconfigure(idx["wake"], label=label)
            if "roam" in idx:
                self.menu.entryconfigure(
                    idx["roam"], label="Roam: "
                    + ("On" if self.config.get("roam", True)
                       else "Off"))
        except Exception:
            pass

    def _toggle_voice(self):
        self.config["voice_replies"] = not self.config.get(
            "voice_replies", True)
        save_config(self.config)
        self._refresh_menu_labels()
        msg = ("Voice replies on, Sir. I will speak with the neural voice "
               "(internet needed for speech; chat stays offline)."
               if self.config["voice_replies"]
               else "Voice replies off, Sir. Bubbles only.")
        self._show_bubble(msg, seconds=7)
        if self.config["voice_replies"]:
            self._speak("Voice replies on, Sir.")

    def _toggle_wake(self):
        if self._wake_state == "error" and not self._wake_wanted:
            self._wake_test()  # retry path after a fatal error
            return
        self._set_wake_listening(
            not (self._wake_wanted or self._wake_test_mode), announce=True)

    def _set_wake_listening(self, enabled, announce=True):
        if not enabled:
            self._wake_wanted = False
            self._wake_test_mode = False
            self._wake_test_pending = False
            self.config["wake_listening"] = False
            save_config(self.config)
            self._stop_wake_listener("toggle-off")
            self._wake_state = "off"
            self._wake_error = ""
            self._refresh_menu_labels()
            if announce:
                self._show_bubble(
                    "Wake listening off, Sir. I am not listening to the "
                    "microphone.", seconds=7)
            return
        self._wake_wanted = True
        self.config["wake_listening"] = True
        save_config(self.config)
        if self._wake_proc is not None or self._wake_state in (
                "starting", "listening", "restarting"):
            if announce:
                self._show_bubble(
                    wake_status_label(self._wake_state, self._wake_detail,
                                      self._wake_error)
                    + ", Sir.", seconds=8)
            return
        self._wake_policy.reset()
        self._wake_test_mode = False
        self._spawn_wake_listener(test=False, announce=announce)

    def _wake_test(self):
        """Menu 'Wake test': prove mic + recogniser + phrase end to end.
        If already listening, the next wake confirms the test. If off
        or in error, run a temporary test listener (config untouched)
        that reports Listening / heard-it / Error with guidance."""
        wake_log("pet-wake-test", f"state={self._wake_state}")
        if self._wake_test_mode and self._wake_proc is not None:
            self._show_bubble(
                "Wake test is listening, Sir — say 'Hey Ultron' or "
                "'Daddy is home' close to the mic now.", seconds=12)
            return
        if self._wake_state == "listening" and self._wake_proc is not None:
            self._wake_test_pending = True
            self._show_bubble(
                "Wake test: Listening"
                + (f" ({self._wake_detail.split('|')[0]})"
                   if self._wake_detail else "")
                + ", Sir. Say 'Hey Ultron' or 'Daddy is home' now and "
                "I will confirm I heard you.", seconds=15)
            return
        if self._wake_state in ("starting", "restarting"):
            self._wake_test_pending = True
            self._show_bubble(
                "Wake test: listener is " + self._wake_state
                + ", Sir. Give it a few seconds, then say 'Hey Ultron'. "
                "If nothing happens, check logs\\wake.log.", seconds=12)
            return
        # Off or error: temporary test listener.
        self._wake_policy.reset()
        self._wake_error = ""
        self._wake_error_code = None
        self._spawn_wake_listener(test=True, announce=True)

    def _spawn_wake_listener(self, test=False, announce=True):
        argv = wake_listener_command(test=test, parent_pid=os.getpid())
        if argv is None:
            self._wake_state = "error"
            self._wake_error = "PowerShell or listener script not found"
            self._wake_error_code = "ASSEMBLY_MISSING"
            if not test:
                self._wake_wanted = False
                self.config["wake_listening"] = False
                save_config(self.config)
            wake_log("pet-spawn-failed", self._wake_error)
            self._refresh_menu_labels()
            self._show_bubble(
                "Wake listening unavailable, Sir: PowerShell or the "
                "listener script was not found. Typed commands and the "
                "app mic still work. " + wake_guidance(), seconds=16)
            return False
        self._wake_generation += 1
        generation = self._wake_generation
        self._wake_test_mode = test
        self._wake_announce = announce
        self._wake_error_announced = False
        self._wake_last_stderr = ""
        try:
            kwargs = {"stdin": subprocess.DEVNULL,
                      "stdout": subprocess.PIPE,
                      "stderr": subprocess.PIPE,  # separate: stderr
                      # must not corrupt the stdout protocol, and is
                      # captured to logs/wake.log instead of vanishing
                      "text": True, "encoding": "utf-8",
                      "errors": "replace", "bufsize": 1,
                      "cwd": str(ROOT_DIR)}
            if platform.system() == "Windows":
                kwargs["creationflags"] = getattr(
                    subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(argv, **kwargs)
        except Exception as e:
            self._wake_proc = None
            self._wake_state = "error"
            self._wake_error = str(e)
            wake_log("pet-spawn-failed", f"test={test} error={e}")
            if not test:
                self._wake_wanted = False
                self.config["wake_listening"] = False
                save_config(self.config)
            self._refresh_menu_labels()
            self._show_bubble(
                f"Wake listener could not start, Sir: {e} "
                + wake_guidance(), seconds=16)
            return False
        self._wake_proc = proc
        self._wake_state = "testing" if test else "starting"
        wake_log("pet-spawn",
                 f"pid={proc.pid} test={test} "
                 f"attempt={self._wake_policy.attempts}")
        threading.Thread(target=self._wake_reader,
                         args=(proc, generation), daemon=True).start()
        threading.Thread(target=self._wake_stderr_reader,
                         args=(proc, generation), daemon=True).start()
        self._refresh_menu_labels()
        if announce:
            # Honest: not "listening" until the listener prints READY.
            self._show_bubble(
                ("Wake test starting, Sir — checking microphone and "
                 "English recogniser…" if test else
                 "Starting wake listener, Sir — checking microphone "
                 "and English recogniser…"), seconds=10)
        return True

    def _stop_wake_listener(self, reason="stop"):
        self._wake_generation += 1  # invalidate reader/exit callbacks
        if self._wake_restart_job is not None:
            try:
                self.root.after_cancel(self._wake_restart_job)
            except Exception:
                pass
            self._wake_restart_job = None
        proc, self._wake_proc = self._wake_proc, None
        if proc is not None:
            wake_log("pet-stop", f"pid={proc.pid} reason={reason}")
            kill_process_tree(proc, timeout=3)

    def _wake_reader(self, proc, generation):
        try:
            for line in proc.stdout:
                event = parse_wake_line(line)
                if event is not None:
                    self.root.after(0, self._wake_event, event,
                                    generation, proc)
        except Exception as e:
            wake_log("pet-reader-error", str(e))
        finally:
            try:
                returncode = proc.wait(timeout=5)
            except Exception:
                returncode = proc.poll()
            wake_log("pet-listener-exit",
                     f"pid={proc.pid} returncode={returncode}")
            try:
                self.root.after(0, self._wake_exited, generation, proc,
                                returncode)
            except Exception:
                pass

    def _wake_stderr_reader(self, proc, generation):
        try:
            for line in proc.stderr:
                text = (line or "").strip()
                if text:
                    if generation == self._wake_generation:
                        self._wake_last_stderr = text
                    wake_log("listener-stderr", text)
        except Exception:
            pass

    def _wake_event(self, event, generation, proc):
        if generation != self._wake_generation or proc is not self._wake_proc:
            return  # stale listener (stopped/restarted already)
        kind = event["type"]
        if kind == "ready":
            self._wake_detail = event["detail"]
            self._wake_state = "testing" if self._wake_test_mode \
                else "listening"
            self._wake_error = ""
            self._wake_policy.note_ready()
            wake_log("pet-ready", event["detail"] or "no detail")
            self._refresh_menu_labels()
            if self._wake_test_mode:
                self._show_bubble(
                    "Wake test: Listening"
                    + (f" ({event['detail'].split('|')[0]})"
                       if event["detail"] else "")
                    + ", Sir. Say 'Hey Ultron' or 'Daddy is home' "
                    "close to the mic now.", seconds=20)
            elif self._wake_announce:
                self._show_bubble(
                    "Wake listening on, Sir. Say 'Hey Ultron' or "
                    "'Daddy is home'. I listen only for those phrases "
                    "— no recording, nothing stored.", seconds=11)
            self._wake_announce = False
        elif kind == "wake":
            wake_log("pet-wake", f"kind={event['kind']} {event['detail']}")
            if self._wake_test_mode:
                self._stop_wake_listener("wake-test-passed")
                self._wake_test_mode = False
                self._wake_state = "off"
                self._mark_wake()  # heard Sir: excited jump
                self._refresh_menu_labels()
                msg = ("Wake test worked, Sir — I heard you"
                       + (f" ({event['detail']})" if event["detail"]
                          else "")
                       + ". Right-click me > Wake listening: On to "
                       "keep me listening.")
                self._show_bubble(msg, seconds=14)
                self._speak("Wake test worked, Sir. I heard you.")
            elif self._wake_test_pending:
                self._wake_test_pending = False
                self._handle_wake(event["kind"],
                                  prefix="Wake test worked, Sir. ")
            else:
                self._handle_wake(event["kind"])
        elif kind == "low":
            wake_log("pet-low-confidence", event["detail"])
            if self._wake_test_mode:
                self._show_bubble(
                    "I almost heard that, Sir (" + event["detail"]
                    + ") — confidence was low. Speak a little closer "
                    "to the mic and say 'Hey Ultron' again.",
                    seconds=12)
        elif kind == "timeout":
            wake_log("pet-wake-test-timeout", event["detail"])
            self._stop_wake_listener("wake-test-timeout")
            self._wake_test_mode = False
            self._wake_state = "error"
            self._wake_error = "test heard nothing"
            self._refresh_menu_labels()
            self._show_bubble(wake_guidance("TIMEOUT"), seconds=18)
        elif kind == "error":
            self._wake_error_code = event["code"]
            self._wake_error = event["detail"] or event["code"] or "error"
            wake_log("pet-listener-error",
                     f"code={event['code']} {event['detail']}")
            if is_fatal_wake_error(event["code"]):
                self._wake_error_announced = True
                self._show_bubble(
                    wake_guidance(event["code"], event["detail"]),
                    seconds=18)
            # Exit handler decides restart vs error state.
        else:  # info / unknown: log, never act
            wake_log("pet-listener-" + kind, event["detail"])

    def _wake_exited(self, generation, proc, returncode):
        if generation != self._wake_generation or self._quitting:
            return
        if proc is self._wake_proc:
            self._wake_proc = None
        was_test = self._wake_test_mode
        self._wake_test_mode = False
        detail = self._wake_error or self._wake_last_stderr or \
            f"listener exited (code {returncode})"
        if was_test:
            self._wake_state = "error"
            self._wake_error = detail
            self._refresh_menu_labels()
            if not self._wake_error_announced:
                self._show_bubble(
                    wake_guidance(self._wake_error_code, detail),
                    seconds=18)
            return
        if not self._wake_wanted:
            self._wake_state = "off"
            self._refresh_menu_labels()
            return
        if is_fatal_wake_error(self._wake_error_code):
            # Retrying cannot fix a missing recogniser / blocked mic.
            self._wake_state = "error"
            self._wake_wanted = False
            self.config["wake_listening"] = False
            save_config(self.config)
            wake_log("pet-wake-fatal", detail)
            self._refresh_menu_labels()
            if not self._wake_error_announced:
                self._show_bubble(
                    wake_guidance(self._wake_error_code, detail),
                    seconds=18)
            return
        delay = self._wake_policy.note_exit()
        if delay is None:
            self._wake_state = "error"
            self._wake_error = detail
            self._wake_wanted = False
            self.config["wake_listening"] = False
            save_config(self.config)
            wake_log("pet-wake-gave-up",
                     f"restarts={WAKE_MAX_RESTARTS} {detail}")
            self._refresh_menu_labels()
            self._show_bubble(wake_guidance("GAVE_UP", detail), seconds=18)
            return
        attempt = self._wake_policy.attempts
        self._wake_state = "restarting"
        self._wake_error = ""
        self._wake_error_code = None
        wake_log("pet-restart-scheduled",
                 f"attempt={attempt}/{WAKE_MAX_RESTARTS} delay={delay}s "
                 f"returncode={returncode} {detail}")
        self._refresh_menu_labels()
        self._show_bubble(
            f"Wake listener stopped unexpectedly, Sir — restarting "
            f"({attempt}/{WAKE_MAX_RESTARTS}) in {delay:.0f}s. "
            "Details in logs\\wake.log.", seconds=9)

        def respawn(gen=generation):
            self._wake_restart_job = None
            if (gen == self._wake_generation and self._wake_wanted
                    and not self._quitting):
                self._spawn_wake_listener(test=False, announce=True)

        self._wake_restart_job = self.root.after(int(delay * 1000), respawn)

    def _wake_failed(self, message):
        """Back-compat shim: fatal wake failure with guidance."""
        self._stop_wake_listener("failed")
        self._wake_wanted = False
        self._wake_state = "error"
        self._wake_error = message
        self.config["wake_listening"] = False
        save_config(self.config)
        wake_log("pet-wake-failed", message)
        self._refresh_menu_labels()
        self._show_bubble(wake_guidance(None, message), seconds=16)

    def _handle_wake(self, kind, typed=False, prefix=""):
        """'Hey Ultron' -> ready for a command. 'Daddy is home' -> welcome,
        open the app, start the brain if it is downloaded but stopped."""
        reply = prefix + WAKE_REPLIES.get(kind, WAKE_REPLIES["hey"])
        self._mark_wake()  # excited jump; roaming pauses
        self._show_bubble(reply, seconds=9)
        self._speak(reply)
        if kind == "home":
            self._open_hud()
            brain = (self.snapshot.get("brain") or {})
            models = brain.get("models") or []
            if (self.snapshot.get("health_ok")
                    and brain.get("state") not in ("running", "starting")
                    and any(m.get("installed") for m in models)):
                snap = dict(self.snapshot)

                def start_brain():
                    try:
                        msg = brain_toggle(snap)
                    except Exception as e:
                        msg = f"Brain could not start, Sir: {e}"
                    self.root.after(0, self._show_bubble, msg)
                    self.root.after(0, self._speak, msg)

                threading.Thread(target=start_brain, daemon=True).start()
        else:
            self._toggle_entry(True)

    def _on_menu(self, event):
        self._refresh_menu_labels()
        self._menu_open = True  # never roam away from an open menu
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._menu_open = False
            self.menu.grab_release()

    def _brain_toggle(self):
        if not self.snapshot.get("health_ok"):
            self._show_bubble("Backend offline, Sir — start ULTRON first "
                              "(start-ultron-app.bat), then I can control "
                              "the brain.", seconds=9)
            return
        snap = dict(self.snapshot)

        def work():
            try:
                msg = brain_toggle(snap)
            except Exception as e:
                msg = f"Brain control failed, Sir: {e}"
                self.root.after(0, self._react, "error")
            self.root.after(0, self._show_bubble, msg)

        threading.Thread(target=work, daemon=True).start()

    def _toggle_mini(self):
        self.mini = not self.mini
        self._note_activity()
        self._layout()

    def _toggle_roam(self):
        self.config["roam"] = not self.config.get("roam", True)
        save_config(self.config)
        self._refresh_menu_labels()
        self._note_activity()
        if self.config["roam"]:
            roamer = getattr(self, "_roamer", None)
            if roamer is not None:
                roamer.schedule(4.0, time.monotonic())
            self._show_bubble(
                "Roam on, Sir. I will wander gently along the edge "
                "now and then — right-click me > Roam: Off to stop "
                "me.", seconds=6)
        else:
            animator = getattr(self, "_animator", None)
            if animator is not None:
                animator.set_roaming(0)
            self._show_bubble("Roam off, Sir. I will stay right here.",
                              seconds=5)

    # -- Opensky (Skydive Mode) switch --------------------------------------
    def _on_switch_engine(self, engine):
        """Menu 'Skydive Mode (Opensky)' / 'Back to ULTRON'. Calls the
        backend switch API on a worker thread; never downloads or
        installs anything from the pet."""
        if getattr(self, "_switching_engine", False):
            return
        self._note_activity()
        self._pause_roam(20)
        if not (getattr(self, "snapshot", None) or {}).get("health_ok"):
            self._react("error")
            self._show_bubble(
                "Backend offline, Sir — start ULTRON first "
                "(start-ultron-app.bat), then I can switch engines.",
                seconds=9)
            return
        self._switching_engine = True
        self._show_bubble(
            "Switching to Skydive Mode, Sir…" if engine == "opensky"
            else "Switching back to ULTRON, Sir…", seconds=20)

        def work():
            try:
                result = switch_engine(engine)
            except urllib.error.HTTPError as e:
                self._schedule(self._switch_engine_failed, engine,
                               f"http-{e.code}")
            except Exception as e:
                self._schedule(self._switch_engine_failed, engine,
                               str(e))
            else:
                self._schedule(self._switch_engine_done, engine, result)

        threading.Thread(target=work, daemon=True).start()

    def _switch_engine_done(self, engine, result):
        self._switching_engine = False
        outcome = opensky_switch_outcome(engine, result)
        # Reflect the new engine immediately; the next poll confirms.
        snapshot = getattr(self, "snapshot", None)
        if isinstance(snapshot, dict):
            opensky = dict(snapshot.get("opensky") or {})
            opensky.update(
                {"installed": outcome["installed"],
                 "active_engine": outcome["active_engine"]})
            snapshot["opensky"] = opensky
            snapshot["active_engine"] = outcome["active_engine"]
        pet_log("pet-engine-switch",
                f"target={engine} active={outcome['active_engine']} "
                f"installed={outcome['installed']}")
        if outcome["reaction"] == "wake":
            self._mark_wake()  # excited jump + roam pause
        elif outcome["reaction"]:
            self._react(outcome["reaction"])
        self._refresh_menu_labels()
        self._show_bubble(outcome["bubble"],
                          seconds=max(9.0,
                                      bubble_seconds(outcome["bubble"])))
        self._speak(outcome["bubble"])
        if outcome["open_app"]:
            # Not installed: guidance bubble above + ULTRON app so
            # Sir can press Install Opensky in the HUD. No download
            # is ever started from the pet.
            self._open_hud()
        return outcome

    def _switch_engine_failed(self, engine, detail):
        self._switching_engine = False
        pet_log("pet-engine-switch-failed",
                f"target={engine} detail={detail}")
        self._react("error")
        if str(detail).startswith("http-404") \
                or str(detail).startswith("http-405"):
            msg = ("Opensky bridge innum indha backend-la illa, Sir. "
                   "ULTRON update pannitu HUD-la Install Opensky "
                   "press pannunga.")
            self._show_bubble(msg, seconds=12)
            self._speak(msg)
            self._open_hud()
        else:
            self._show_bubble(
                "Engine switch panna mudiyala, Sir — backend "
                "offline-a irukalam. ULTRON open-la iruka-nu "
                "check pannunga.", seconds=10)
        return None

    # -- global hotkey Ctrl+Alt+Space ---------------------------------------
    def _hotkey_pressed(self):
        """Hotkey fired (already marshalled to the Tk thread): toggle
        the command box from anywhere. Opensky owns Ctrl+Space; this
        is Ctrl+Alt+Space, so Skydive push-to-talk is untouched."""
        if getattr(self, "_quitting", False):
            return
        self._note_activity()
        self._pause_roam(20)
        try:
            self.root.lift()
        except Exception:
            pass
        self._toggle_entry()

    def _hotkey_status(self, status, detail=""):
        """Hotkey thread status (Tk thread via _schedule). Only
        failures bubble; success/unsupported stay quiet at startup."""
        self._refresh_menu_labels()
        if status == "taken":
            self._show_bubble(
                f"{HOTKEY_SPEC} hotkey vera app use pannudhu, Sir, "
                "so enakku kedaikala. Click me for the command box, "
                "or right-click > Hotkey to retry later.",
                seconds=12)
        elif status == "error":
            self._show_bubble(
                f"{HOTKEY_SPEC} hotkey start aagala, Sir. "
                "Click me for the command box; details in "
                "logs\\pet.log.", seconds=10)

    def _set_hotkey(self, enabled, announce=True):
        self.config["hotkey"] = bool(enabled)
        save_config(self.config)
        hotkey = getattr(self, "_hotkey", None)
        if hotkey is None:
            hotkey = self._hotkey = GlobalHotkey(
                callback=lambda: self._schedule(self._hotkey_pressed),
                on_status=lambda s, d: self._schedule(
                    self._hotkey_status, s, d))
        if enabled:
            started = hotkey.start()
        else:
            hotkey.stop()
            started = False
        self._refresh_menu_labels()
        if announce:
            if not enabled:
                self._show_bubble(
                    f"Hotkey {HOTKEY_SPEC} off, Sir. Click me for "
                    "the command box.", seconds=6)
            elif hotkey.status == "unsupported":
                self._show_bubble(
                    f"Hotkey {HOTKEY_SPEC} Windows-la mattum work "
                    "aagum, Sir. Click me for the command box.",
                    seconds=8)
            elif started:
                # Registration result arrives via _hotkey_status;
                # if the combination is taken, that bubble replaces
                # this one with guidance.
                self._show_bubble(
                    f"Hotkey {HOTKEY_SPEC} on, Sir. Enga irundhalum "
                    "press panna command box open/close aagum. "
                    "(Opensky Ctrl+Space vera, clash illa.)",
                    seconds=8)
        return started

    def _toggle_hotkey(self):
        self._note_activity()
        self._set_hotkey(not self.config.get("hotkey", True),
                         announce=True)

    def _stop_hotkey(self):
        hotkey = getattr(self, "_hotkey", None)
        if hotkey is not None:
            try:
                hotkey.stop()
            except Exception:
                pass

    def _quit(self):
        """Quit pet only — backend/app keep running (original behaviour)."""
        self._quitting = True
        self._stop_hotkey()
        self._stop_wake_listener("quit-pet")
        release_single_instance()
        self.root.destroy()

    def _quit_ultron(self):
        """Quit ULTRON: stop wake listener, stop the backend (shutdown
        endpoint, else logs/backend.pid, else verified port owner —
        see stop_backend), then quit the pet. Brain engine is a child
        of the backend and stops with it."""
        if self._quitting:
            return
        self._quitting = True
        self._wake_wanted = False
        self._stop_hotkey()
        self._stop_wake_listener("quit-ultron")
        self._wake_state = "off"
        self._refresh_menu_labels()
        wake_log("pet-quit-ultron", "stopping backend + pet")
        self._show_bubble("Stopping ULTRON, Sir…", seconds=15)

        def work():
            try:
                result = stop_backend()
            except Exception as e:
                result = {"stopped": False, "detail": str(e)}
            wake_log("pet-quit-ultron-result",
                     f"stopped={result.get('stopped')} "
                     f"method={result.get('method')} "
                     f"{result.get('detail', '')}")
            try:
                self.root.after(0, self._quit_ultron_done, result)
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _quit_ultron_done(self, result):
        if result.get("stopped"):
            self._show_bubble(
                "ULTRON stopped, Sir. Double-click start-ultron-app.bat "
                "to bring me back.", seconds=10)
            delay = 1600
        else:
            self._show_bubble(
                "Pet closing, Sir, but the backend may still run: "
                + str(result.get("detail", ""))[:160]
                + " Double-click stop-ultron.bat to stop everything.",
                seconds=12)
            delay = 4500
        release_single_instance()
        self.root.after(delay, self.root.destroy)


def self_check():
    """Headless smoke: asset + logic, no window. Returns list of problems."""
    problems = []
    if not ASSET_PATH.exists():
        problems.append(f"asset missing: {ASSET_PATH}")
    else:
        try:
            from PIL import Image
            img = Image.open(ASSET_PATH)
            if img.mode != "RGBA":
                problems.append(f"asset mode {img.mode}, expected RGBA")
            corners = [img.getpixel(p)[3] for p in
                       [(0, 0), (img.width - 1, 0), (0, img.height - 1),
                        (img.width - 1, img.height - 1)]]
            if any(c > 16 for c in corners):
                problems.append(f"asset corners not transparent: {corners}")
            if img.getpixel((img.width // 2, img.height // 3))[3] < 200:
                problems.append("asset centre not opaque")
            # Every pre-rendered pose: same size, magenta key corners
            # (transparency must survive tilt/squash/glow/flip).
            variants = make_sprite_variants(
                padded_sprite_base(img, UltronPet.PET_H))
            if set(variants) != set(SPRITE_VARIANTS):
                problems.append("sprite variant set incomplete")
            sizes = {v.size for v in variants.values()}
            if len(sizes) != 1:
                problems.append(f"sprite variant sizes differ: {sizes}")
            for name, variant in variants.items():
                corners = [variant.getpixel(p) for p in
                           [(0, 0), (variant.width - 1, 0),
                            (0, variant.height - 1),
                            (variant.width - 1, variant.height - 1)]]
                if any(px != (255, 0, 255) for px in corners):
                    problems.append(
                        f"variant {name} corners not magenta key")
                    break
        except Exception as e:
            problems.append(f"asset check failed: {e}")
    if map_state(False) != "offline" or map_state(True, "running") != "idle":
        problems.append("state mapping broken")
    if not is_click(2, 2) or is_click(40, 0):
        problems.append("click threshold broken")
    if match_wake("Hey Ultron open chrome") != ("hey", "open chrome"):
        problems.append("wake matcher broken (hey)")
    if match_wake("Daddy is home") != ("home", ""):
        problems.append("wake matcher broken (home)")
    if match_wake("I said hey ultron yesterday") is not None:
        problems.append("wake matcher false positive")
    if match_wake("hey ultra") != ("hey", ""):
        problems.append("wake matcher broken (hey ultra variant)")
    if match_wake("hey ultron wake up") != ("hey", ""):
        problems.append("wake matcher broken (hey ultron wake up)")
    if match_wake("daddys home") != ("home", ""):
        problems.append("wake matcher broken (daddys home)")
    if parse_wake_line("READY:en-IN|test")["type"] != "ready":
        problems.append("wake protocol parse broken (READY)")
    if parse_wake_line("WAKE:hey:hey ultra:0.42")["kind"] != "hey":
        problems.append("wake protocol parse broken (WAKE)")
    err = parse_wake_line("ERROR:MIC_UNAVAILABLE:no mic")
    if err["code"] != "MIC_UNAVAILABLE" or not is_fatal_wake_error(
            err["code"]):
        problems.append("wake protocol parse broken (ERROR)")
    if DEFAULT_CONFIG.get("roam") is not True:
        problems.append("roam should default on")
    if DEFAULT_CONFIG.get("hotkey") is not True:
        problems.append("hotkey should default on")
    try:
        mods, vk, label = parse_hotkey()
        # Ctrl+Alt+Space — must include Alt so it never clashes with
        # Opensky's Ctrl+Space push-to-talk.
        if (mods, vk, label) != (MOD_CONTROL | MOD_ALT, 0x20,
                                 "Ctrl+Alt+Space"):
            problems.append("hotkey spec is not Ctrl+Alt+Space")
    except Exception as e:
        problems.append(f"hotkey parse broken: {e}")
    if opensky_switch_outcome(
            "opensky", {"installed": True})["bubble"] \
            != SKYDIVE_SWITCH_BUBBLE:
        problems.append("skydive switch bubble broken")
    if not opensky_switch_outcome(
            "opensky", {"installed": False})["open_app"]:
        problems.append("opensky not-installed should open the app")
    _due = parse_due_reminders(
        {"reminders": [{"id": 7, "text": "water"}]})
    _new, _ids = filter_new_reminders(_due, [])
    _again, _ = filter_new_reminders(_due, _ids)
    if len(_new) != 1 or _again:
        problems.append("reminder dedupe broken")
    animator = PetAnimator(now=0.0)
    animator.trigger("poke", 0.0)
    if animator.tick(0.27).reaction != "poke":
        problems.append("poke reaction broken")
    if not animator.tick(IDLE_SLEEP_SECONDS + 10).zzz:
        problems.append("sleepy reaction broken")
    roamer = PetRoamer(now=0.0, rng=random.Random(1),
                       initial_pause=0.0)
    rx, ry, _, _ = roamer.step(1.0, 700, 500, 180, 280,
                               (0, 0, 1000, 800))
    if not (0 <= rx <= 1000 - 180 and 0 <= ry <= 800 - 280):
        problems.append("roamer left the work area")
    if roam_block_reason(entry_open=True) is None \
            or roam_block_reason() is not None:
        problems.append("roam block conditions broken")
    if not WAKE_SCRIPT.is_file():
        problems.append(f"wake listener script missing: {WAKE_SCRIPT}")
    if not APP_SCRIPT.is_file():
        problems.append(f"app shell missing: {APP_SCRIPT}")
    return problems


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--check" in argv:
        problems = self_check()
        if problems:
            print("PET CHECK FAILED:")
            for p in problems:
                print(" -", p)
            return 1
        print(f"Pet check OK: asset {ASSET_PATH.name}, states "
              f"{sorted(STATE_STYLE)}, {len(SPRITE_VARIANTS)} sprite "
              f"variants, reactions+roam OK, API {API_BASE}, "
              f"config {load_config()}, wake script present")
        return 0
    if not acquire_single_instance():
        print("ULTRON pet is already running; not starting a second one.")
        return 0
    try:
        import tkinter as tk
    except Exception as e:
        print(f"Tkinter unavailable, pet cannot start: {e}")
        release_single_instance()
        return 1
    root = tk.Tk()
    UltronPet(root)
    try:
        root.mainloop()
    finally:
        release_single_instance()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
