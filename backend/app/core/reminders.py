"""Reminders/timers (ULTRON v0.6.0): parser + DB helpers + due check.

EN / Tanglish / Tamil:
  "remind me to drink water at 7" / "at 7:30 pm" / "tomorrow at 9"
  "remind me in 20 minutes to stretch"
  "20 minutes-la stretch remind pannu" / "7 manikku call remind pannu"
  "20 நிமிடத்தில் தண்ணீர் குடி நினைவூட்டு" / "7 மணிக்கு ... நினைவூட்டு"
  "list reminders" / "reminders enna iruku" / "cancel reminder 3"
Times are Sir's local time; stored as timezone-aware UTC.
"""
import re
from datetime import datetime, timedelta, timezone

from ..models import Reminder

_LIST_EXACT = {
    "list reminders", "show reminders", "my reminders", "reminders",
    "reminders enna iruku", "reminders enna irukku",
    "enna reminders iruku", "நினைவூட்டல்கள் காட்டு",
    "நினைவூட்டல் என்ன இருக்கு",
}
_CANCEL_RES = [
    re.compile(r"^cancel\s+reminder\s+#?(\d+)$", re.I),
    re.compile(r"^reminder\s+#?(\d+)\s+cancel\s+pannu(?:nga)?$", re.I),
    re.compile(r"^நினைவூட்டல்\s+#?(\d+)\s+ரத்து\s+பண்ணு$"),
]
_IN_RES = [
    re.compile(r"^remind\s+me\s+in\s+(\d+)\s*(minutes?|mins?|hours?|hrs?|"
               r"seconds?|secs?)\s+(?:to\s+)?(.+)$", re.I),
    re.compile(r"^remind\s+me\s+(?:to\s+)?(.+?)\s+in\s+(\d+)\s*"
               r"(minutes?|mins?|hours?|hrs?|seconds?|secs?)$", re.I),
    re.compile(r"^(\d+)\s*(minutes?|mins?|hours?|nimisham|mani\s+neram)"
               r"(?:-la|-le|\s+la|\s+le)?\s+(.+?)\s+remind\s+pannu(?:nga)?$",
               re.I),
    re.compile(r"^(\d+)\s*(நிமிடத்தில்|நிமிடம்|மணி\s+நேரத்தில்)\s+"
               r"(.+?)\s+நினைவூட்டு$"),
]
_AT_RES = [
    re.compile(r"^remind\s+me\s+(?:to\s+)?(.+?)\s+(tomorrow\s+)?at\s+"
               r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", re.I),
    re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*mani(?:kku|ku)\s+"
               r"(.+?)\s+remind\s+pannu(?:nga)?$", re.I),
    re.compile(r"^(.+?)\s+(\d{1,2})(?::(\d{2}))?\s*mani(?:kku|ku)\s+"
               r"remind\s+pannu(?:nga)?$", re.I),
    re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*மணிக்கு\s+(.+?)\s+நினைவூட்டு$"),
    re.compile(r"^(.+?)\s+(\d{1,2})(?::(\d{2}))?\s*மணிக்கு\s+நினைவூட்டு$"),
]
_UNIT_SECONDS = {"second": 1, "seconds": 1, "sec": 1, "secs": 1,
                 "minute": 60, "minutes": 60, "min": 60, "mins": 60,
                 "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600,
                 "nimisham": 60, "mani neram": 3600,
                 "நிமிடத்தில்": 60, "நிமிடம்": 60,
                 "மணி நேரத்தில்": 3600}


def _clean_text(text):
    return " ".join(str(text or "").strip().strip("\"'").split()).strip(" .!")


def _at_datetime(now_local, hour, minute, ampm, tomorrow=False):
    hour = int(hour)
    minute = int(minute or 0)
    if hour > 23 or minute > 59:
        return None
    candidates = []
    if ampm:
        h = hour % 12 + (12 if ampm.lower() == "pm" else 0)
        candidates = [h]
    elif hour <= 12:
        candidates = [hour % 12, hour % 12 + 12]
    else:
        candidates = [hour]
    base = now_local.date() + timedelta(days=1 if tomorrow else 0)
    for h in candidates:
        when = datetime(base.year, base.month, base.day, h, minute,
                        tzinfo=now_local.tzinfo)
        if tomorrow or when > now_local:
            return when
    h = candidates[0]
    when = datetime(base.year, base.month, base.day, h, minute,
                    tzinfo=now_local.tzinfo) + timedelta(days=1)
    return when


