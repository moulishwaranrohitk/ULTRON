"""ULTRON Brain: ULTRON's own built-in local AI runner/manager.

Original ULTRON code. It downloads two open-source pieces on first use and
then runs fully offline on this PC:

1. The llama.cpp inference engine (official prebuilt release archive from
   github.com/ggml-org/llama.cpp, MIT licence).
2. An open Qwen model in GGUF format from huggingface.co (Apache-2.0).

ULTRON Brain is the runner/manager (download, start, stop, health, model
library) -- it is not a newly trained model, and it contains no Ollama code.
The engine subprocess binds to 127.0.0.1 only and speaks the
OpenAI-compatible /v1/chat/completions API, including image_url content for
vision models (Operator screenshots).

Safety rules enforced here:
- Downloads only from hardcoded official URLs (GitHub ggml-org releases and
  the Hugging Face repos in CATALOG). No user-supplied URLs, ever.
- Model files are size- and SHA-256-verified before they are used.
- Archive extraction is path-traversal safe; model deletion only ever
  touches catalog filenames inside the models folder.
- The engine is started with an argument list (never shell=True).
"""
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import tarfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from ..config import PROJECT_ROOT

BRAIN_PORT = int(os.environ.get("ULTRON_BRAIN_PORT") or 8081)
GITHUB_RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases"
GITHUB_DOWNLOAD_PREFIX = "https://github.com/ggml-org/llama.cpp/releases/download/"
HF_PREFIX = "https://huggingface.co/"

# Verified 2026-12-24 via the GitHub releases API + archive listings:
# nightly "bNNNNN" prereleases carry the prebuilt binaries (versioned vX.Y.Z
# releases do not). The archives contain BOTH `llama-server` and the unified
# `llama` binary (with a `serve` subcommand); we prefer llama-server and
# fall back to `llama serve`. If the GitHub API is unreachable/rate-limited
# we fall back to this pinned, verified build.
PINNED_ENGINE_TAG = "b13683"
PINNED_ENGINE_SIZES = {
    "win-cpu-x64": 27768909,
    "win-cpu-arm64": 15593176,
    "ubuntu-x64": 24819461,
    "ubuntu-arm64": 20251875,
    "macos-arm64": 17906451,
    # Vulkan (GPU) variants, verified 2026-12-24 against the b13683
    # release asset list + download HEAD content-lengths:
    # llama-b13683-bin-win-vulkan-x64.zip / -ubuntu-vulkan-x64.tar.gz.
    "win-vulkan-x64": 31161518,
    "ubuntu-vulkan-x64": 29504928,
}

