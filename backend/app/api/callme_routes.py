"""Call Me (agentring) API (ULTRON v0.6.0). The API key is never
returned; it lives only in backend/.env."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..callme import service
from ..callme.client import CallMeError
from ..db import get_db
from ..security.permissions import audit

router = APIRouter()


class ConfirmIn(BaseModel):
    confirm: bool = False


class CallIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    context: Optional[str] = Field(default=None, max_length=1500)
    urgent: Optional[bool] = None


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class CallMeSettingsIn(BaseModel):
    enabled: Optional[bool] = None
    quiet_start: Optional[str] = None
    quiet_end: Optional[str] = None
    max_calls_per_day: Optional[int] = Field(default=None, ge=0, le=50)
    armed_completion_call: Optional[bool] = None
    # Frontend aliases (Settings card)
    auto_call_enabled: Optional[bool] = None
    quiet_hours_start: Optional[str] = None
    quiet_hours_end: Optional[str] = None
    quiet_hours_enabled: Optional[bool] = None
    triggers: Optional[dict] = None
    task_completed: Optional[bool] = None
    approval_needed: Optional[bool] = None
    reminder_due: Optional[bool] = None
    quiet_hours: Optional[dict] = None


def _raise(error):
    status = {"not_configured": 409, "auth": 401, "bad_url": 400}.get(
        error.code, 502)
    raise HTTPException(status, str(error))


@router.get("/api/callme/status")
def callme_status(db: Session = Depends(get_db)):
    return service.status(db)


@router.get("/api/callme/settings")
def callme_settings_get(db: Session = Depends(get_db)):
    st = service.status(db)
    return {"settings": {
        "auto_call_enabled": st["enabled"],
        "quiet_hours_enabled": True,
        "quiet_hours_start": st["quiet_hours"]["start"],
        "quiet_hours_end": st["quiet_hours"]["end"],
        "quiet_hours": {"enabled": True,
                        "start": st["quiet_hours"]["start"],
                        "end": st["quiet_hours"]["end"]},
        "max_calls_per_day": st["max_calls_per_day"],
        "armed_completion_call": st["armed_completion_call"],
    }, **st}


@router.post("/api/callme/settings")
@router.put("/api/callme/settings")
def callme_settings(body: CallMeSettingsIn,
                    db: Session = Depends(get_db)):
    values = body.model_dump(exclude_none=True)
    if "enabled" not in values and "auto_call_enabled" in values:
        values["enabled"] = values["auto_call_enabled"]
    if "quiet_start" not in values and values.get("quiet_hours_start"):
        values["quiet_start"] = values["quiet_hours_start"]
    if "quiet_end" not in values and values.get("quiet_hours_end"):
        values["quiet_end"] = values["quiet_hours_end"]
    qh = values.get("quiet_hours") or {}
    if "quiet_start" not in values and qh.get("start"):
        values["quiet_start"] = qh["start"]
    if "quiet_end" not in values and qh.get("end"):
        values["quiet_end"] = qh["end"]
    try:
        saved = service.save_callme_settings(db, values)
    except ValueError as e:
        raise HTTPException(400, f"{e}, Sir (use HH:MM).")
    audit(db, "callme.settings",
          f"enabled={saved['enabled']} cap={saved['max_calls_per_day']}")
    return service.status(db)


@router.post("/api/callme/test-message")
def callme_test_message(body: Optional[ConfirmIn] = None,
                        db: Session = Depends(get_db)):
    if body is None or not body.confirm:
        raise HTTPException(
            400, "Sending a test message needs confirm=true, Sir.")
    try:
        result = service.send_message(
            db, "ULTRON Call Me test, Sir — messages are working.")
    except CallMeError as e:
        _raise(e)
    audit(db, "callme.test_message", "")
    return result


@router.post("/api/callme/message")
def callme_message(body: MessageIn, db: Session = Depends(get_db)):
    try:
        return service.send_message(db, body.text)
    except CallMeError as e:
        _raise(e)


@router.post("/api/callme/call")
def callme_call(body: CallIn, db: Session = Depends(get_db)):
    """Direct call: starts in the background, returns immediately.
    Poll GET /api/callme/status for state/transcript."""
    try:
        return service.start_call(db, body.reason, context=body.context,
                                  urgent=body.urgent)
    except CallMeError as e:
        _raise(e)