def parse_reminder_command(text, now=None):
    """-> {"action": "create"|"list"|"cancel", ...} or None."""
    raw = " ".join((text or "").strip().split()).strip(" .!?")
    now_local = (now or datetime.now().astimezone())
    if now_local.tzinfo is None:
        now_local = now_local.replace(tzinfo=timezone.utc).astimezone()
    if raw.lower() in _LIST_EXACT:
        return {"action": "list"}
    for rx in _CANCEL_RES:
        m = rx.match(raw)
        if m:
            return {"action": "cancel", "id": int(m.group(1))}
    for i, rx in enumerate(_IN_RES):
        m = rx.match(raw)
        if not m:
            continue
        groups = m.groups()
        if i == 1:
            body, amount, unit = groups
        else:
            amount, unit, body = groups
        unit_key = " ".join(str(unit).lower().split())
        seconds = int(amount) * _UNIT_SECONDS.get(unit_key, 60)
        body = _clean_text(body)
        if not body or seconds <= 0 or seconds > 7 * 24 * 3600:
            return None
        due = now_local + timedelta(seconds=seconds)
        return {"action": "create", "text": body,
                "due_at": due.astimezone(timezone.utc)}
    for i, rx in enumerate(_AT_RES):
        m = rx.match(raw)
        if not m:
            continue
        g = m.groups()
        if i == 0:
            body, tomorrow, hour, minute, ampm = g
        elif i in (1, 3):
            hour, minute, body = g[0], g[1], g[-1]
            ampm = g[2] if i == 1 else None
            tomorrow = None
        else:
            body, hour, minute = g[0], g[1], g[2]
            ampm = g[3] if len(g) > 3 else None
            tomorrow = None
        body = _clean_text(body)
        due_local = _at_datetime(now_local, hour, minute, ampm,
                                 tomorrow=bool(tomorrow))
        if not body or due_local is None:
            return None
        return {"action": "create", "text": body,
                "due_at": due_local.astimezone(timezone.utc)}
    return None


# ---------------------------------------------------------------- DB helpers
def _aware(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def create_reminder(db, text, due_at, call_on_due=False):
    row = Reminder(text=_clean_text(text), due_at=_aware(due_at),
                   status="pending",
                   call_on_due=bool(call_on_due))
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_reminders(db, include_done=False):
    query = db.query(Reminder)
    if not include_done:
        query = query.filter(Reminder.status.in_(["pending", "due"]))
    return query.order_by(Reminder.due_at).all()


def cancel_reminder(db, reminder_id):
    row = db.get(Reminder, reminder_id)
    if row is None or row.status == "cancelled":
        return None
    row.status = "cancelled"
    db.commit()
    return row


def check_due_reminders(db, now=None):
    """Mark pending reminders past due as 'due'. Returns the newly
    due rows (scheduler + announcement queue share this)."""
    now = _aware(now or datetime.now(timezone.utc))
    newly = []
    for row in db.query(Reminder).filter(
            Reminder.status == "pending").all():
        if _aware(row.due_at) <= now:
            row.status = "due"
            newly.append(row)
    if newly:
        db.commit()
    return newly


def due_announcements(db, peek=False, now=None):
    """Due, not-yet-announced reminders for the pet/HUD to speak.
    Consumes them (announced_at set) unless peek=True."""
    check_due_reminders(db, now=now)
    rows = [r for r in db.query(Reminder).filter(
        Reminder.status == "due").order_by(Reminder.due_at).all()
        if r.announced_at is None]
    if rows and not peek:
        stamp = _aware(now or datetime.now(timezone.utc))
        for row in rows:
            row.announced_at = stamp
        db.commit()
    return rows


def serialize_reminder(row):
    due = _aware(row.due_at)
    return {"id": row.id, "text": row.text,
            "due_at": due.isoformat(),
            "due_local": due.astimezone().strftime("%Y-%m-%d %I:%M %p"),
            "status": row.status,
            "call_on_due": bool(getattr(row, "call_on_due", False)),
            "announced": row.announced_at is not None,
            "created_at": _aware(row.created_at).isoformat()
            if row.created_at else None}
