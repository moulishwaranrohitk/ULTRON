#!/usr/bin/env python3
"""ULTRON desktop app window — ULTRON as an app on Sir's laptop, not a
browser tab.

Primary: a native window via pywebview (WebView2 on Windows), loading the
HUD served by the backend itself at http://127.0.0.1:8000/ (the backend
serves frontend/dist since v0.5.0, so no Vite/frontend window is needed
in app mode).

Fallbacks, automatic and in order, so a pywebview/pythonnet problem can
never leave Sir without ULTRON:
  1. pywebview native window
  2. Edge/Chrome "--app" window (app-like, no tabs/address bar)
  3. Default browser tab, with a clear message

pywebview lives in app/requirements-app.txt, installed only by
start-ultron-app.bat — never in backend requirements, so it can never
break the backend install. Closing this window leaves the pet + backend
running; wake phrases and pet commands keep working.

Usage:
    python app/ultron_app.py [--url http://127.0.0.1:8000/] [--check]
Importing this module opens nothing; UI starts only from main().
"""
import argparse
import errno
import ntpath
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
DEFAULT_URL = os.environ.get("ULTRON_APP_URL", "http://127.0.0.1:8000/")
HEALTH_URL = "http://127.0.0.1:8000/api/health"
ICON_PATH = APP_DIR / "ultron.ico"
LOG_PATH = ROOT_DIR / "logs" / "app.log"
PID_PATH = ROOT_DIR / "logs" / "app.pid"
LOCK_PATH = ROOT_DIR / "logs" / "app.lock"
WINDOW_TITLE = "ULTRON"
WINDOW_SIZE = (1280, 820)


def log(message):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


# --------------------------------------------------------------------------
# Pure logic (unit-tested headlessly)
# --------------------------------------------------------------------------
def browser_candidates(env=None, system=None):
    """Edge/Chrome executable paths to try for --app mode, best first."""
    env = os.environ if env is None else env
    system = (system or platform.system()).lower()
    paths = []
    if system == "windows":
        # ntpath explicitly: correct on Windows and unit-testable anywhere.
        pf = env.get("ProgramFiles", r"C:\Program Files")
        pf86 = env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = env.get("LOCALAPPDATA", "")
        paths += [
            ntpath.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
            ntpath.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            ntpath.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            ntpath.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            ntpath.join(local, "Google", "Chrome", "Application", "chrome.exe"),
        ]
        return [p for p in paths if p and ntpath.isabs(p)]
    return [p for p in paths if p and os.path.isabs(p)]


def find_browser_app(env=None, system=None, which=None, exists=None):
    """First usable Edge/Chrome executable, or None."""
    which = which or shutil.which
    exists = exists or os.path.isfile
    for path in browser_candidates(env=env, system=system):
        if exists(path):
            return path
    for name in ("msedge", "msedge.exe", "chrome", "chrome.exe",
                 "google-chrome", "chromium", "chromium-browser"):
        found = which(name)
        if found:
            return found
    return None


def browser_app_argv(exe, url):
    return [exe, f"--app={url}",
            f"--window-size={WINDOW_SIZE[0]},{WINDOW_SIZE[1]}"]


def choose_launch_mode(webview_available, browser_exe):
    if webview_available:
        return "pywebview"
    if browser_exe:
        return "browser-app"
    return "browser"


def webview_available(importer=None):
    try:
        if importer is not None:
            importer()
        else:
            import webview  # noqa: F401
        return True
    except Exception:
        return False


def wait_for_backend(health_url=HEALTH_URL, timeout=60, opener=None,
                     sleep=time.sleep, clock=time.monotonic):
    """Poll backend health until OK or timeout. Returns True/False."""
    opener = opener or urllib.request.urlopen
    deadline = clock() + timeout
    while True:
        try:
            with opener(health_url, timeout=3) as resp:
                if getattr(resp, "status", 200) == 200:
                    return True
        except Exception:
            pass
        if clock() >= deadline:
            return False
        sleep(1)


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
    except OSError:
        return False


