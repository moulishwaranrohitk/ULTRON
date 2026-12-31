"""Computer-operator core: screenshot / mouse / keyboard with strict validation.

Design rules:
- pyautogui / Pillow / pyperclip are imported LAZILY, so the backend always
  starts on a headless machine (no display, missing libs, CI, this VM).
- A driver abstraction lets tests inject a fake driver, and
  ULTRON_OPERATOR_MOCK=1 enables a built-in MockDriver (synthetic screen,
  clearly labelled MOCK) for demos/tests. Mock is always reported as mock.
- pyautogui.FAILSAFE stays True (slam mouse to a corner to abort) and a small
  PAUSE is set between pyautogui calls.
- No shell anywhere: apps launch via subprocess.Popen with a list of args and
  an allowlist; URLs go through webbrowser.open (http/https only).
"""
import base64
import io
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
import webbrowser
from urllib.parse import urlparse

from ..config import screenshot_width
from ..security.permissions import redact

READONLY_ACTIONS = {"screenshot", "screen_size", "mouse_move", "scroll",
                    "wait", "clipboard_get"}
ACTIONS = READONLY_ACTIONS | {
    "click", "double_click", "right_click", "drag", "type_text",
    "press_key", "hotkey", "open_url", "open_app", "clipboard_set",
}

ALLOWED_KEYS = {
    "enter", "tab", "space", "backspace", "delete", "esc", "escape",
    "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
    "insert", "shift", "ctrl", "alt", "win", "command", "capslock",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
} | {chr(c) for c in range(ord("a"), ord("z") + 1)} \
  | {str(d) for d in range(10)} \
  | {".", ",", "-", "=", "/", "\\", ";", "'", "[", "]", "`"}

# app name -> candidate executables per platform (first found via shutil.which).
# Deliberately NO shell / cmd / powershell / terminal.
APP_ALLOWLIST = {
    "notepad": {"windows": ["notepad.exe"], "linux": ["gedit", "gnome-text-editor", "kate"],
                "darwin": ["open"]},
    "calculator": {"windows": ["calc.exe"], "linux": ["gnome-calculator", "kcalc"],
                   "darwin": ["open"]},
    "paint": {"windows": ["mspaint.exe"], "linux": ["kolourpaint", "gimp"],
              "darwin": ["open"]},
    "explorer": {"windows": ["explorer.exe"], "linux": ["nautilus", "dolphin", "thunar"],
                 "darwin": ["open"]},
    "chrome": {"windows": ["chrome.exe"], "linux": ["google-chrome", "chromium",
                                                   "chromium-browser"],
               "darwin": ["open"]},
    "edge": {"windows": ["msedge.exe"], "linux": ["microsoft-edge"], "darwin": ["open"]},
    # Code.exe first: a .cmd shim cannot be CreateProcess'd directly and
    # only works through the os.startfile fallback in launch_app().
    "vscode": {"windows": ["code.exe", "code.cmd"], "linux": ["code"], "darwin": ["code"]},
    "code": {"windows": ["code.exe", "code.cmd"], "linux": ["code"], "darwin": ["code"]},
}
_MAC_APP_NAMES = {"notepad": "TextEdit", "calculator": "Calculator", "paint": "Preview",
                  "explorer": "Finder", "chrome": "Google Chrome",
                  "edge": "Microsoft Edge", "vscode": "Visual Studio Code",
                  "code": "Visual Studio Code"}


class OperatorUnavailable(Exception):
    """Operator cannot run here (no display / libs missing / clipboard absent)."""


class EmergencyStopped(Exception):
    """Emergency stop is engaged; action was not executed."""


# ---------------------------------------------------------------- emergency stop
_emergency_stop = threading.Event()


def set_emergency_stop():
    _emergency_stop.set()


def clear_emergency_stop():
    _emergency_stop.clear()


def emergency_stopped() -> bool:
    return _emergency_stop.is_set()


