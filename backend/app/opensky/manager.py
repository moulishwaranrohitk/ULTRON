"""Opensky detection, verified download, install and switching.

Safety rules (mirroring operator.core):
- No shell anywhere; every subprocess is a fixed list of args with no
  user input in it.
- Download URLs are accepted ONLY from github.com/saadkamal/opensky
  releases (the GitHub API endpoint is a constant). Redirects during
  the actual download may land on GitHub's release-asset CDN
  (*.githubusercontent.com), which is checked too.
- The installer is launched only when it was downloaded by us,
  SHA-256-verified against the release digest / SHA256SUMS, and Sir
  confirmed (confirm=True). A checksum mismatch deletes the file and
  refuses to install.
- Switching never kills Opensky (or ULTRON); it only launches/focuses.
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from ..config import PROJECT_ROOT

REPO_URL = "https://github.com/saadkamal/opensky"
RELEASES_API_URL = (
    "https://api.github.com/repos/saadkamal/opensky/releases/latest")
LICENSE = "MIT"
AUTHOR = "Saad Kamal"
EXE_NAME = "Opensky.exe"
_ASSET_RE = re.compile(r"^Opensky-.+-win-x64-Setup\.exe$", re.IGNORECASE)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
_CREATE_NEW_PROCESS_GROUP = getattr(
    subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)


class OpenskyError(Exception):
    """Honest, user-readable Opensky bridge failure.

    ``code``: not_installed | no_release | bad_url | download_failed |
    checksum_mismatch | not_verified | already_downloading |
    launch_failed | confirm_required.
    """

    def __init__(self, message, code="opensky_error"):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- URL guard
def validate_release_url(url):
    """True only for https github.com/saadkamal/opensky release assets."""
    try:
        p = urlparse(url or "")
    except ValueError:
        return False
    return (p.scheme == "https" and p.netloc == "github.com"
            and p.path.startswith("/saadkamal/opensky/releases/download/")
            and ".." not in p.path)


def _validate_redirect_url(url):
    p = urlparse(url or "")
    return p.scheme == "https" and (
        p.netloc == "github.com"
        or p.netloc.endswith(".githubusercontent.com"))


# ---------------------------------------------------------------- release parse
def parse_checksums(text, asset_name):
    """SHA256SUMS body -> sha256 hex for asset_name, or None."""
    for line in (text or "").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and _SHA256_RE.match(parts[0].lower()):
            name = parts[-1].lstrip("*").split("/")[-1]
            if name == asset_name:
                return parts[0].lower()
    return None


def parse_release(payload):
    """GitHub releases/latest JSON -> release dict. Raises OpenskyError."""
    if not isinstance(payload, dict):
        raise OpenskyError("GitHub returned an unexpected release reply.",
                           code="no_release")
    tag = str(payload.get("tag_name") or "").strip()
    version = tag[1:] if tag.lower().startswith("v") else tag
    assets = payload.get("assets") or []
    installer = None
    checksums = None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        if _ASSET_RE.match(name):
            installer = asset
        elif name.upper() == "SHA256SUMS":
            checksums = asset
    if installer is None:
        raise OpenskyError(
            "The latest Opensky release has no Windows x64 Setup "
            "installer asset, Sir.", code="no_release")
    url = str(installer.get("browser_download_url") or "")
    if not validate_release_url(url):
        raise OpenskyError(
            "Refusing the Opensky download URL: it is not a "
            "github.com/saadkamal/opensky release asset.", code="bad_url")
    digest = str(installer.get("digest") or "").strip().lower()
    sha256 = digest[len("sha256:"):] if digest.startswith("sha256:") else ""
    if not _SHA256_RE.match(sha256):
        sha256 = None
    checksums_url = None
    if checksums is not None:
        candidate = str(checksums.get("browser_download_url") or "")
        if validate_release_url(candidate):
            checksums_url = candidate
    return {"version": version or None,
            "asset_name": str(installer.get("name")),
            "size": int(installer.get("size") or 0) or None,
            "sha256": sha256,
            "url": url,
            "checksums_url": checksums_url,
            "published_at": payload.get("published_at")}


# ---------------------------------------------------------------- detection
def candidate_exe_paths(env=None):
    env = os.environ if env is None else env
    paths = []
    local = env.get("LOCALAPPDATA") or ""
    if not local and env.get("USERPROFILE"):
        local = os.path.join(env["USERPROFILE"], "AppData", "Local")
    if local:
        paths.append(os.path.join(local, "Programs", "Opensky", EXE_NAME))
    for var in ("ProgramFiles", "ProgramFiles(x86)"):
        base = env.get(var) or ""
        if base:
            paths.append(os.path.join(base, "Opensky", EXE_NAME))
    return [p for p in paths if os.path.isabs(p)
            or re.match(r"^[A-Za-z]:[\\/]", p)]


def start_menu_shortcuts(env=None):
    env = os.environ if env is None else env
    out = []
    appdata = env.get("APPDATA") or ""
    if appdata:
        out.append(os.path.join(
            appdata, "Microsoft", "Windows", "Start Menu", "Programs",
            "Opensky.lnk"))
    program_data = env.get("ProgramData") or ""
    if program_data:
        out.append(os.path.join(
            program_data, "Microsoft", "Windows", "Start Menu",
            "Programs", "Opensky.lnk"))
    return out


def detect_installed(env=None, exists=None, which=None):
    """{installed, exe_path, shortcut_path}. Injectable for tests."""
    exists = exists or os.path.isfile
    which = which or shutil.which
    for path in candidate_exe_paths(env):
        if exists(path):
            return {"installed": True, "exe_path": path,
                    "shortcut_path": None}
    found = which(EXE_NAME) or which("Opensky")
    if found:
        return {"installed": True, "exe_path": found,
                "shortcut_path": None}
    for shortcut in start_menu_shortcuts(env):
        if exists(shortcut):
            return {"installed": True, "exe_path": None,
                    "shortcut_path": shortcut}
    return {"installed": False, "exe_path": None, "shortcut_path": None}


def exe_file_version(path):
    """Windows file-version of an exe via ctypes/VerQueryValue.

    Best effort: returns None off Windows or on any failure.
    """
    if platform.system().lower() != "windows" or not path:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        version_dll = ctypes.windll.version
        size = version_dll.GetFileVersionInfoSizeW(path, None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not version_dll.GetFileVersionInfoW(path, 0, size, buf):
            return None
        ptr = ctypes.c_void_p()
        length = wintypes.UINT()
        if not version_dll.VerQueryValueW(
                buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
            return None

        class FixedFileInfo(ctypes.Structure):
            _fields_ = [("signature", wintypes.DWORD),
                        ("struc_version", wintypes.DWORD),
                        ("file_version_ms", wintypes.DWORD),
                        ("file_version_ls", wintypes.DWORD)]

        info = ctypes.cast(ptr, ctypes.POINTER(FixedFileInfo)).contents
        ms, ls = info.file_version_ms, info.file_version_ls
        parts = [ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF]
        while len(parts) > 3 and parts[-1] == 0:
            parts.pop()
        version = ".".join(str(p) for p in parts)
        return version if version.strip("0.") else None
    except Exception:
        return None


def _default_runner(argv):
    proc = subprocess.run(argv, capture_output=True, text=True,
                          timeout=10)
    return proc.returncode, proc.stdout or ""


def is_running(runner=None, system=None):
    """True if an Opensky process is running. Injectable runner."""
    runner = runner or _default_runner
    system = (system or platform.system()).lower()
    try:
        if system == "windows":
            _rc, out = runner(["tasklist", "/FI",
                               f"IMAGENAME eq {EXE_NAME}", "/NH"])
            return EXE_NAME.lower() in (out or "").lower()
        rc, out = runner(["pgrep", "-i", "opensky"])
        return rc == 0 and bool((out or "").strip())
    except Exception:
        return False


# ---------------------------------------------------------------- window focus
def focus_window(title_needle, system=None):
    """Bring a window whose title contains ``title_needle`` to front.

    Windows only (ctypes EnumWindows/SetForegroundWindow); graceful
    no-op returning False everywhere else or on any failure.
    """
    system = (system or platform.system()).lower()
    if system != "windows":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        needle = title_needle.lower()
        found = []

        enum_proc = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if needle in buf.value.lower():
                found.append(hwnd)
                return False
            return True

        user32.EnumWindows(enum_proc(_callback), 0)
        if not found:
            return False
        hwnd = found[0]
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        return bool(user32.SetForegroundWindow(hwnd))
    except Exception:
        return False


def _popen_detached(argv):
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "close_fds": True}
    parent = os.path.dirname(os.path.abspath(argv[0])) if argv else ""
    if parent and os.path.isdir(parent):
        kwargs["cwd"] = parent
    if platform.system().lower() == "windows":
        kwargs["creationflags"] = (_DETACHED_PROCESS
                                   | _CREATE_NEW_PROCESS_GROUP)
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(argv, **kwargs)  # list args only, never a shell


def _verify_started(proc, timeout=0.8):
    deadline = time.time() + max(0.0, timeout)
    while True:
        code = proc.poll()
        if code is not None:
            return code == 0, code
        if time.time() >= deadline:
            return True, None
        time.sleep(0.05)


def sha256_of_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------- manager
class OpenskyManager:
    """Stateful bridge: cached release + download state machine.

    ``client_factory(timeout)`` must return an httpx-like client with
    ``get`` and ``stream`` (tests inject httpx.MockTransport clients).
    ``launcher(argv)`` starts a detached process and returns an object
    with ``poll()`` (tests inject fakes). ``detector``/``runner``/
    ``focuser`` are injectable seams for detection/process/focus.
    """

    def __init__(self, download_dir=None, client_factory=None,
                 launcher=None, detector=None, runner=None,
                 focuser=None, version_reader=None):
        self.download_dir = Path(download_dir) if download_dir else \
            PROJECT_ROOT / "downloads" / "opensky"
        self._client_factory = client_factory
        self._launcher = launcher or _popen_detached
        self._detector = detector or detect_installed
        self._runner = runner
        self._focuser = focuser or focus_window
        self._version_reader = version_reader or exe_file_version
        self._lock = threading.Lock()
        self._release = None
        self._cancel = threading.Event()
        self._thread = None
        self._download = self._idle_download()

    @staticmethod
    def _idle_download():
        return {"state": "idle", "progress_bytes": 0, "total_bytes": None,
                "version": None, "asset_name": None, "error": None,
                "verified": False, "path": None}

    def _client(self, timeout):
        if self._client_factory is not None:
            return self._client_factory(timeout)
        return httpx.Client(timeout=timeout, follow_redirects=True,
                            headers={"Accept": "application/vnd.github+json",
                                     "User-Agent": "ULTRON-Opensky-Bridge"})

    # ------------------------------------------------------------ status
    def status(self, active_engine="ultron"):
        detected = self._detector()
        with self._lock:
            download = {k: v for k, v in self._download.items()
                        if k != "path"}
            release = dict(self._release) if self._release else None
        version = None
        if detected.get("exe_path"):
            try:
                version = self._version_reader(detected["exe_path"])
            except Exception:
                version = None
        return {"installed": bool(detected.get("installed")),
                "running": is_running(runner=self._runner)
                if detected.get("installed") else False,
                "version": version,
                "exe_path": detected.get("exe_path"),
                "active_engine": active_engine,
                "download": download,
                "release": release,
                "repo_url": REPO_URL, "license": LICENSE,
                "author": AUTHOR}

    # ------------------------------------------------------------ release
    def check_release(self):
        """Fetch + parse the latest release (fills sha256 from
        SHA256SUMS when the asset digest is absent)."""
        try:
            with self._client(15.0) as client:
                response = client.get(RELEASES_API_URL)
                response.raise_for_status()
                release = parse_release(response.json())
                if not release["sha256"] and release["checksums_url"]:
                    sums = client.get(release["checksums_url"])
                    sums.raise_for_status()
                    release["sha256"] = parse_checksums(
                        sums.text, release["asset_name"])
        except OpenskyError:
            raise
        except Exception as e:
            raise OpenskyError(
                f"Could not check the Opensky release on GitHub, Sir: {e}",
                code="no_release")
        with self._lock:
            self._release = release
        return dict(release)

    # ------------------------------------------------------------ download
    def start_download(self, confirm=False):
        if not confirm:
            raise OpenskyError(
                "Downloading Opensky needs your confirmation, Sir "
                "(press Install Opensky in the HUD).",
                code="confirm_required")
        with self._lock:
            if self._download["state"] in ("downloading", "verifying"):
                raise OpenskyError("Opensky is already downloading, Sir.",
                                   code="already_downloading")
        release = self._release or self.check_release()
        if not release.get("sha256"):
            raise OpenskyError(
                "The Opensky release has no SHA-256 checksum to verify "
                "against, Sir, so I will not download it unverified.",
                code="not_verified")
        if not validate_release_url(release["url"]):
            raise OpenskyError("Refusing a non-Opensky download URL, Sir.",
                               code="bad_url")
        with self._lock:
            if self._download["state"] in ("downloading", "verifying"):
                raise OpenskyError("Opensky is already downloading, Sir.",
                                   code="already_downloading")
            self._cancel.clear()
            self._download = {
                "state": "downloading", "progress_bytes": 0,
                "total_bytes": release.get("size"),
                "version": release.get("version"),
                "asset_name": release["asset_name"], "error": None,
                "verified": False, "path": None}
        self._thread = threading.Thread(
            target=self._download_worker, args=(dict(release),),
            daemon=True, name="ultron-opensky-download")
        self._thread.start()
        return self.status()["download"]

    def cancel_download(self):
        self._cancel.set()
        with self._lock:
            if self._download["state"] in ("downloading", "verifying"):
                # Worker flips the state when it notices; report the
                # intent immediately so the HUD can react.
                pass
            download = {k: v for k, v in self._download.items()
                        if k != "path"}
        return download

    def _set_download(self, **fields):
        with self._lock:
            self._download.update(fields)

    def _download_worker(self, release):
        part_path = None
        try:
            self.download_dir.mkdir(parents=True, exist_ok=True)
            final_path = self.download_dir / release["asset_name"]
            part_path = self.download_dir / (release["asset_name"]
                                             + ".part")
            written = 0
            with self._client(60.0) as client:
                with client.stream("GET", release["url"]) as response:
                    response.raise_for_status()
                    final_url = str(getattr(response, "url", "") or "")
                    if final_url and not _validate_redirect_url(final_url):
                        raise OpenskyError(
                            "The Opensky download redirected somewhere "
                            "unexpected, Sir; refusing it.",
                            code="bad_url")
                    total = release.get("size")
                    header_total = response.headers.get("content-length")
                    if header_total and str(header_total).isdigit():
                        total = int(header_total)
                    self._set_download(total_bytes=total)
                    with open(part_path, "wb") as fh:
                        for chunk in response.iter_bytes(256 * 1024):
                            if self._cancel.is_set():
                                fh.close()
                                part_path.unlink(missing_ok=True)
                                self._set_download(state="cancelled",
                                                   verified=False,
                                                   error=None)
                                return
                            if not chunk:
                                continue
                            fh.write(chunk)
                            written += len(chunk)
                            self._set_download(progress_bytes=written)
            if self._cancel.is_set():
                part_path.unlink(missing_ok=True)
                self._set_download(state="cancelled", verified=False)
                return
            self._set_download(state="verifying",
                               progress_bytes=written)
            actual = sha256_of_file(part_path)
            if actual.lower() != str(release["sha256"]).lower():
                # Refuse + delete: a mismatched installer is never kept
                # in a runnable place and never launched.
                part_path.unlink(missing_ok=True)
                self._set_download(
                    state="error", verified=False, path=None,
                    error=("SHA-256 checksum mismatch, Sir — the "
                           "downloaded installer was deleted and will "
                           "not be run. Press Install Opensky to try "
                           "again."))
                return
            os.replace(part_path, final_path)
            self._set_download(state="ready", verified=True,
                               progress_bytes=written,
                               total_bytes=written,
                               path=str(final_path), error=None)
        except Exception as e:
            try:
                if part_path is not None:
                    part_path.unlink(missing_ok=True)
            except OSError:
                pass
            if self._cancel.is_set():
                self._set_download(state="cancelled", verified=False,
                                   error=None)
            else:
                self._set_download(
                    state="error", verified=False,
                    error=f"Opensky download failed, Sir: {e}")

    # ------------------------------------------------------------ install/open
    def install(self, confirm=False):
        if not confirm:
            raise OpenskyError(
                "Installing Opensky needs your confirmation, Sir.",
                code="confirm_required")
        with self._lock:
            download = dict(self._download)
        path = download.get("path")
        if download["state"] != "ready" or not download.get("verified") \
                or not path or not os.path.isfile(path):
            raise OpenskyError(
                "No verified Opensky installer is downloaded yet, Sir. "
                "Press Install Opensky in the HUD to download it first "
                "(I verify its SHA-256 before running anything).",
                code="not_verified")
        try:
            proc = self._launcher([path])
        except OSError as e:
            raise OpenskyError(
                f"Windows would not start the Opensky installer, Sir: {e}",
                code="launch_failed")
        ok, code = _verify_started(proc)
        if not ok:
            raise OpenskyError(
                "The Opensky installer exited immediately with code "
                f"{code}, Sir. Nothing was installed by ULTRON.",
                code="launch_failed")
        return {"ok": True, "installer": path,
                "version": download.get("version"),
                "message": ("Opensky installer is open, Sir — follow its "
                            "steps, then say 'switch to opensky'.")}

    def open_opensky(self):
        """Launch (verified) or focus Opensky. Never kills anything."""
        detected = self._detector()
        if not detected.get("installed"):
            raise OpenskyError(
                "Opensky is not installed on this PC yet, Sir. Press "
                "Install Opensky in the HUD and approve the download; "
                "I will verify it before installing.",
                code="not_installed")
        if is_running(runner=self._runner):
            focused = False
            try:
                focused = bool(self._focuser("Opensky"))
            except Exception:
                focused = False
            return {"ok": True, "already_running": True,
                    "focused": focused,
                    "exe_path": detected.get("exe_path")}
        exe = detected.get("exe_path")
        if exe:
            try:
                proc = self._launcher([exe])
            except OSError as e:
                raise OpenskyError(
                    f"Windows would not start Opensky, Sir: {e}",
                    code="launch_failed")
            ok, code = _verify_started(proc)
            if not ok:
                raise OpenskyError(
                    f"Opensky exited immediately with code {code}, Sir.",
                    code="launch_failed")
        else:
            # Start Menu shortcut only: shell-open the .lnk itself.
            startfile = getattr(os, "startfile", None)
            if startfile is None:
                raise OpenskyError(
                    "Opensky was found only as a Start Menu shortcut "
                    "and this system cannot open shortcuts, Sir.",
                    code="launch_failed")
            try:
                startfile(detected["shortcut_path"])
            except OSError as e:
                raise OpenskyError(
                    f"Windows would not open Opensky, Sir: {e}",
                    code="launch_failed")
        focused = False
        try:
            focused = bool(self._focuser("Opensky"))
        except Exception:
            focused = False
        return {"ok": True, "already_running": False, "focused": focused,
                "exe_path": exe}

    def focus_ultron(self):
        """Best-effort bring the ULTRON app window to front."""
        try:
            return bool(self._focuser("ULTRON"))
        except Exception:
            return False


manager = OpenskyManager()