# Held open for the whole life of the app window: the OS releases the
# lock automatically if this process dies, so a stale lock file can
# never block ULTRON forever (unlike a bare pid file, whose number
# Windows may recycle for an unrelated program).
_lock_handle = None
_lock_path = None


def _try_lock_file(handle):
    """Exclusive non-blocking lock. True = locked, False = another
    ULTRON app holds it. Raises OSError for real lock trouble."""
    handle.seek(0)
    if platform.system() == "Windows":
        import msvcrt
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError as e:
            if e.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                return False
            raise
    import fcntl
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as e:
        if e.errno in (errno.EACCES, errno.EAGAIN):
            return False
        raise


def _unlock_file(handle):
    try:
        handle.seek(0)
        if platform.system() == "Windows":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass


def acquire_single_instance(pid_path=PID_PATH, lock_path=None):
    """True if this process is the one ULTRON app window.

    Primary guard is an OS file lock on logs/app.lock held until
    release_single_instance()/process exit; logs/app.pid is still
    written for stop-ultron.bat and diagnose. If locking itself is
    unavailable, falls back to the old pid-alive check. Never blocks
    ULTRON on lock-file trouble other than real contention.
    """
    global _lock_handle, _lock_path
    lock_path = Path(lock_path) if lock_path else \
        pid_path.with_suffix(".lock")
    if _lock_handle is not None and _lock_path == lock_path:
        return True  # already held by this process
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "a+b")
    except Exception:
        handle = None
    if handle is not None:
        try:
            locked = _try_lock_file(handle)
        except Exception:
            locked = None  # locking unavailable: pid fallback below
        if locked is False:
            handle.close()
            return False
        if locked:
            try:
                handle.seek(0)
                handle.truncate()
                handle.write(str(os.getpid()).encode("ascii"))
                handle.flush()
            except Exception:
                pass
            _lock_handle = handle
            _lock_path = lock_path
            try:
                pid_path.write_text(str(os.getpid()))
            except Exception:
                pass
            return True
        handle.close()
    # Fallback: pid file + liveness (pre-lock behaviour).
    try:
        if pid_path.exists():
            old = int(pid_path.read_text().strip() or 0)
            if old != os.getpid() and pid_alive(old):
                return False
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(os.getpid()))
        return True
    except Exception:
        return True


def release_single_instance(pid_path=PID_PATH):
    global _lock_handle, _lock_path
    if _lock_handle is not None:
        _unlock_file(_lock_handle)
        try:
            _lock_handle.close()
        except Exception:
            pass
        _lock_handle = None
        _lock_path = None
    try:
        if pid_path.exists() and \
                int(pid_path.read_text().strip() or 0) == os.getpid():
            pid_path.unlink()
    except Exception:
        pass
    # app.lock is deliberately left behind: deleting it while another
    # launch is opening it would break the lock. An unlocked leftover
    # lock file is harmless.


def find_app_window(title=WINDOW_TITLE):
    """HWND of the existing ULTRON window on Windows, else None.

    Exact title match: the pywebview window is titled ULTRON and the
    Edge/Chrome --app window takes the page title, also ULTRON. A
    normal browser tab's window title has a browser suffix, so it
    does not match.
    """
    if platform.system() != "Windows":
        return None
    try:
        import ctypes
        hwnd = ctypes.windll.user32.FindWindowW(None, title)
        return hwnd or None
    except Exception:
        return None


def focus_existing_window(title=WINDOW_TITLE):
    """Bring the already-open ULTRON window to front. Best effort:
    Windows may refuse foreground steal and only flash the taskbar."""
    hwnd = find_app_window(title)
    if not hwnd:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE (un-minimize)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def wait_for_app_window_close(find=find_app_window, sleep=time.sleep,
                              clock=time.monotonic, appear_timeout=15,
                              poll_seconds=2):
    """Hold the single-instance guard while an Edge/Chrome --app
    window is open.

    The browser fallback returns immediately after spawning Edge, so
    without this a second shortcut click would open a duplicate
    window. Waits up to appear_timeout for the window to show, then
    until it closes. If it never appears (plain browser tab), returns
    after the grace period. Returns True if a window was seen.
    """
    deadline = clock() + appear_timeout
    while not find():
        if clock() >= deadline:
            return False
        sleep(0.5)
    while find():
        sleep(poll_seconds)
    return True


