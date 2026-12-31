"""Voice routes: POST /api/tts (edge-tts neural voice), GET /api/tts/voices.

edge-tts needs internet (Microsoft speech service, no API key). When it is
unreachable this returns 503 with a clear message and the UI falls back to
the browser's built-in speechSynthesis; the pet stays silent. Chat and the
brain are unaffected either way.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..memory.store import current_settings
from ..schemas import TTSIn
from ..security.permissions import audit
from ..voice import tts

router = APIRouter()


@router.get("/api/tts/voices")
def tts_voices():
    return {"voices": tts.list_voices(), "default": tts.DEFAULT_VOICE,
            "needs_internet": True}


@router.post("/api/tts")
async def synthesize(body: TTSIn, db: Session = Depends(get_db)):
    text = tts.clean_text(body.text)
    if not text:
        raise HTTPException(400, "Nothing to speak, Sir — the text was empty "
                                 "after removing markdown.")
    if body.voice is not None and body.voice not in tts.VOICES:
        raise HTTPException(
            400, f"Unknown voice '{body.voice}', Sir. Allowed: "
                 + ", ".join(tts.VOICES))
    settings = current_settings(db)
    voice = tts.choose_voice(text, requested=body.voice,
                             saved=settings.get("tts_voice"))
    try:
        audio = await tts.synthesize_cached(text, voice)
    except tts.TTSUnavailable as e:
        raise HTTPException(503, str(e))
    audit(db, "tts", f"voice={voice} chars={len(text)}")
    return Response(content=audio, media_type="audio/mpeg",
                    headers={"X-ULTRON-Voice": voice,
                             "Cache-Control": "private, max-age=86400"})
