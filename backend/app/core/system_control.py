"""Instant system controls (ULTRON v0.6.0): volume, media keys,
brightness, lock, weather.

Original implementation. Windows volume/media use ctypes
keybd_event with virtual-key codes (the same keys a keyboard's media
row sends); brightness uses a fixed WMI PowerShell snippet with a
validated integer percent (no user input in the command); lock uses
LockWorkStation and is only called after Sir confirms in chat.
Every function takes injectable seams so tests never touch the real
machine, and every failure raises SystemControlError with an honest
message instead of pretending.
"""
import platform
import subprocess
from urllib.parse import quote

import httpx

# Virtual-key codes (winuser.h)
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT = 0xB0
VK_MEDIA_PREV = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_KEYUP = 0x0002


class SystemControlError(Exception):
    pass


def _is_windows(system=None):
    return (system or platform.system()).lower() == "windows"


def press_virtual_key(vk, system=None, sender=None):
    """Send one media/volume virtual key. Injectable ``sender(vk)``."""
    if sender is not None:
        sender(vk)
        return
    if not _is_windows(system):
        raise SystemControlError(
            "Volume/media keys work on Sir's Windows PC; this machine "
            "is not Windows, Sir.")
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)
    except Exception as e:
        raise SystemControlError(f"Windows refused the media key, Sir: {e}")


def volume_up(steps=2, **kw):
    for _ in range(max(1, steps)):
        press_virtual_key(VK_VOLUME_UP, **kw)
    return "Volume up, Sir."


def volume_down(steps=2, **kw):
    for _ in range(max(1, steps)):
        press_virtual_key(VK_VOLUME_DOWN, **kw)
    return "Volume down, Sir."


def volume_mute(**kw):
    press_virtual_key(VK_VOLUME_MUTE, **kw)
    return "Mute toggled, Sir."


def volume_set(percent, **kw):
    """Approximate absolute volume: drive to zero with Volume-Down
    keys (each press is ~2% on Windows), then step up to the target.
    Disclosed as approximate in the reply; exact master-volume COM
    control is not claimed."""
    percent = max(0, min(100, int(percent)))
    for _ in range(50):
        press_virtual_key(VK_VOLUME_DOWN, **kw)
    for _ in range(round(percent / 2)):
        press_virtual_key(VK_VOLUME_UP, **kw)
    return f"Volume set to about {percent}%, Sir."


def media_play_pause(**kw):
    press_virtual_key(VK_MEDIA_PLAY_PAUSE, **kw)
    return "Play/pause pressed, Sir."


def media_next(**kw):
    press_virtual_key(VK_MEDIA_NEXT, **kw)
    return "Next track, Sir."


def media_previous(**kw):
    press_virtual_key(VK_MEDIA_PREV, **kw)
    return "Previous track, Sir."


# ---------------------------------------------------------------- brightness
def _default_runner(argv):
    proc = subprocess.run(argv, capture_output=True, text=True,
                          timeout=20)
    return proc.returncode, (proc.stdout or ""), (proc.stderr or "")


