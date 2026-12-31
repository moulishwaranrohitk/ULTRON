"""Text-to-speech via edge-tts (Microsoft Edge neural voices).

No API key, but it DOES need internet: synthesis happens on Microsoft's
speech service. The brain/chat stay offline; only the spoken voice uses
the network. Callers must fall back gracefully (browser speechSynthesis
in the UI, silence in the pet) when this raises TTSUnavailable.

edge_tts is imported lazily and optionally: if the package is missing or
broken on some Python version, the backend still starts and /api/tts
returns a clear 503 instead of crashing ULTRON.
"""
import hashlib
import os
import re
from pathlib import Path

from ..config import PROJECT_ROOT

# Allowlist only. Ryan is the Jarvis-like British masculine default Sir
# asked for; Valluvar/Pallavi are the ta-IN neural voices for Tamil.
VOICES = {
    "en-GB-RyanNeural": {"label": "Ryan — British, masculine (recommended)",
                         "lang": "en-GB", "tamil": False},
    "en-GB-ThomasNeural": {"label": "Thomas — British, masculine",
                           "lang": "en-GB", "tamil": False},
    "en-GB-SoniaNeural": {"label": "Sonia — British, feminine",
                          "lang": "en-GB", "tamil": False},
    "ta-IN-ValluvarNeural": {"label": "Valluvar — Tamil, masculine",
                             "lang": "ta-IN", "tamil": True},
    "ta-IN-PallaviNeural": {"label": "Pallavi — Tamil, feminine",
                            "lang": "ta-IN", "tamil": True},
}
DEFAULT_VOICE = "en-GB-RyanNeural"
TAMIL_VOICE = "ta-IN-ValluvarNeural"
MAX_TEXT_CHARS = 1200
CACHE_MAX_BYTES = 50 * 1024 * 1024
CACHE_MAX_FILES = 200

_TAMIL_RE = re.compile(r"[\u0b80-\u0bff]")


class TTSUnavailable(Exception):
    """Voice synthesis could not be done; message is user-safe."""


def has_tamil(text):
    return bool(_TAMIL_RE.search(text or ""))


def clean_text(text, cap=MAX_TEXT_CHARS):
    """Strip markdown/chat decoration and cap length at a sentence edge."""
    t = text or ""
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)      # [label](url)
    t = re.sub(r"https?://\S+", "", t)                   # bare URLs
    t = re.sub(r"[*_`#>]+", "", t)                       # markdown marks
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.MULTILINE)
    t = " ".join(t.split())
    if len(t) > cap:
        cut = t[:cap]
        for sep in (". ", "! ", "? ", "। "):
            idx = cut.rfind(sep)
            if idx > cap // 2:
                cut = cut[:idx + 1]
                break
        t = cut.strip()
    return t


def choose_voice(text, requested=None, saved=None):
    """Pick the voice for a reply.

    Explicit request wins (validated by the caller). Tamil-script text
    uses a Tamil voice (the saved one if Sir picked a Tamil voice, else
    Valluvar) because British voices cannot read Tamil script. Otherwise
    Sir's saved voice, else Ryan.
    """
    if requested:
        return requested
    if has_tamil(text):
        if saved in VOICES and VOICES[saved]["tamil"]:
            return saved
        return TAMIL_VOICE
    if saved in VOICES:
        return saved
    return DEFAULT_VOICE


def cache_dir():
    override = os.environ.get("ULTRON_TTS_CACHE")
    return Path(override) if override else PROJECT_ROOT / "logs" / "tts-cache"


def _cache_path(text, voice):
    key = hashlib.sha256(f"{voice}\n{text}".encode("utf-8")).hexdigest()
    return cache_dir() / f"{key}.mp3"


def _prune_cache(directory):
    try:
        files = sorted(directory.glob("*.mp3"),
                       key=lambda p: p.stat().st_mtime)
    except OSError:
        return
    total = 0
    for f in files:
        try:
            total += f.stat().st_size
        except OSError:
            pass
    while files and (len(files) > CACHE_MAX_FILES or total > CACHE_MAX_BYTES):
        victim = files.pop(0)
        try:
            total -= victim.stat().st_size
            victim.unlink()
        except OSError:
            break


async def synthesize(text, voice):
    """Real edge-tts synthesis -> MP3 bytes. Raises TTSUnavailable."""
    try:
        import edge_tts
    except Exception as e:
        raise TTSUnavailable(
            "Voice package (edge-tts) is not installed in the backend, "
            f"Sir. Restart ULTRON so the launcher installs it. ({e})")
    try:
        communicate = edge_tts.Communicate(text, voice)
        chunks = []
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                chunks.append(chunk["data"])
    except TTSUnavailable:
        raise
    except Exception as e:
        raise TTSUnavailable(
            "I could not reach the Microsoft voice service, Sir — "
            "edge-tts needs internet for the spoken voice (chat and the "
            f"brain still work offline). ({type(e).__name__}: {e})")
    audio = b"".join(chunks)
    if not audio:
        raise TTSUnavailable(
            "The voice service returned no audio, Sir. "
            "Check the internet connection and try again.")
    return audio


async def synthesize_cached(text, voice, synth_fn=None):
    """Cache-first synthesis. synth_fn is injectable for tests."""
    path = _cache_path(text, voice)
    try:
        if path.is_file() and path.stat().st_size > 0:
            return path.read_bytes()
    except OSError:
        pass
    audio = await (synth_fn or synthesize)(text, voice)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(audio)
        _prune_cache(path.parent)
    except OSError:
        pass  # cache is an optimisation, never a failure
    return audio


def list_voices():
    return [{"id": vid, "label": meta["label"], "lang": meta["lang"],
             "tamil": meta["tamil"], "default": vid == DEFAULT_VOICE}
            for vid, meta in VOICES.items()]