# Model catalog. Filenames, byte sizes and SHA-256 (HF x-linked-etag) were
# verified against the Hugging Face API / HEAD responses on 2026-12-24.
CATALOG = [
    {
        "id": "qwen2.5-vl-3b",
        "name": "Qwen2.5-VL 3B (Chat + Vision)",
        "kind": "vision",
        "recommended": True,
        "description": ("Recommended: one download powers BOTH the chatbot and "
                        "the Operator's eyes (it can look at your screen). "
                        "Best first choice for most PCs."),
        "ram_gb": 8,
        "ram_note": "8 GB RAM or more recommended (6 GB minimum, slower).",
        "context": 8192,
        "files": [
            {"role": "model", "filename": "Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf",
             "url": HF_PREFIX + "ggml-org/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf",
             "size": 1929901056,
             "sha256": "d02fe9b69ad8cadbbd228e387667af66612c44bed29ffc8eb1e7caf9ac486c12"},
            {"role": "mmproj", "filename": "mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf",
             "url": HF_PREFIX + "ggml-org/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf",
             "size": 844757728,
             "sha256": "980c9b2f78c04e6cff93d277ada09e768394f112d75db3b4e9dea8a69f9fb904"},
        ],
    },
    {
        # Verified 2026-12-24 via HF API (blobs=true) for
        # ggml-org/Qwen2.5-VL-7B-Instruct-GGUF: Q4_K_M 4683072032 B,
        # mmproj Q8_0 853119712 B (chosen over the 1.35 GB f16 mmproj,
        # same Q8_0 choice as the 3B entry), sha256 from lfs metadata.
        "id": "qwen2.5-vl-7b",
        "name": "Qwen2.5-VL 7B (Smarter Chat + Vision)",
        "kind": "vision",
        "recommended": False,
        "description": ("Smarter than the 3B for chat and screen "
                        "understanding, but a bigger download and "
                        "noticeably slower on CPU. Best with the GPU "
                        "(Vulkan) engine on a 16 GB PC; the 3B stays "
                        "the recommended default."),
        "ram_gb": 16,
        "ram_note": ("16 GB RAM recommended (model + vision projector "
                     "need ~6 GB just to load; CPU replies will be "
                     "slow, GPU engine helps)."),
        "context": 8192,
        "files": [
            {"role": "model", "filename": "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf",
             "url": HF_PREFIX + "ggml-org/Qwen2.5-VL-7B-Instruct-GGUF/resolve/main/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf",
             "size": 4683072032,
             "sha256": "9258bf05b12686d097ff3b6b18d968ab393649780aa2b3cd67fec43d50554392"},
            {"role": "mmproj", "filename": "mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf",
             "url": HF_PREFIX + "ggml-org/Qwen2.5-VL-7B-Instruct-GGUF/resolve/main/mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf",
             "size": 853119712,
             "sha256": "2ddb555391bae966e412deab9e07b58afa18bcc06930ba0f1c78a3695ab9e506"},
        ],
    },
    {
        "id": "qwen2.5-1.5b",
        "name": "Qwen2.5 1.5B (Fast Chat)",
        "kind": "text",
        "recommended": False,
        "description": ("Smallest and fastest. Good for chat on older/low-RAM "
                        "PCs. Text only: it cannot see your screen, so the "
                        "Operator stays in demo-planner mode with this model."),
        "ram_gb": 4,
        "ram_note": "4 GB RAM or more.",
        "context": 8192,
        "files": [
            {"role": "model", "filename": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
             "url": HF_PREFIX + "Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
             "size": 1117320736,
             "sha256": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"},
        ],
    },
    {
        "id": "qwen2.5-3b",
        "name": "Qwen2.5 3B (Smarter Chat)",
        "kind": "text",
        "recommended": False,
        "description": ("Smarter chat than the 1.5B, still fully local. Text "
                        "only: it cannot see your screen, so the Operator "
                        "stays in demo-planner mode with this model."),
        "ram_gb": 8,
        "ram_note": "8 GB RAM or more recommended.",
        "context": 8192,
        "files": [
            {"role": "model", "filename": "qwen2.5-3b-instruct-q4_k_m.gguf",
             "url": HF_PREFIX + "Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
             "size": 2104932768,
             "sha256": "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"},
        ],
    },
]

DEFAULT_MODEL_ID = "qwen2.5-vl-3b"


class BrainError(Exception):
    """User-readable brain problem (shown in the UI as-is)."""


def catalog_entry(model_id):
    for entry in CATALOG:
        if entry["id"] == model_id:
            return entry
    return None


def catalog_total_size(entry):
    return sum(f["size"] for f in entry["files"])


ENGINE_VARIANTS = ("cpu", "gpu")


def engine_asset_suffix(system=None, machine=None, engine="cpu"):
    """Release-asset suffix for this OS/arch, e.g. 'win-cpu-x64'.

    engine="gpu" selects the llama.cpp Vulkan build where one exists
    (win-vulkan-*, ubuntu-vulkan-*; verified in the b13683 asset
    list). macOS builds already use Metal, so gpu == cpu asset there.
    """
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    arm = machine in ("arm64", "aarch64")
    gpu = str(engine or "cpu").lower() == "gpu"
    if system == "windows":
        if gpu:
            return "win-vulkan-arm64" if arm else "win-vulkan-x64"
        return "win-cpu-arm64" if arm else "win-cpu-x64"
    if system == "linux":
        if gpu:
            return "ubuntu-vulkan-arm64" if arm else "ubuntu-vulkan-x64"
        return "ubuntu-arm64" if arm else "ubuntu-x64"
    if system == "darwin":
        return "macos-arm64" if arm else "macos-x64"
    return None


def engine_asset_name(tag, suffix):
    ext = "zip" if suffix.startswith("win-") else "tar.gz"
    return f"llama-{tag}-bin-{suffix}.{ext}"


_ENV_LOCK = threading.Lock()


def _http_client(timeout, transport=None):
    """httpx client for downloads (github.com / huggingface.co only).

    Honours the environment proxy + CA bundle (trust_env), but first
    sanitises NO_PROXY: some environments put bracketed IPv6 entries like
    "[::1]" there, which httpx cannot parse and raises InvalidURL before
    any request. The original env values are restored immediately after
    construction. On a normal home PC none of this triggers.
    """
    if transport is not None:
        return httpx.Client(timeout=timeout, transport=transport,
                            follow_redirects=True)
    with _ENV_LOCK:
        saved = {}
        for key in ("NO_PROXY", "no_proxy"):
            value = os.environ.get(key)
            if value and "[" in value:
                saved[key] = value
                os.environ[key] = ",".join(
                    part for part in value.split(",")
                    if "[" not in part and "::" not in part)
        try:
            return httpx.Client(timeout=timeout, follow_redirects=True)
        except Exception:
            return httpx.Client(timeout=timeout, follow_redirects=True,
                                trust_env=False)
        finally:
            os.environ.update(saved)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_join(base: Path, member_name: str):
    """Resolve base/member_name, or return None if it escapes base."""
    if not member_name or member_name.startswith(("/", "\\")):
        return None
    target = (base / member_name).resolve()
    try:
        target.relative_to(base.resolve())
    except ValueError:
        return None
    return target


def extract_archive(archive_path: Path, dest_dir: Path):
    """Extract a .zip/.tar.gz into dest_dir, refusing path traversal."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = archive_path.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive_path) as zf:
            for info in zf.infolist():
                target = _safe_join(dest_dir, info.filename)
                if target is None:
                    raise BrainError(
                        f"Refusing unsafe path in engine archive: {info.filename}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
    elif name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                target = _safe_join(dest_dir, member.name)
                if target is None:
                    raise BrainError(
                        f"Refusing unsafe path in engine archive: {member.name}")
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.issym() or member.islnk():
                    # llama.cpp ships relative symlinks (libllama.so -> .so.1).
                    link_target = _safe_join(target.parent, member.linkname)
                    if link_target is None:
                        raise BrainError(
                            f"Refusing unsafe link in engine archive: {member.name}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    if member.issym():
                        target.symlink_to(member.linkname)
                    else:
                        os.link(link_target, target)
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    with src, open(target, "wb") as out:
                        shutil.copyfileobj(src, out)
                    if member.mode & 0o111:
                        target.chmod(target.stat().st_mode | 0o111)
                # device/fifo/etc members are ignored on purpose
    else:
        raise BrainError(f"Unknown engine archive type: {archive_path.name}")


class BrainManager:
    """Downloads, runs and reports on the built-in local brain."""

    def __init__(self, root=None, port=None, transport=None, engine=None):
        env_root = os.environ.get("ULTRON_BRAIN_DIR")
        self.root = Path(root or env_root or (PROJECT_ROOT / "brain_data"))
        self.port = int(port or BRAIN_PORT)
        self.transport = transport  # test hook (httpx MockTransport)
        self._lock = threading.RLock()  # status() is called under the lock
        self._download_thread = None
        self._cancel = threading.Event()
        self._download = None      # progress dict while downloading
        self._last_error = ""
        self._process = None
        self._running_model = None
        self._starting = False
        self._log_fh = None
        # Model to start automatically when its download finishes
        # (one-click Download + Start). None = download only.
        self._pending_start_model = None
        # Engine preference: "cpu" (default, always works) or "gpu"
        # (llama.cpp Vulkan build + layer offload). _engine_active is
        # what the running process actually uses; they differ after a
        # GPU->CPU fallback, which _engine_message explains in status.
        pref = str(engine or os.environ.get("ULTRON_BRAIN_ENGINE")
                   or "cpu").strip().lower()
        self._engine_pref = pref if pref in ENGINE_VARIANTS else "cpu"
        self._engine_active = None
        self._engine_message = ""

    # ------------------------------------------------------------- paths
    @property
    def engine_dir(self):
        return self.root / "engine"

    def engine_variant_dir(self, engine=None):
        """CPU engine keeps the original engine/ folder (existing
        installs keep working); the Vulkan build lives alongside it so
        fallback never has to re-download the CPU engine."""
        variant = str(engine or self._engine_pref).lower()
        return self.root / "engine-vulkan" if variant == "gpu" \
            else self.root / "engine"

    @property
    def engine_preference(self):
        return self._engine_pref

    def set_engine(self, engine):
        variant = str(engine or "").strip().lower()
        if variant not in ENGINE_VARIANTS:
            raise BrainError(
                f"brain_engine must be 'cpu' or 'gpu', got '{engine}'.")
        with self._lock:
            self._engine_pref = variant
        return variant

    @property
    def models_dir(self):
        return self.root / "models"

    @property
    def logs_dir(self):
        return self.root / "logs"

    @property
    def log_path(self):
        """Engine stdout/stderr log: ``logs/brain.log`` relative to the
        ULTRON root (sibling of brain_data/), next to backend.log, so
        Sir/support can find it without digging into brain_data."""
        if self.root.name == "brain_data":
            return self.root.parent / "logs" / "brain.log"
        return self.root / "logs" / "brain.log"

    @property
    def _legacy_log_path(self):
        return self.logs_dir / "brain-server.log"

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}"

    def _model_path(self, filename):
        # Catalog filenames are hardcoded and flat; still verify containment.
        path = _safe_join(self.models_dir, filename)
        if path is None or Path(filename).name != filename:
            raise BrainError(f"Unsafe model filename: {filename}")
        return path

    # ------------------------------------------------------------- engine
    def find_binary(self, engine=None):
        """Path to llama-server (preferred) or unified llama, else None.

        engine=None means the current preference; pass "cpu"/"gpu" to
        probe a specific variant (fallback checks)."""
        base = self.engine_variant_dir(engine)
        if not base.is_dir():
            return None
        exe = ".exe" if platform.system() == "Windows" else ""
        tag = self.engine_info_tag(engine)
        search_roots = ([base / tag] if tag else []) + [base]
        for name in (f"llama-server{exe}", f"llama{exe}"):
            for root in search_roots:
                if not root.is_dir():
                    continue
                hits = sorted(h for h in root.rglob(name) if h.is_file())
                if hits:
                    return hits[-1]
        return None

    def engine_info_tag(self, engine=None):
        marker = self.engine_variant_dir(engine) / "installed.json"
        if marker.is_file():
            try:
                return json.loads(marker.read_text(encoding="utf-8")).get("tag", "")
            except (ValueError, OSError):
                return ""
        return 

    def engine_info(self):
        binary = self.find_binary()
        tag = self.engine_info_tag()
        return {"installed": binary is not None, "tag": tag,
                "binary": binary.name if binary else "",
                "path": str(binary) if binary else "",
                "preference": self._engine_pref,
                "active": self._engine_active,
                "message": self._engine_message,
                "variants": {
                    "cpu": self.find_binary("cpu") is not None,
                    "gpu": self.find_binary("gpu") is not None}}

    def resolve_engine_asset(self, engine=None):
        """(tag, asset_name, url, size) for this OS/arch.

        Asks the GitHub API for the newest release that actually ships our
        asset; falls back to the pinned verified build on any API failure
        (offline, rate-limited, unexpected shape).
        """
        suffix = engine_asset_suffix(engine=engine or self._engine_pref)
        if suffix is None:
            raise BrainError(
                f"ULTRON Brain has no prebuilt engine for {platform.system()} "
                f"{platform.machine()} yet. Use Ollama or an API key instead.")
        pattern = re.compile(r"^llama-(b\d+)-bin-" + re.escape(suffix) +
                             r"\.(zip|tar\.gz)$")
        try:
            with _http_client(20, self.transport) as client:
                r = client.get(GITHUB_RELEASES_API, params={"per_page": 10},
                               headers={"Accept": "application/vnd.github+json",
                                        "User-Agent": "ULTRON-Brain/0.5.1"})
                r.raise_for_status()
                for release in r.json():
                    for asset in release.get("assets", []):
                        m = pattern.match(asset.get("name", ""))
                        url = asset.get("browser_download_url", "")
                        if m and url.startswith(GITHUB_DOWNLOAD_PREFIX):
                            return (m.group(1), asset["name"], url,
                                    int(asset.get("size") or 0))
        except Exception:
            pass  # fall through to the pinned build
        name = engine_asset_name(PINNED_ENGINE_TAG, suffix)
        return (PINNED_ENGINE_TAG, name,
                GITHUB_DOWNLOAD_PREFIX + f"{PINNED_ENGINE_TAG}/{name}",
                PINNED_ENGINE_SIZES.get(suffix, 0))

    # ------------------------------------------------------------- models
    def model_installed(self, entry):
        for f in entry["files"]:
            path = self._model_path(f["filename"])
            if not path.is_file() or path.stat().st_size != f["size"]:
                return False
        return True

    def any_model_installed(self):
        return any(self.model_installed(e) for e in CATALOG)

    def _partial_bytes(self, entry):
        total = 0
        for f in entry["files"]:
            path = self._model_path(f["filename"])
            if path.is_file():
                total += min(path.stat().st_size, f["size"])
            part = path.with_name(path.name + ".part")
            if part.is_file():
                total += min(part.stat().st_size, f["size"])
        return total

    # ------------------------------------------------------------- status
    def is_running(self):
        return (self._process is not None and self._process.poll() is None
                and not self._starting)

    def running_model(self):
        return self._running_model if self.is_running() else None

    def is_starting(self):
        return bool(self._starting and self._process is not None
                    and self._process.poll() is None)

    def status(self):
        with self._lock:
            download = dict(self._download) if self._download else None
            error = self._last_error
            starting = self._starting
        proc_alive = self._process is not None and self._process.poll() is None
        if download:
            state = "downloading"
        elif starting and proc_alive:
            state = "starting"
        elif proc_alive:
            state = "running"
        elif error:
            state = "error"
        elif self.any_model_installed():
            state = "stopped" if self._running_model else "ready"
        else:
            state = "not_downloaded"
        models = []
        for entry in CATALOG:
            installed = self.model_installed(entry)
            partial = 0 if installed else self._partial_bytes(entry)
            models.append({
                "id": entry["id"], "name": entry["name"], "kind": entry["kind"],
                "recommended": entry["recommended"],
                "description": entry["description"],
                "ram_gb": entry["ram_gb"], "ram_note": entry["ram_note"],
                "size_bytes": catalog_total_size(entry),
                "installed": installed,
                "partial_bytes": partial,
                "running": bool(proc_alive and self._running_model == entry["id"]),
                "downloading": bool(download and download["model_id"] == entry["id"]),
            })
        try:
            free = shutil.disk_usage(self.root if self.root.exists()
                                     else self.root.parent).free
        except OSError:
            free = 0
        try:
            log_rel = str(self.log_path.relative_to(PROJECT_ROOT))
        except ValueError:
            log_rel = str(self.log_path)
        installed_models = [m["id"] for m in models if m["installed"]]
        return {"state": state, "error": error, "port": self.port,
                # HUD checklist booleans (state alone conflates
                # ready/stopped): downloaded != running.
                "downloaded": bool(installed_models),
                "installed_models": installed_models,
                "running": bool(proc_alive and not starting),
                "starting": bool(starting and proc_alive),
                "base_url": self.base_url, "engine": self.engine_info(),
                "running_model": self._running_model if proc_alive else None,
                "download": download, "models": models,
                "disk_free_bytes": free,
                "data_dir": str(self.root),
                "log_path": log_rel.replace("\\", "/"),
                "log_tail": self._log_tail(),
                "pending_start_model": self._pending_start_model}

    # ------------------------------------------------------------- download
    def start_download(self, model_id):
        entry = catalog_entry(model_id)
        if entry is None:
            raise BrainError(f"Unknown brain model '{model_id}'.")
        with self._lock:
            if self._download:
                raise BrainError(
                    f"Already downloading {self._download['model_id']}. "
                    "Wait for it to finish or cancel it first.")
            if self.model_installed(entry) and self.find_binary():
                return self.status()
            # Disk-space check before committing to a multi-GB download.
            needed = catalog_total_size(entry) - self._partial_bytes(entry)
            if not self.find_binary():
                suffix = engine_asset_suffix(engine=self._engine_pref)
                needed += PINNED_ENGINE_SIZES.get(suffix, 30_000_000)
            self.root.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(self.root).free
            if free < needed + 300_000_000:
                raise BrainError(
                    f"Not enough free disk space: this download needs about "
                    f"{needed / 1e9:.1f} GB plus working room, but only "
                    f"{free / 1e9:.1f} GB is free. Free up space and try again.")
            self._cancel.clear()
            self._last_error = ""
            self._download = {"model_id": model_id, "phase": "preparing",
                              "file": "", "downloaded_bytes": 0,
                              "total_bytes": 0, "percent": 0}
            self._download_thread = threading.Thread(
                target=self._download_worker, args=(entry,),
                name=f"ultron-brain-download-{model_id}", daemon=True)
            self._download_thread.start()
        return self.status()

    def download_and_start(self, model_id):
        """One-click: download (if needed) then start automatically.

        Already installed -> starts now. Download already running for
        this model -> arms auto-start on completion. The pending start
        is visible as ``pending_start_model`` in status and is cleared
        on cancel/failure, so status never promises a start that will
        not happen.
        """
        entry = catalog_entry(model_id)
        if entry is None:
            raise BrainError(f"Unknown brain model '{model_id}'.")
        with self._lock:
            downloading = self._download
            if downloading and downloading["model_id"] != model_id:
                raise BrainError(
                    f"Already downloading {downloading['model_id']}. "
                    "Wait for it to finish or cancel it first.")
            if downloading:
                self._pending_start_model = model_id
                return self.status()
            ready = self.model_installed(entry) and self.find_binary()
        if ready:
            return self.start(model_id)
        with self._lock:
            self._pending_start_model = model_id
        try:
            return self.start_download(model_id)
        except BrainError:
            with self._lock:
                self._pending_start_model = None
            raise

    def cancel_download(self):
        with self._lock:
            if not self._download:
                raise BrainError("No brain download is running.")
            self._pending_start_model = None
            self._cancel.set()
        return self.status()

    def _set_progress(self, **kw):
        with self._lock:
            if self._download:
                self._download.update(kw)
                total = self._download["total_bytes"]
                done = self._download["downloaded_bytes"]
                self._download["percent"] = (
                    round(100.0 * done / total, 1) if total else 0)

    def _download_worker(self, entry):
        try:
            plan = []  # (phase, label, url, dest, size, sha256)
            if not self.find_binary():
                tag, asset_name, url, size = self.resolve_engine_asset()
                archive = self.root / "downloads" / asset_name
                plan.append(("engine", f"llama.cpp engine ({tag})", url,
                             archive, size, ""))
                engine_step = (tag, asset_name, archive)
            else:
                engine_step = None
            for f in entry["files"]:
                dest = self._model_path(f["filename"])
                if dest.is_file() and dest.stat().st_size == f["size"]:
                    continue
                plan.append(("model", f["filename"], f["url"], dest,
                             f["size"], f["sha256"]))
            total = sum(step[4] for step in plan)
            # Bytes already on disk (.part files) count towards progress.
            done_base = 0
            for _, _, _, dest, size, _ in plan:
                part = dest.with_name(dest.name + ".part")
                if part.is_file():
                    done_base += min(part.stat().st_size, size)
            self._set_progress(total_bytes=total, downloaded_bytes=done_base)
            completed = 0
            for phase, label, url, dest, size, sha in plan:
                if self._cancel.is_set():
                    raise _DownloadCancelled()
                self._set_progress(phase=phase, file=label)
                base = completed
                self._download_file(
                    url, dest, size, sha,
                    progress=lambda n, base=base: self._set_progress(
                        downloaded_bytes=base + n))
                completed += size
                self._set_progress(downloaded_bytes=completed)
                if phase == "engine" and engine_step:
                    tag, asset_name, archive = engine_step
                    self._set_progress(phase="extracting", file=label)
                    variant_dir = self.engine_variant_dir()
                    extract_archive(archive, variant_dir / tag)
                    variant_dir.mkdir(parents=True, exist_ok=True)
                    (variant_dir / "installed.json").write_text(
                        json.dumps({"tag": tag, "asset": asset_name}),
                        encoding="utf-8")
                    binary = self.find_binary()
                    if binary is None:
                        raise BrainError(
                            "Engine downloaded but no llama-server/llama "
                            "binary was found inside it. Delete the "
                            "brain_data folder and try the download again.")
                    if platform.system() != "Windows":
                        binary.chmod(binary.stat().st_mode | 0o111)
                    archive.unlink(missing_ok=True)
            with self._lock:
                self._download = None
                self._last_error = ""
                pending = self._pending_start_model
                self._pending_start_model = None
            if pending == entry["id"]:
                # One-click Download + Start: begin loading immediately.
                # start() records any failure in _last_error for status.
                try:
                    self.start(entry["id"])
                except BrainError:
                    pass
        except _DownloadCancelled:
            with self._lock:
                self._download = None
                self._pending_start_model = None
                self._last_error = ("Download cancelled. The partial file is "
                                    "kept — press Download again to resume.")
        except Exception as e:  # surfaced in UI status, never swallowed
            with self._lock:
                self._download = None
                self._pending_start_model = None
                self._last_error = f"Brain download failed: {e}"

    def _download_file(self, url, dest: Path, expected_size, sha256,
                       progress=None):
        """Stream url -> dest with resume (.part + Range) and verification."""
        if not (url.startswith(HF_PREFIX) or url.startswith(GITHUB_DOWNLOAD_PREFIX)):
            raise BrainError(f"Refusing non-official download URL: {url}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if (expected_size and dest.is_file()
                and dest.stat().st_size == expected_size
                and (not sha256 or _sha256_file(dest) == sha256)):
            if progress:
                progress(expected_size)
            return
        part = dest.with_name(dest.name + ".part")
        have = part.stat().st_size if part.is_file() else 0
        if expected_size and have > expected_size:
            part.unlink()
            have = 0
        if expected_size and have == expected_size:
            self._verify_and_finish(part, dest, expected_size, sha256)
            if progress:
                progress(expected_size)
            return
        headers = {"User-Agent": "ULTRON-Brain/0.5.1"}
        if have:
            headers["Range"] = f"bytes={have}-"
        timeout = httpx.Timeout(connect=30, read=120, write=30, pool=30)
        with _http_client(timeout, self.transport) as client:
            with client.stream("GET", url, headers=headers) as r:
                if r.status_code == 416 and expected_size and have == expected_size:
                    self._verify_and_finish(part, dest, expected_size, sha256)
                    return
                r.raise_for_status()
                if have and r.status_code == 200:
                    have = 0  # server ignored Range: restart cleanly
                mode = "ab" if have else "wb"
                written = have
                if progress:
                    progress(written)
                with open(part, mode) as fh:
                    for chunk in r.iter_bytes(1024 * 256):
                        if self._cancel.is_set():
                            raise _DownloadCancelled()
                        fh.write(chunk)
                        written += len(chunk)
                        if progress:
                            progress(written)
        self._verify_and_finish(part, dest, expected_size, sha256)

    def _verify_and_finish(self, part: Path, dest: Path, expected_size, sha256):
        actual = part.stat().st_size
        if expected_size and actual != expected_size:
            raise BrainError(
                f"{dest.name}: downloaded {actual} bytes but expected "
                f"{expected_size}. Press Download again to resume/fix it.")
        if sha256:
            digest = _sha256_file(part)
            if digest != sha256:
                part.unlink(missing_ok=True)
                raise BrainError(
                    f"{dest.name}: checksum mismatch, so the file was "
                    "deleted instead of trusted. Press Download again.")
        os.replace(part, dest)

    def delete_model(self, model_id):
        entry = catalog_entry(model_id)
        if entry is None:
            raise BrainError(f"Unknown brain model '{model_id}'.")
        with self._lock:
            if self._download and self._download["model_id"] == model_id:
                raise BrainError("Cancel the download before deleting this model.")
            if self.is_running() and self._running_model == model_id:
                raise BrainError("Stop the brain before deleting the running model.")
        removed = 0
        with self._lock:
            self._last_error = ""
        for f in entry["files"]:
            path = self._model_path(f["filename"])  # containment-checked
            for candidate in (path, path.with_name(path.name + ".part")):
                if candidate.is_file():
                    candidate.unlink()
                    removed += 1
        return {"ok": True, "model_id": model_id, "files_removed": removed}

    # ------------------------------------------------------------- runtime
    def build_command(self, model_id, engine=None):
        entry = catalog_entry(model_id)
        if entry is None:
            raise BrainError(f"Unknown brain model '{model_id}'.")
        variant = str(engine or self._engine_pref).lower()
        binary = self.find_binary(variant)
        if binary is None:
            label = "GPU (Vulkan) engine" if variant == "gpu" else "engine"
            raise BrainError(
                f"ULTRON Brain {label} is not downloaded yet. Open the "
                "Brain page and press Download first.")
        model_file = next(f for f in entry["files"] if f["role"] == "model")
        cmd = [str(binary)]
        if binary.name.lower().startswith("llama.") or binary.name.lower() == "llama":
            cmd.append("serve")  # unified binary: `llama serve ...`
        cmd += ["-m", str(self._model_path(model_file["filename"]))]
        for f in entry["files"]:
            if f["role"] == "mmproj":
                cmd += ["--mmproj", str(self._model_path(f["filename"]))]
        cmd += ["--host", "127.0.0.1", "--port", str(self.port),
                "-c", str(entry["context"]), "--alias", entry["id"],
                "--jinja",
                # Backend calls are server-side; browsers only need ULTRON's
                # own origin. Never leave CORS wide open on a local engine.
                "--cors-origins",
                "http://127.0.0.1:5173,http://localhost:5173"]
        if variant == "gpu":
            # Offload layers to the GPU (Vulkan). 99 = "as many as the
            # model has" in llama.cpp terms; on shared-memory iGPUs
            # this is the standard setting and the CPU fallback below
            # covers drivers that cannot handle it.
            cmd += ["-ngl", "99"]
        return cmd

    def _port_busy(self):
        with socket.socket() as sock:
            sock.settimeout(0.5)
            return sock.connect_ex(("127.0.0.1", self.port)) == 0

    def _fail_start(self, message):
        """Record a start failure for status, then raise it. Without
        this, autostart/one-click failures were invisible in the UI."""
        self._last_error = message
        raise BrainError(message)

    def _wait_port_free(self, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self._port_busy():
                return True
            time.sleep(0.2)
        return not self._port_busy()

    def _spawn_locked(self, model_id, variant):
        """Spawn the engine for model_id on variant. Caller holds lock.
        Raises BrainError (recorded) on any failure."""
        try:
            cmd = self.build_command(model_id, engine=variant)
        except BrainError as e:
            self._fail_start(str(e))
        if self._process is not None and self._process.poll() is None:
            self._stop_locked()  # switching models/engines
            self._wait_port_free()
        if self._port_busy():
            self._fail_start(
                f"Port {self.port} is already used by another "
                "program (maybe an old ULTRON Brain still running "
                "from a previous window), so ULTRON Brain cannot "
                "start. Close the old ULTRON/black windows, or "
                "restart the PC, then press Start again. "
                f"Details are logged in {self.log_path}.")
        log_path = self.log_path
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_fh = open(log_path, "ab")
            stamp = datetime.now(timezone.utc).isoformat()
            self._log_fh.write(
                f"\n[ULTRON {stamp}] starting {model_id} "
                f"engine={variant}:{cmd[0]} port={self.port}\n".encode())
            self._log_fh.flush()
        except OSError as e:
            self._fail_start(
                f"Could not open the brain log {log_path}: {e}")
        kwargs = {"stdout": self._log_fh, "stderr": subprocess.STDOUT,
                  "stdin": subprocess.DEVNULL, "close_fds": True,
                  "cwd": str(Path(cmd[0]).parent)}
        if platform.system() == "Windows":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        try:
            proc = subprocess.Popen(cmd, **kwargs)
        except OSError as e:
            try:
                self._log_fh.close()
            except OSError:
                pass
            self._log_fh = None
            self._fail_start(
                f"Could not start the brain engine ({cmd[0]}): {e}. "
                "The engine file may be incomplete — press "
                "Download + Start on the Brain page to repair it.")
        self._process = proc
        self._running_model = model_id
        self._engine_active = variant
        self._starting = True
        self._last_error = ""
        threading.Thread(target=self._wait_healthy,
                         args=(proc, model_id, variant),
                         daemon=True,
                         name="ultron-brain-health").start()
        return proc

    def start(self, model_id):
        entry = catalog_entry(model_id)
        if entry is None:
            raise BrainError(f"Unknown brain model '{model_id}'.")
        with self._lock:
            if self._download:
                self._fail_start(
                    "A brain download is still running. "
                    "Wait for it to finish, then press Start.")
            if self._running_model == model_id and (
                    self.is_running() or self.is_starting()):
                return self.status()  # already up / already loading
            if not self.model_installed(entry):
                self._fail_start(
                    f"{entry['name']} is not downloaded yet. Press "
                    "Download + Start on the Brain page (one-time "
                    "download, then it starts by itself).")
            variant = self._engine_pref
            self._engine_message = ""
            if variant == "gpu" and self.find_binary("gpu") is None:
                if self.find_binary("cpu") is not None:
                    # Honest fallback, never a silent one: status
                    # carries this message until the next start.
                    self._engine_message = (
                        "GPU (Vulkan) engine is not downloaded yet, so "
                        "ULTRON Brain started on the CPU engine. Press "
                        "Download on the Brain page to fetch the GPU "
                        "engine, then Start again.")
                    variant = "cpu"
                else:
                    self._fail_start(
                        "ULTRON Brain GPU (Vulkan) engine is not "
                        "downloaded yet. Open the Brain page and press "
                        "Download first (or switch brain_engine to "
                        "'cpu' in Settings).")
            self._spawn_locked(model_id, variant)
        return self.status()

    def benchmark(self, prompt="Count from 1 to 20, one number per line."):
        """Short generation against the running brain -> tokens/sec.

        Honest when stopped: raises BrainError instead of inventing a
        number. Uses the engine's own usage counts when reported.
        """
        if not self.is_running():
            raise BrainError(
                "ULTRON Brain is not running, Sir, so there is nothing "
                "to benchmark. Start it on the Brain page first.")
        model_id = self._running_model
        payload = {"model": model_id,
                   "messages": [{"role": "user", "content": prompt}],
                   "max_tokens": 64, "temperature": 0, "stream": False}
        started = time.monotonic()
        try:
            with _http_client(180, self.transport) as client:
                r = client.post(self.base_url + "/v1/chat/completions",
                                json=payload)
                r.raise_for_status()
                data = r.json()
        except Exception as e:
            raise BrainError(f"Benchmark request failed: {e}")
        elapsed = time.monotonic() - started
        usage = data.get("usage") or {}
        tokens = usage.get("completion_tokens")
        reply = ""
        try:
            reply = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            reply = ""
        if not isinstance(tokens, int) or tokens <= 0:
            tokens = len(reply.split()) or None
        return {"ok": True, "model": model_id,
                "engine": self._engine_active or self._engine_pref,
                "engine_preference": self._engine_pref,
                "tokens": tokens,
                "elapsed_ms": int(elapsed * 1000),
                "tokens_per_second": (round(tokens / elapsed, 2)
                                      if tokens and elapsed > 0 else None),
                "reply_preview": reply[:200]}

    def _wait_healthy(self, proc=None, model_id=None,
                      variant=None, timeout=180):
        """Poll /health until the engine is ready, exits, or is stopped.

        Captures its own process object: a Stop/restart must not let a
        stale health thread overwrite the new state with an error.
        After ``timeout`` it warns in status but KEEPS polling (and
        stays 'starting') instead of pretending the brain is running.
        """
        proc = proc if proc is not None else self._process
        deadline = time.time() + timeout
        warned = False
        while True:
            if proc is None or self._process is not proc:
                return  # stopped or replaced; not an error
            if proc.poll() is not None:
                with self._lock:
                    if self._process is not proc:
                        return
                    # GPU engine died while loading (driver/Vulkan
                    # problem): fall back to the CPU engine once,
                    # with the reason visible in status. Never loop:
                    # the fallback spawn is variant="cpu".
                    if variant == "gpu" and model_id \
                            and self.find_binary("cpu") is not None:
                        self._engine_message = (
                            "GPU (Vulkan) engine failed to start "
                            f"(exit code {proc.returncode}), so ULTRON "
                            "Brain fell back to the CPU engine. It "
                            "will be slower; check "
                            f"{self.log_path} for the GPU error.")
                        self._process = None
                        self._starting = False
                        try:
                            self._spawn_locked(model_id, "cpu")
                        except BrainError:
                            pass  # recorded in _last_error already
                        return
                    self._starting = False
                    self._engine_active = None
                    self._last_error = (
                        "ULTRON Brain engine stopped while loading "
                        "the model (exit code "
                        f"{proc.returncode}). Press Start to retry; "
                        f"if it keeps failing, check {self.log_path}."
                        f"\nLast log lines:\n"
                        f"{self._log_tail() or '(empty log)'}")
                return
            try:
                with httpx.Client(timeout=2, trust_env=False) as client:
                    r = client.get(self.base_url + "/health")
                if r.status_code == 200:
                    with self._lock:
                        if self._process is proc:
                            self._starting = False
                            self._last_error = ""
                    return
            except Exception:
                pass
            if not warned and time.time() >= deadline:
                warned = True
                with self._lock:
                    if self._process is proc:
                        self._last_error = (
                            "ULTRON Brain is taking very long to load "
                            f"(over {int(timeout // 60)} minutes). It is "
                            "still loading — on a slow PC this can take "
                            "a while. Check the Brain page again "
                            f"shortly. Log: {self.log_path}\n"
                            f"Last log lines:\n"
                            f"{self._log_tail() or '(empty log)'}")
            time.sleep(1)

    def _log_tail(self, lines=20):
        """Last lines of logs/brain.log (legacy brain-server.log as a
        fallback for pre-existing installs). '' when there is no log."""
        for path in (self.log_path, self._legacy_log_path):
            try:
                with open(path, "rb") as fh:
                    fh.seek(0, os.SEEK_END)
                    size = fh.tell()
                    fh.seek(max(0, size - 65536))
                    text = fh.read().decode("utf-8", errors="replace")
            except OSError:
                continue
            tail = "\n".join(text.strip().splitlines()[-lines:])
            if tail:
                return tail
        return ""

    def _stop_locked(self):
        proc = self._process
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                if platform.system() == "Windows":
                    subprocess.run(
                        ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        capture_output=True, timeout=15)
                else:
                    proc.kill()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        self._process = None
        self._starting = False
        self._engine_active = None
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except OSError:
                pass
            self._log_fh = None

    def stop(self):
        with self._lock:
            was = self._running_model
            self._pending_start_model = None
            self._stop_locked()
            self._last_error = ""
            # Keep _running_model so status can say "stopped" (not "ready").
            if was:
                self._running_model = was
        return self.status()

class _DownloadCancelled(Exception):
    pass


# Singleton used by providers/routes. Tests may replace .manager or pass a
# BrainManager with a temp root + MockTransport.
manager = BrainManager()