def brightness_set(percent, system=None, runner=None):
    """Set laptop-panel brightness via WMI. Best effort: external
    monitors usually do not support WmiSetBrightness, and that
    failure is reported honestly."""
    percent = max(0, min(100, int(percent)))
    if runner is None and not _is_windows(system):
        raise SystemControlError(
            "Brightness control works on Sir's Windows laptop; this "
            "machine is not Windows, Sir.")
    runner = runner or _default_runner
    # Fixed script; the only interpolated value is a validated int.
    script = (
        "$m = Get-CimInstance -Namespace root/WMI "
        "-ClassName WmiMonitorBrightnessMethods; "
        "if ($null -eq $m) { exit 3 }; "
        f"$m | Invoke-CimMethod -MethodName WmiSetBrightness "
        f"-Arguments @{{Timeout=1; Brightness={percent}}}")
    try:
        rc, _out, err = runner(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-Command", script])
    except Exception as e:
        raise SystemControlError(f"Brightness change failed, Sir: {e}")
    if rc != 0:
        raise SystemControlError(
            "This display does not accept brightness control from "
            "Windows WMI, Sir (common with external monitors). Use "
            "the monitor buttons or Windows Settings > Display.")
    return f"Brightness set to {percent}%, Sir."


def brightness_step(direction, system=None, runner=None):
    """Up/down by 10%: read current WMI brightness, then set."""
    if runner is None and not _is_windows(system):
        raise SystemControlError(
            "Brightness control works on Sir's Windows laptop; this "
            "machine is not Windows, Sir.")
    runner = runner or _default_runner
    script = ("(Get-CimInstance -Namespace root/WMI "
              "-ClassName WmiMonitorBrightness).CurrentBrightness")
    try:
        rc, out, _err = runner(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-Command", script])
        current = int(str(out).strip().splitlines()[0])
    except Exception:
        raise SystemControlError(
            "I could not read this display's brightness, Sir "
            "(WMI brightness is usually laptop-panel only). "
            "Say 'brightness 60' to set it directly, or use "
            "Windows Settings > Display.")
    if rc != 0:
        raise SystemControlError(
            "I could not read this display's brightness, Sir.")
    target = max(0, min(100, current + (10 if direction > 0 else -10)))
    return brightness_set(target, system=system, runner=runner)


# ---------------------------------------------------------------- lock
def lock_pc(system=None, locker=None):
    """Lock the Windows session. Chat layer requires confirmation
    before this is ever called."""
    if locker is not None:
        locker()
        return "PC locked, Sir."
    if not _is_windows(system):
        raise SystemControlError(
            "Locking works on Sir's Windows PC; this machine is not "
            "Windows, Sir.")
    try:
        import ctypes

        if not ctypes.windll.user32.LockWorkStation():
            raise SystemControlError("Windows refused to lock, Sir.")
    except SystemControlError:
        raise
    except Exception as e:
        raise SystemControlError(f"Lock failed, Sir: {e}")
    return "PC locked, Sir."


# ---------------------------------------------------------------- weather
def fetch_weather(city, client_factory=None, timeout=8.0):
    """Today's weather from wttr.in (free, no key). Returns a dict;
    raises SystemControlError with an honest offline message."""
    city = " ".join(str(city or "").strip().split())
    if not city:
        raise SystemControlError("No city given for weather, Sir.")
    url = f"https://wttr.in/{quote(city)}?format=j1"
    try:
        if client_factory is not None:
            client = client_factory(timeout)
        else:
            client = httpx.Client(timeout=timeout,
                                  headers={"User-Agent": "ULTRON/0.6"})
        with client:
            response = client.get(url)
            response.raise_for_status()
            data = response.json()
    except Exception as e:
        raise SystemControlError(
            f"I could not fetch weather for {city}, Sir — the PC may "
            f"be offline ({e}).")
    try:
        current = data["current_condition"][0]
        area = (data.get("nearest_area") or [{}])[0]
        area_name = (area.get("areaName") or [{}])[0].get("value") or city
        desc = (current.get("weatherDesc") or [{}])[0].get("value", "")
        today = (data.get("weather") or [{}])[0]
        return {"city": area_name, "temp_c": current.get("temp_C"),
                "feels_like_c": current.get("FeelsLikeC"),
                "description": desc,
                "humidity": current.get("humidity"),
                "min_c": today.get("mintempC"),
                "max_c": today.get("maxtempC"),
                "source": "wttr.in"}
    except (KeyError, IndexError, TypeError, AttributeError):
        raise SystemControlError(
            f"Weather service returned unexpected data for {city}, Sir.")


def weather_reply(weather, lang="en"):
    w = weather
    base = (f"{w['city']}: {w['description']}, {w['temp_c']}°C "
            f"(feels {w['feels_like_c']}°C), humidity {w['humidity']}%, "
            f"today {w['min_c']}–{w['max_c']}°C")
    if lang == "tanglish":
        return f"Sir, innai weather — {base}. (Source: {w['source']})"
    if lang == "ta":
        return f"Sir, இன்றைய வானிலை — {base}. (Source: {w['source']})"
    return f"Weather today, Sir — {base}. (Source: {w['source']})"