# ---------------------------------------------------------------- drivers
class RealDriver:
    """Drives the real desktop via pyautogui (+ pyperclip for clipboard)."""
    mock = False

    def __init__(self):
        import pyautogui  # lazy: fails headless, caught by get_driver()

        pyautogui.FAILSAFE = True   # never disabled
        pyautogui.PAUSE = 0.05
        self._pg = pyautogui
        w, h = pyautogui.size()     # also proves a display is reachable
        self._size = (int(w), int(h))

    def screen_size(self):
        w, h = self._pg.size()
        return int(w), int(h)

    def screenshot_image(self):
        return self._pg.screenshot()  # PIL Image

    def mouse_move(self, x, y):
        self._pg.moveTo(x, y)

    def click(self, x, y, button="left", clicks=1):
        self._pg.click(x=x, y=y, button=button, clicks=clicks)

    def drag(self, x1, y1, x2, y2, duration=0.5):
        self._pg.moveTo(x1, y1)
        self._pg.dragTo(x2, y2, duration=duration, button="left")

    def scroll(self, amount, x=None, y=None):
        if x is not None and y is not None:
            self._pg.moveTo(x, y)
        self._pg.scroll(amount)

    def type_text(self, text):
        self._pg.write(text, interval=0.01)

    def press_key(self, key):
        self._pg.press("esc" if key == "escape" else key)

    def hotkey(self, keys):
        self._pg.hotkey(*[("esc" if k == "escape" else k) for k in keys])

    def clipboard_get(self):
        try:
            import pyperclip
            return pyperclip.paste()
        except Exception as e:
            raise OperatorUnavailable(f"Clipboard unavailable: {e}")

    def clipboard_set(self, text):
        try:
            import pyperclip
            pyperclip.copy(text)
        except Exception as e:
            raise OperatorUnavailable(f"Clipboard unavailable: {e}")

    def open_url(self, url):
        launch_url(url)

    def open_app(self, app):
        launch_app(app)


class MockDriver:
    """Synthetic driver for tests/demos. Records every call; fake screen.

    Enabled with ULTRON_OPERATOR_MOCK=1 or injected by tests. Status always
    reports mock=True so it can never be mistaken for real control.
    """
    mock = True
    WIDTH, HEIGHT = 1280, 800

    def __init__(self):
        self.calls = []          # [(method, args_dict), ...]
        self._clipboard = ""

    def _record(self, name, **kw):
        self.calls.append((name, kw))

    def screen_size(self):
        return self.WIDTH, self.HEIGHT

    def screenshot_image(self):
        self._record("screenshot")
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (self.WIDTH, self.HEIGHT), (10, 18, 38))
        d = ImageDraw.Draw(img)
        d.rectangle([40, 40, self.WIDTH - 40, self.HEIGHT - 40],
                    outline=(0, 200, 255), width=3)
        d.text((80, 80), "MOCK SCREEN - ULTRON operator test mode (not a real desktop)",
               fill=(0, 220, 255))
        d.text((80, 120), f"{self.WIDTH}x{self.HEIGHT}", fill=(180, 200, 255))
        return img

    def mouse_move(self, x, y):
        self._record("mouse_move", x=x, y=y)

    def mouse_position(self):
        self._record("mouse_position")
        return self.WIDTH // 2, self.HEIGHT // 2

    def click(self, x, y, button="left", clicks=1):
        self._record("click", x=x, y=y, button=button, clicks=clicks)

    def drag(self, x1, y1, x2, y2, duration=0.5):
        self._record("drag", x1=x1, y1=y1, x2=x2, y2=y2, duration=duration)

    def scroll(self, amount, x=None, y=None):
        self._record("scroll", amount=amount, x=x, y=y)

    def type_text(self, text):
        self._record("type_text", text=text)

    def press_key(self, key):
        self._record("press_key", key=key)

    def hotkey(self, keys):
        self._record("hotkey", keys=list(keys))

    def clipboard_get(self):
        self._record("clipboard_get")
        return self._clipboard

    def clipboard_set(self, text):
        self._record("clipboard_set", text=text)
        self._clipboard = text

    def wait(self, seconds):
        self._record("wait", seconds=seconds)

    def open_url(self, url):
        self._record("open_url", url=url)

    def open_app(self, app):
        self._record("open_app", app=app)


