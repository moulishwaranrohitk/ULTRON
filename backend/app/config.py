"""Configuration. Secrets come ONLY from backend/.env or environment vars."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")

VERSION = "0.7.0"


def db_url() -> str:
    url = os.environ.get("ULTRON_DB_URL")
    if url:
        return url
    return f"sqlite:///{(BACKEND_DIR / 'ultron.db').as_posix()}"


def default_workspace() -> str:
    return os.environ.get("ULTRON_WORKSPACE") or str(PROJECT_ROOT)


def env_key(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def screenshot_width() -> int:
    """Max width (px) for screenshots sent to vision models / the UI.

    Default stays 1280 (reviewed v0.5.1): dropping to 1152 would cut
    pixels ~19% but most vision providers resize/tile internally, so
    the latency saving is unreliable, while small buttons/text on a
    1920px screen get harder to locate (scale 0.60 vs 0.67) and a
    misclick costs a whole extra vision round-trip. Speed comes from
    direct actions + batching instead. ULTRON_SCREENSHOT_WIDTH can
    still override for experiments.
    """
    try:
        return max(320, min(3840, int(os.environ.get("ULTRON_SCREENSHOT_WIDTH") or 1280)))
    except ValueError:
        return 1280


def env_operator_mode() -> str:
    mode = (os.environ.get("ULTRON_OPERATOR_MODE") or "ask").strip().lower()
    return mode if mode in ("ask", "auto") else "ask"


def env_operator_max_steps() -> int:
    try:
        return max(1, min(100, int(os.environ.get("ULTRON_OPERATOR_MAX_STEPS") or 25)))
    except ValueError:
        return 25


def env_vision_model() -> str:
    return (os.environ.get("ULTRON_VISION_MODEL") or "").strip()
