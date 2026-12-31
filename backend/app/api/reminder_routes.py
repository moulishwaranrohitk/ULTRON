"""Reminders API (ULTRON v0.6.0)."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core import reminders as reminder_core
from ..db import get_db
from ..security.permissions import audit

router = APIRouter()


class ReminderIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    due_at: Optional[str] = None       # ISO 8601
    in_minutes: Optional[float] = None
    call_on_due: bool = False


@router.get("/api/reminders")
def list_reminders(include_done: bool = False,
                   db: Session = Depends(get_db)):
    reminder_core.check_due_reminders(db)
    return [reminder_core.serialize_reminder(r)
            for r in reminder_core.list_reminders(
                db, include_done=include_done)]


@router.post("/api/reminders", status_code=201)
def create_reminder(body: ReminderIn, db: Session = Depends(get_db)):
    if body.due_at:
        try:
            due = datetime.fromisoformat(
                body.due_at.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(400, "due_at must be ISO 8601, Sir.")
        if due.tzinfo is None:
            due = due.replace(tzinfo=datetime.now().astimezone().tzinfo)
    elif body.in_minutes is not None:
        if not (0 < body.in_minutes <= 7 * 24 * 60):
            raise HTTPException(400, "in_minutes out of range, Sir.")
        due = datetime.now(timezone.utc) + timedelta(
            minutes=body.in_minutes)
    else:
        raise HTTPException(
            400, "Give due_at (ISO) or in_minutes, Sir.")
    row = reminder_core.create_reminder(
        db, body.text, due, call_on_due=body.call_on_due)
    audit(db, "reminder.create", f"#{row.id} {row.text[:80]}")
    return reminder_core.serialize_reminder(row)


@router.delete("/api/reminders/{reminder_id}")
def delete_reminder(reminder_id: int, db: Session = Depends(get_db)):
    row = reminder_core.cancel_reminder(db, reminder_id)
    if row is None:
        raise HTTPException(404, "Reminder not found, Sir.")
    audit(db, "reminder.cancel", f"#{reminder_id}")
    return {"ok": True, "reminder": reminder_core.serialize_reminder(row)}


@router.get("/api/reminders/due")
def due_reminders(peek: bool = Query(False),
                  db: Session = Depends(get_db)):
    """Announcement queue for the pet/HUD: due reminders not yet
    announced. Consumes them unless ?peek=true."""
    rows = reminder_core.due_announcements(db, peek=peek)
    return {"due": [reminder_core.serialize_reminder(r) for r in rows]}