# --------------------------------------------------------------------------
# Launchers
# --------------------------------------------------------------------------
def open_pywebview(url):
    import webview
    webview.create_window(WINDOW_TITLE, url,
                          width=WINDOW_SIZE[0], height=WINDOW_SIZE[1],
                          min_size=(900, 600))
    kwargs = {}
    if platform.system() == "Windows" and ICON_PATH.is_file():
        kwargs["icon"] = str(ICON_PATH)
    try:
        webview.start(**kwargs)
    except TypeError:
        webview.start()  # older pywebview without icon kwarg


def open_browser_app(exe, url):
    argv = browser_app_argv(exe, url)
    kwargs = {"cwd": str(ROOT_DIR)}
    if platform.system() == "Windows":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(argv, **kwargs)  # list args only, never a shell


def open_app(url=DEFAULT_URL):
    """Open ULTRON as an app window with automatic fallbacks.

    Returns the mode actually used: 'pywebview' | 'browser-app' | 'browser'.
    """
    browser_exe = find_browser_app()
    mode = choose_launch_mode(webview_available(), browser_exe)
    if mode == "pywebview":
        try:
            log("Opening ULTRON app window (pywebview).")
            open_pywebview(url)
            return "pywebview"
        except Exception as e:
            log(f"pywebview window failed ({type(e).__name__}: {e}); "
                "falling back to Edge/Chrome app window.")
            mode = choose_launch_mode(False, browser_exe)
    if mode == "browser-app":
        try:
            log(f"Opening ULTRON app window via {browser_exe} --app.")
            open_browser_app(browser_exe, url)
            return "browser-app"
        except Exception as e:
            log(f"Browser app window failed ({type(e).__name__}: {e}); "
                "falling back to the default browser.")
    log("Opening ULTRON in the default browser (last-resort fallback). "
        "Install app requirements or Edge for a real app window.")
    webbrowser.open(url)
    return "browser"


def _message_box(text):
    """Best-effort visible message when launched without a console."""
    if platform.system() == "Windows":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, "ULTRON", 0x40)
            return
        except Exception:
            pass
    print(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description="ULTRON desktop app window")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--check", action="store_true",
                        help="print launch mode and exit (no window)")
    parser.add_argument("--no-wait", action="store_true",
                        help="do not wait for the backend health check")
    args = parser.parse_args(argv)

    if args.check:
        exe = find_browser_app()
        mode = choose_launch_mode(webview_available(), exe)
        print(f"ULTRON app check: mode={mode} browser={exe or 'none'} "
              f"url={args.url} icon={'yes' if ICON_PATH.is_file() else 'no'}")
        return 0

    if not acquire_single_instance():
        focused = focus_existing_window()
        log("ULTRON app window is already open; not opening a second one"
            + (" (brought it to front)." if focused else "."))
        return 0
    try:
        if not args.no_wait and not wait_for_backend(timeout=60):
            msg = ("ULTRON backend is not answering, Sir.\n\n"
                   "Double-click start-ultron-app.bat in the ULTRON folder "
                   "— it starts the backend, the pet, and this app window.")
            log(msg.replace("\n", " "))
            _message_box(msg)
            return 2
        mode = open_app(args.url)
        log(f"ULTRON app window opened via {mode}. Closing it leaves the "
            "pet and backend running.")
        if mode != "pywebview" and platform.system() == "Windows":
            # Edge/Chrome --app (or browser) returns at once; stay
            # alive invisibly holding the single-instance lock until
            # that window closes, so a second click focuses it
            # instead of opening a duplicate. pywebview already
            # blocked until its window closed.
            wait_for_app_window_close()
        return 0
    finally:
        release_single_instance()


if __name__ == "__main__":
    raise SystemExit(main())