def _windows_candidate_paths(app):
    """Known install locations on Windows.

    Chrome/Edge/VS Code are usually NOT on PATH, so shutil.which alone
    misses them (found live on Moulish's PC, 2026-12-24). Check the
    standard install folders from environment variables first.
    """
    env = os.environ
    pf = env.get("ProgramFiles") or r"C:\Program Files"
    pf86 = env.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    local = env.get("LOCALAPPDATA") or ""
    if not local and env.get("USERPROFILE"):
        # Some launch contexts (services, stripped env) lose LOCALAPPDATA;
        # per-user Chrome/VS Code installs live under it.
        local = os.path.join(env["USERPROFILE"], "AppData", "Local")
    system_root = env.get("SystemRoot") or env.get("WINDIR") or r"C:\Windows"
    vscode = [
        os.path.join(local, "Programs", "Microsoft VS Code", "Code.exe"),
        os.path.join(pf, "Microsoft VS Code", "Code.exe"),
        os.path.join(pf86, "Microsoft VS Code", "Code.exe"),
    ]
    table = {
        "chrome": [
            os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
        ],
        "edge": [
            os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(local, "Microsoft", "Edge", "Application", "msedge.exe"),
        ],
        "vscode": vscode,
        "code": list(vscode),
        "notepad": [os.path.join(system_root, "System32", "notepad.exe"),
                    os.path.join(system_root, "notepad.exe")],
        "calculator": [os.path.join(system_root, "System32", "calc.exe")],
        "paint": [os.path.join(system_root, "System32", "mspaint.exe"),
                  os.path.join(system_root, "mspaint.exe")],
        "explorer": [os.path.join(system_root, "explorer.exe")],
    }
    # A candidate built from an empty env var would be a relative path
    # like "Google\Chrome\...": never trust those.
    return [p for p in table.get(app, []) if p and os.path.isabs(p)]


# Executable basenames we accept from the Windows "App Paths" registry.
_APP_PATHS_EXE = {
    "chrome": "chrome.exe", "edge": "msedge.exe",
    "vscode": "code.exe", "code": "code.exe",
    "notepad": "notepad.exe", "calculator": "calc.exe",
    "paint": "mspaint.exe", "explorer": "explorer.exe",
}


def _windows_app_paths_registry(app):
    """Registered install path for an allowlisted exe, or None.

    Chrome/Edge/VS Code register themselves under
    HKLM/HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\App Paths,
    which finds non-standard install folders the fixed candidate list
    misses. The registered value is only trusted when its basename is
    exactly the allowlisted executable and the file exists.
    """
    exe = _APP_PATHS_EXE.get(app)
    if not exe:
        return None
    try:
        import winreg
    except ImportError:
        return None
    subkey = (r"Software\Microsoft\Windows\CurrentVersion\App Paths"
              + "\\" + exe)
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value, _kind = winreg.QueryValueEx(key, None)
        except OSError:
            continue
        path = os.path.expandvars(str(value or "").strip().strip('"'))
        if os.path.basename(path).lower() == exe and os.path.isfile(path):
            return path
    return None


def resolve_app_argv(app):
    """Allowlisted app -> argv list, or None if not installed here."""
    entry = APP_ALLOWLIST.get(app)
    if not entry:
        return None
    system = platform.system().lower()  # windows | linux | darwin
    if system == "darwin":
        if app in ("vscode", "code"):
            path = shutil.which("code")
            return [path] if path else None
        return ["open", "-a", _MAC_APP_NAMES[app]]
    if system == "windows":
        for path in _windows_candidate_paths(app):
            if os.path.isfile(path):
                return [path]
        registered = _windows_app_paths_registry(app)
        if registered:
            return [registered]
    for candidate in entry.get(system, []):
        path = shutil.which(candidate)
        if path:
            return [path]
    return None


# ---------------------------------------------------------------- launching
# Windows creation flags (numeric fallbacks so mocked-Windows tests on
# Linux, where subprocess lacks these constants, still exercise them).
_DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
_CREATE_NEW_PROCESS_GROUP = getattr(
    subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)


def _safe_cwd(exe):
    """Working directory for a launched app: its own folder if that
    exists, else the home folder, else None (inherit). Launching from
    the backend's cwd (a Downloads subfolder with spaces/parentheses,
    or a folder that was moved) is a classic silent-failure cause."""
    parent = os.path.dirname(os.path.abspath(exe)) if exe else ""
    if parent and os.path.isdir(parent):
        return parent
    home = os.path.expanduser("~")
    return home if home and os.path.isdir(home) else None


