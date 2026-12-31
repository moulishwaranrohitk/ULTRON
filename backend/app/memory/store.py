"""Memory + settings persistence helpers."""
import json

from ..config import (default_workspace, env_operator_max_steps,
                      env_operator_mode, env_vision_model)
from ..models import Memory, Setting

# New installs default to the built-in free brain; until it is downloaded
# ULTRON runs in clearly labelled local-demo mode. Existing saved
# settings are untouched.
DEFAULT_PROVIDER = "ultron-brain"
DEFAULT_MODEL = "qwen2.5-vl-3b"


def get_setting(db, key, default=""):
    row = db.get(Setting, key)
    return row.value if row and row.value else default


def set_setting(db, key, value):
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    db.commit()


def effective_operator_provider(settings):
    """Operator provider actually used.

    Empty ``operator_provider`` means "same as the chat provider" — the
    pre-v0.5 behaviour, so existing installs keep working unchanged.
    Setting it (e.g. "gemini") lets Chat stay on the local ULTRON Brain
    while Operator vision uses a fast cloud model.
    """
    return (settings.get("operator_provider") or "").strip() or settings["provider"]


def current_settings(db):
    mode = get_setting(db, "operator_mode", env_operator_mode())
    if mode not in ("ask", "auto"):
        mode = "ask"
    try:
        max_steps = int(get_setting(db, "operator_max_steps",
                                    str(env_operator_max_steps())))
    except (TypeError, ValueError):
        max_steps = env_operator_max_steps()
    provider = get_setting(db, "provider", DEFAULT_PROVIDER)
    operator_provider = get_setting(db, "operator_provider", "")
    # Brain auto-start on backend startup: default ON (existing installs
    # have no row yet); only an explicit off value disables it.
    autostart_raw = get_setting(db, "brain_autostart", "true").strip().lower()
    brain_autostart = autostart_raw not in ("0", "false", "no", "off", "")
    # Last provider proof tests (JSON written by the test endpoints;
    # never contains any key): provider_last_tests is one settings
    # JSON dict {provider_id: result}. The older gemini_last_test row
    # is still read (and kept in sync on write) so existing installs
    # keep their Gemini proof. Corrupt values read as empty/None.
    def _json_dict(raw):
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None

    provider_last_tests = {}
    parsed_tests = _json_dict(get_setting(db, "provider_last_tests", ""))
    if parsed_tests:
        provider_last_tests = {k: v for k, v in parsed_tests.items()
                               if isinstance(v, dict)}
    # An explicitly emptied gemini_last_test row means "cleared": do
    # not resurrect the proof from provider_last_tests.
    gemini_row = db.get(Setting, "gemini_last_test")
    if gemini_row is not None and not (gemini_row.value or "").strip():
        gemini_last_test = None
        provider_last_tests.pop("gemini", None)
    else:
        gemini_last_test = _json_dict(
            get_setting(db, "gemini_last_test", "")) \
            or provider_last_tests.get("gemini")
        if gemini_last_test and "gemini" not in provider_last_tests:
            provider_last_tests["gemini"] = gemini_last_test
    return {
        "provider": provider,
        "model": get_setting(db, "model", DEFAULT_MODEL),
        # "" = same as chat provider (backward compatible default).
        "operator_provider": operator_provider,
        "operator_provider_effective": operator_provider or provider,
        "workspace_root": get_setting(db, "workspace_root", default_workspace()),
        # "" means: use the selected provider's default vision model.
        "vision_model": get_setting(db, "vision_model", env_vision_model()),
        "operator_mode": mode,
        "operator_max_steps": max(1, min(100, max_steps)),
        # Neural voice (edge-tts) + mic recognition language. Validated
        # on save in api/routes.py against the voice allowlist.
        "brain_autostart": brain_autostart,
        # cpu (default) | gpu (llama.cpp Vulkan build + offload).
        "brain_engine": (get_setting(db, "brain_engine", "cpu")
                         if get_setting(db, "brain_engine", "cpu")
                         in ("cpu", "gpu") else "cpu"),
        "gemini_last_test": gemini_last_test,
        "provider_last_tests": provider_last_tests,
        "tts_voice": get_setting(db, "tts_voice", "en-GB-RyanNeural"),
        "speech_lang": (get_setting(db, "speech_lang", "en-IN")
                        if get_setting(db, "speech_lang", "en-IN")
                        in ("en-IN", "ta-IN") else "en-IN"),
        # v0.6.0 Opensky Bridge: which engine Sir last switched to.
        # Default ULTRON; switching never kills the other app.
        "active_engine": (get_setting(db, "active_engine", "ultron")
                          if get_setting(db, "active_engine", "ultron")
                          in ("ultron", "opensky") else "ultron"),
        # v0.6.0 weather: Sir's city once he names one ("" = unknown,
        # ULTRON asks instead of guessing his location).
        "weather_city": get_setting(db, "weather_city", ""),
    }


def list_memories(db):
    return db.query(Memory).order_by(Memory.id).all()


def save_memory(db, key, value):
    row = db.query(Memory).filter(Memory.key == key).first()
    if row:
        row.value = value
    else:
        row = Memory(key=key, value=value)
        db.add(row)
    db.commit()
    db.refresh(row)
    return row