def _popen_detached(argv):
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "close_fds": True,
              "cwd": _safe_cwd(argv[0])}
    if platform.system().lower() == "windows":
        # Detach from the backend console/process group so closing the
        # ULTRON black windows (or Ctrl+C in them) cannot kill Chrome,
        # and Chrome cannot keep the backend's pipes open.
        kwargs["creationflags"] = (_DETACHED_PROCESS
                                   | _CREATE_NEW_PROCESS_GROUP)
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(argv, **kwargs)  # list args only, never a shell


def _verify_started(proc, app, timeout=0.8):
    """Poll briefly after Popen. Returns (ok, exit_code_or_None, reason).

    Still running after the grace period = started. Exit code 0 within
    the grace period = started too: Chrome/Edge/VS Code/Calculator hand
    off to an already-running process (or the UWP shell) and the stub
    exits 0. explorer.exe notoriously exits 1 even on success. Any
    other quick nonzero exit is a real failure worth reporting.
    """
    deadline = time.time() + max(0.0, timeout)
    while True:
        code = proc.poll()
        if code is not None:
            if code == 0 or (app == "explorer" and code == 1):
                return True, code, ""
            return False, code, f"it exited immediately with code {code}"
        if time.time() >= deadline:
            return True, None, ""
        time.sleep(0.05)


def launch_app(app, verify_timeout=0.8):
    """Launch an allowlisted app and verify it actually started.

    Fallback order: resolved executable (known install folders, App
    Paths registry, then shutil.which) via detached Popen; if that
    fails to start, os.startfile(exe) (Windows shell launch, which
    also handles .cmd shims). Raises OperatorUnavailable with an
    honest reason when nothing worked — never reports success for a
    process that died instantly. Returns a result dict for logging.
    """
    if app not in APP_ALLOWLIST:
        raise OperatorUnavailable(
            f"App '{app}' is not allowlisted. Allowed: {sorted(APP_ALLOWLIST)}.")
    argv = resolve_app_argv(app)
    if argv is None:
        raise OperatorUnavailable(
            f"App '{app}' was not found on this computer (checked the "
            "standard install folders and PATH).")
    exe = argv[0]
    failures = []
    try:
        proc = _popen_detached(argv)
    except OSError as e:
        failures.append(f"direct launch failed: {e}")
    else:
        ok, code, reason = _verify_started(proc, app, verify_timeout)
        if ok:
            return {"ok": True, "app": app, "method": "popen", "exe": exe,
                    "pid": getattr(proc, "pid", None), "exit_code": code}
        failures.append(reason)
    # Shell fallback (Windows only; os.startfile does not exist elsewhere).
    startfile = getattr(os, "startfile", None)
    if startfile is not None and (
            os.path.isabs(exe) or re.match(r"^[A-Za-z]:[\\/]", exe or "")):
        try:
            startfile(exe)
            return {"ok": True, "app": app, "method": "startfile",
                    "exe": exe, "pid": None, "exit_code": None}
        except OSError as e:
            failures.append(f"shell launch failed: {e}")
    raise OperatorUnavailable(
        f"'{app}' was found at {exe} but Windows would not start it "
        f"({'; '.join(failures)}).")


def launch_url(url, verify_timeout=0.8):
    """Open an http/https URL in the default browser, with fallbacks:
    webbrowser.open, then os.startfile(url), then the Explorer shell
    (``explorer.exe <url>``). Raises OperatorUnavailable if all fail."""
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise OperatorUnavailable("Only http/https websites can be opened.")
    failures = []
    try:
        if webbrowser.open(url):
            return {"ok": True, "url": url, "method": "webbrowser"}
        failures.append("no default browser responded")
    except Exception as e:  # webbrowser can raise on broken registrations
        failures.append(f"default browser failed: {e}")
    startfile = getattr(os, "startfile", None)
    if startfile is not None:
        try:
            startfile(url)
            return {"ok": True, "url": url, "method": "startfile"}
        except OSError as e:
            failures.append(f"shell launch failed: {e}")
    if platform.system().lower() == "windows":
        explorer = resolve_app_argv("explorer") or ["explorer.exe"]
        try:
            proc = _popen_detached([explorer[0], url])
            ok, _code, reason = _verify_started(proc, "explorer",
                                                verify_timeout)
            if ok:
                return {"ok": True, "url": url, "method": "explorer"}
            failures.append(f"explorer shell: {reason}")
        except OSError as e:
            failures.append(f"explorer shell failed: {e}")
    raise OperatorUnavailable(
        "No web browser could be opened for that website "
        f"({'; '.join(failures)}).")


# ---------------------------------------------------------------- driver registry
_driver = None            # injected driver (tests) or cached real/mock driver
_driver_reason = ""
_driver_lock = threading.Lock()


def set_driver(driver):
    """Inject a driver (tests). Pass None to reset to auto-detection."""
    global _driver, _driver_reason
    with _driver_lock:
        _driver = driver
        _driver_reason = ""


def mock_enabled() -> bool:
    return (os.environ.get("ULTRON_OPERATOR_MOCK") or "").strip() == "1"


def get_driver():
    """Return (driver_or_None, reason). Never raises."""
    global _driver, _driver_reason
    with _driver_lock:
        if _driver is not None:
            return _driver, _driver_reason
        if mock_enabled():
            _driver = MockDriver()
            _driver_reason = "Mock operator (ULTRON_OPERATOR_MOCK=1): synthetic screen, no real control."
            return _driver, _driver_reason
        try:
            _driver = RealDriver()
            _driver_reason = "Real desktop control via pyautogui (failsafe on)."
        except Exception as e:
            _driver_reason = (f"Operator unavailable on this machine: {e}. "
                              "On Windows, install requirements.txt in the backend venv "
                              "and run the backend in your logged-in desktop session.")
            return None, _driver_reason
        return _driver, _driver_reason


def availability():
    driver, reason = get_driver()
    screen = None
    if driver is not None:
        try:
            w, h = driver.screen_size()
            screen = {"width": w, "height": h}
        except Exception as e:
            return {"available": False, "reason": f"Screen size unavailable: {e}",
                    "mock": bool(getattr(driver, "mock", False)), "screen": None,
                    "failsafe": True}
    return {"available": driver is not None, "reason": reason,
            "mock": bool(getattr(driver, "mock", False)) if driver else False,
            "screen": screen, "failsafe": True}


# ---------------------------------------------------------------- validation
def _require_params_dict(params):
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise ValueError("params must be an object.")
    return params


def _coord(params, name, screen, axis):
    if name not in params or params[name] is None:
        raise ValueError(f"Missing required param '{name}'.")
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Param '{name}' must be a number, got {value!r}.")
    value = int(round(value))
    if value < 0:
        raise ValueError(f"Param '{name}' must be >= 0, got {value}.")
    if screen:
        limit = screen[0] if axis == "x" else screen[1]
        if value >= limit:
            raise ValueError(
                f"Param '{name}'={value} is outside the screen ({axis} max {limit - 1}).")
    return value


def _text_param(params, name, max_len, required=True):
    value = params.get(name)
    if value is None:
        if required:
            raise ValueError(f"Missing required param '{name}'.")
        return ""
    if not isinstance(value, str):
        raise ValueError(f"Param '{name}' must be a string.")
    if len(value) > max_len:
        raise ValueError(f"Param '{name}' is too long ({len(value)} chars, max {max_len}).")
    return value


def _key_param(value, name="key"):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Param '{name}' must be a key name string.")
    key = value.strip().lower()
    if key not in ALLOWED_KEYS:
        raise ValueError(f"Key '{value}' is not in the allowed key list.")
    return key


def validate_action(action, params, screen=None):
    """Validate + normalise params. Raises ValueError with a clear message."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown action '{action}'. Allowed: {sorted(ACTIONS)}.")
    p = _require_params_dict(params)
    out = {}
    if action in ("screenshot", "screen_size", "clipboard_get"):
        pass
    elif action in ("mouse_move", "double_click", "right_click"):
        out["x"] = _coord(p, "x", screen, "x")
        out["y"] = _coord(p, "y", screen, "y")
    elif action == "click":
        out["x"] = _coord(p, "x", screen, "x")
        out["y"] = _coord(p, "y", screen, "y")
        button = str(p.get("button") or "left").lower()
        if button not in ("left", "right", "middle"):
            raise ValueError("Param 'button' must be left, right or middle.")
        out["button"] = button
        clicks = p.get("clicks", 1)
        if isinstance(clicks, bool) or not isinstance(clicks, (int, float)) \
                or not (1 <= int(clicks) <= 3):
            raise ValueError("Param 'clicks' must be 1, 2 or 3.")
        out["clicks"] = int(clicks)
    elif action == "drag":
        out["x1"] = _coord(p, "x1", screen, "x")
        out["y1"] = _coord(p, "y1", screen, "y")
        out["x2"] = _coord(p, "x2", screen, "x")
        out["y2"] = _coord(p, "y2", screen, "y")
        duration = p.get("duration", 0.5)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) \
                or not (0 <= float(duration) <= 5):
            raise ValueError("Param 'duration' must be between 0 and 5 seconds.")
        out["duration"] = float(duration)
    elif action == "scroll":
        amount = p.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)):
            raise ValueError("Param 'amount' must be a number (positive=up, negative=down).")
        if not (-5000 <= int(amount) <= 5000) or int(amount) == 0:
            raise ValueError("Param 'amount' must be between -5000 and 5000, not 0.")
        out["amount"] = int(amount)
        if p.get("x") is not None:
            out["x"] = _coord(p, "x", screen, "x")
        if p.get("y") is not None:
            out["y"] = _coord(p, "y", screen, "y")
    elif action == "type_text":
        out["text"] = _text_param(p, "text", 2000)
        if not out["text"]:
            raise ValueError("Param 'text' must not be empty.")
    elif action == "press_key":
        out["key"] = _key_param(p.get("key"))
    elif action == "hotkey":
        keys = p.get("keys")
        if not isinstance(keys, list) or not (1 <= len(keys) <= 4):
            raise ValueError("Param 'keys' must be a list of 1 to 4 key names.")
        out["keys"] = [_key_param(k, "keys") for k in keys]
    elif action == "open_url":
        url = _text_param(p, "url", 2000).strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Param 'url' must be a full http:// or https:// URL.")
        out["url"] = url
    elif action == "open_app":
        app = _text_param(p, "app", 50).strip().lower()
        if app not in APP_ALLOWLIST:
            raise ValueError(
                f"App '{app}' is not allowlisted. Allowed: {sorted(APP_ALLOWLIST)}.")
        out["app"] = app
    elif action == "wait":
        seconds = p.get("seconds")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
            raise ValueError("Param 'seconds' must be a number.")
        if not (0 <= float(seconds) <= 30):
            raise ValueError("Param 'seconds' must be between 0 and 30.")
        out["seconds"] = float(seconds)
    elif action == "clipboard_set":
        out["text"] = _text_param(p, "text", 5000)
    return out


# ---------------------------------------------------------------- safety classification
_RISKY_TEXT = re.compile(
    r"\b(delete|format|shutdown|restart|purchase|buy|pay|password|secret|"
    r"uninstall|erase|wipe)\b", re.I)
_SEND_TEXT = re.compile(r"\b(send|submit)\b", re.I)
_RISKY_URL = re.compile(r"(checkout|payment|pay|billing|login|sign[-_ ]?in|password)", re.I)
_RISKY_THOUGHT = re.compile(
    r"\b(delete|remove|send|submit|buy|purchase|pay|shutdown|format|uninstall|"
    r"password|sign in|log in|login)\b", re.I)
_THOUGHT_GATED = {"click", "double_click", "right_click", "drag", "type_text",
                  "press_key", "hotkey", "open_url", "open_app", "clipboard_set"}


def classify_action(action, params, thought=""):
    """Return {risk: safe|risky, reason}. Read-only actions are always safe."""
    p = params or {}
    if action in READONLY_ACTIONS:
        return {"risk": "safe", "reason": "Read-only action."}
    if action == "press_key" and str(p.get("key", "")).lower() == "delete":
        return {"risk": "risky", "reason": "Delete key can remove content."}
    if action == "hotkey":
        keys = [str(k).lower() for k in p.get("keys", [])]
        if "delete" in keys:
            return {"risk": "risky", "reason": "Hotkey includes Delete."}
        if "alt" in keys and "f4" in keys:
            return {"risk": "risky", "reason": "Alt+F4 closes the current app/window."}
    if action in ("type_text", "clipboard_set"):
        text = str(p.get("text", ""))
        m = _RISKY_TEXT.search(text)
        if m:
            return {"risk": "risky",
                    "reason": f"Text contains sensitive/destructive word '{m.group(1)}'."}
        m = _SEND_TEXT.search(text)
        if m:
            return {"risk": "risky", "reason": f"Text contains '{m.group(1)}'."}
    if action == "open_url" and _RISKY_URL.search(str(p.get("url", ""))):
        return {"risk": "risky",
                "reason": "URL looks like a login/payment/checkout page."}
    if action in _THOUGHT_GATED and thought:
        m = _RISKY_THOUGHT.search(thought)
        if m:
            return {"risk": "risky",
                    "reason": f"Planned step mentions '{m.group(1)}'."}
    return {"risk": "safe", "reason": "No risky pattern detected."}


# ---------------------------------------------------------------- screenshot encoding
def encode_screenshot(image, max_width=None, fmt="jpeg"):
    """PIL image -> {image_base64, format, width, height, original_*, scale}."""
    max_width = max_width or screenshot_width()
    orig_w, orig_h = image.size
    img = image
    if orig_w > max_width:
        new_h = max(1, round(orig_h * max_width / orig_w))
        img = image.resize((max_width, new_h))
    fmt = (fmt or "jpeg").lower().replace("jpg", "jpeg")
    buf = io.BytesIO()
    if fmt == "png":
        img.save(buf, format="PNG")
    else:
        img.convert("RGB").save(buf, format="JPEG", quality=80)
        fmt = "jpeg"
    return {"image_base64": base64.b64encode(buf.getvalue()).decode("ascii"),
            "format": fmt, "width": img.size[0], "height": img.size[1],
            "original_width": orig_w, "original_height": orig_h,
            "scale": img.size[0] / orig_w if orig_w else 1.0}


def take_screenshot(max_width=None, fmt="jpeg", driver=None):
    driver = driver or get_driver()[0]
    if driver is None:
        raise OperatorUnavailable(availability()["reason"])
    return encode_screenshot(driver.screenshot_image(), max_width=max_width, fmt=fmt)


# ---------------------------------------------------------------- execution + logging
def safe_params_for_log(action, params):
    """Params safe to persist: secrets redacted, clipboard kept as length only."""
    p = dict(params or {})
    if action in ("clipboard_set", "clipboard_get") and "text" in p:
        p["text"] = f"<{len(str(p['text']))} chars, not stored>"
    return redact(json.dumps(p, default=str))[:2000]


def log_action(db, action, params, risk, status, result=""):
    """Persist an OperatorActionLog row. Never raises into the caller."""
    if db is None:
        return None
    try:
        from ..models import OperatorActionLog

        if action in ("clipboard_get", "clipboard_set"):
            result = "clipboard content not stored (length only in params/result summary)"
        row = OperatorActionLog(action=action,
                                params_json=safe_params_for_log(action, params),
                                risk=risk, status=status,
                                result=redact(str(result))[:2000])
        db.add(row)
        db.commit()
        db.refresh(row)
        return row
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return None


def execute_action(action, params=None, driver=None):
    """Validate + execute one action. Returns a JSON-able result dict.

    Raises ValueError (bad params), OperatorUnavailable, EmergencyStopped.
    """
    driver = driver or get_driver()[0]
    if emergency_stopped() and action not in ("screenshot", "screen_size"):
        raise EmergencyStopped("Emergency stop is engaged. Reset it to continue.")
    screen = None
    if driver is not None:
        try:
            screen = driver.screen_size()
        except Exception:
            screen = None
    p = validate_action(action, params, screen=screen)
    if driver is None:
        raise OperatorUnavailable(availability()["reason"])

    if action == "screenshot":
        shot = take_screenshot(driver=driver)
        return {"ok": True, "action": action, **shot}
    if action == "screen_size":
        w, h = driver.screen_size()
        return {"ok": True, "action": action, "width": w, "height": h,
                "mock": bool(getattr(driver, "mock", False))}
    if action == "mouse_move":
        driver.mouse_move(p["x"], p["y"])
    elif action == "click":
        driver.click(p["x"], p["y"], button=p["button"], clicks=p["clicks"])
    elif action == "double_click":
        driver.click(p["x"], p["y"], button="left", clicks=2)
    elif action == "right_click":
        driver.click(p["x"], p["y"], button="right", clicks=1)
    elif action == "drag":
        driver.drag(p["x1"], p["y1"], p["x2"], p["y2"], duration=p["duration"])
    elif action == "scroll":
        driver.scroll(p["amount"], x=p.get("x"), y=p.get("y"))
    elif action == "type_text":
        driver.type_text(p["text"])
    elif action == "press_key":
        driver.press_key(p["key"])
    elif action == "hotkey":
        driver.hotkey(p["keys"])
    elif action == "open_url":
        driver.open_url(p["url"])
    elif action == "open_app":
        driver.open_app(p["app"])
    elif action == "wait":
        if getattr(driver, "mock", False):
            if hasattr(driver, "wait"):
                driver.wait(p["seconds"])  # recorded, no real sleeping
        else:
            time.sleep(p["seconds"])
    elif action == "clipboard_get":
        text = driver.clipboard_get()
        return {"ok": True, "action": action, "text": text,
                "length": len(text or "")}
    elif action == "clipboard_set":
        driver.clipboard_set(p["text"])
        return {"ok": True, "action": action, "length": len(p["text"])}
    return {"ok": True, "action": action, "params": p,
            "mock": bool(getattr(driver, "mock", False))}


# ---------------------------------------------------------------- v0.6.0 helpers
def mouse_position(driver=None):
    """Current pointer position (x, y). Mock driver reports centre."""
    driver = driver or get_driver()[0]
    if driver is None:
        raise OperatorUnavailable(availability()["reason"])
    if hasattr(driver, "mouse_position"):
        return driver.mouse_position()
    pg = getattr(driver, "_pg", None)
    if pg is not None:
        pos = pg.position()
        return int(pos.x), int(pos.y)
    w, h = driver.screen_size()
    return w // 2, h // 2


_FOLDER_NAMES = {"downloads": "Downloads", "documents": "Documents",
                 "desktop": "Desktop"}


def open_folder(folder, home=None, opener=None, system=None):
    """Open ~/Downloads|Documents|Desktop in the file manager.

    Fixed allowlist of folder names only; no shell, no user paths.
    """
    name = _FOLDER_NAMES.get(str(folder or "").lower())
    if not name:
        raise OperatorUnavailable(
            f"Folder '{folder}' is not one I open directly, Sir "
            "(downloads, documents, desktop).")
    path = os.path.join(home or os.path.expanduser("~"), name)
    if opener is not None:
        opener(path)
        return {"ok": True, "folder": folder, "path": path}
    system = (system or platform.system()).lower()
    startfile = getattr(os, "startfile", None)
    if system == "windows" and startfile is not None:
        try:
            startfile(path)
            return {"ok": True, "folder": folder, "path": path}
        except OSError as e:
            raise OperatorUnavailable(
                f"Windows would not open {path}, Sir: {e}")
    argv = ["open", path] if system == "darwin" else ["xdg-open", path]
    try:
        proc = _popen_detached(argv)
    except OSError as e:
        raise OperatorUnavailable(f"Could not open {path}, Sir: {e}")
    ok, _code, reason = _verify_started(proc, "explorer")
    if not ok:
        raise OperatorUnavailable(f"Could not open {path}, Sir: {reason}")
    return {"ok": True, "folder": folder, "path": path}


def screenshot_to_clipboard(driver=None):
    """Copy a screenshot image to the clipboard, if supported.

    Windows: via pywin32 (win32clipboard) when installed. Mock driver
    records the call. Anything else raises OperatorUnavailable so the
    chat layer can answer honestly instead of pretending.
    """
    driver = driver or get_driver()[0]
    if driver is None:
        raise OperatorUnavailable(availability()["reason"])
    if getattr(driver, "mock", False):
        driver._record("screenshot_to_clipboard")
        return {"ok": True, "mock": True}
    if platform.system().lower() == "windows":
        try:
            import win32clipboard
        except ImportError:
            raise OperatorUnavailable(
                "Screenshot-to-clipboard needs pywin32 on this PC, Sir, "
                "which is not installed. Press Win+Shift+S to snip, or "
                "use the Operator screenshot button.")
        image = driver.screenshot_image()
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="BMP")
        dib = buf.getvalue()[14:]  # strip BMP file header -> CF_DIB
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32clipboard.CF_DIB, dib)
        finally:
            win32clipboard.CloseClipboard()
        return {"ok": True, "mock": False}
    raise OperatorUnavailable(
        "Screenshot-to-clipboard is only supported on Windows with "
        "pywin32, Sir.")
