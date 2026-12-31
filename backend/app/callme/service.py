"""Call Me service: settings, guards (quiet hours / daily cap),
background calls, triggers. Auto-triggers default OFF; a direct
"call me" from Sir always works when configured (guards apply to
automatic triggers, not to Sir asking)."""
import threading
from datetime import datetime, time, timezone

from ..memory.store import get_setting, set_setting
from ..models import CallMeActivity
from ..security.permissions import audit
from . import client as callme_client
from .client import CallMeError

# Injectable seam for tests: factory() -> AgentringClient-like object.
CLIENT_FACTORY = None


def _client():
    if CLIENT_FACTORY is not None:
        return CLIENT_FACTORY()
    return callme_client.AgentringClient()


def callme_settings(db):
    def _bool(key, default=False):
        raw = get_setting(db, key, "true" if default else "false")
        return str(raw).strip().lower() in ("1", "true", "yes", "on")

    try:
        max_calls = int(get_setting(db, "callme_max_calls_per_day", "5"))
    except ValueError:
        max_calls = 5
    return {
        "enabled": _bool("callme_enabled", False),
        "quiet_start": get_setting(db, "callme_quiet_start", "22:00"),
        "quiet_end": get_setting(db, "callme_quiet_end", "07:00"),
        "max_calls_per_day": max(0, min(50, max_calls)),
        "armed_completion_call": _bool("callme_armed_completion", False),
    }


def save_callme_settings(db, values):
    if "enabled" in values and values["enabled"] is not None:
        set_setting(db, "callme_enabled",
                    "true" if values["enabled"] else "false")
    for key, setting in (("quiet_start", "callme_quiet_start"),
                         ("quiet_end", "callme_quiet_end")):
        if values.get(key):
            _parse_hhmm(values[key])  # validate
            set_setting(db, setting, values[key])
    if values.get("max_calls_per_day") is not None:
        set_setting(db, "callme_max_calls_per_day",
                    str(max(0, min(50, int(values["max_calls_per_day"])))))
    if values.get("armed_completion_call") is not None:
        set_setting(db, "callme_armed_completion",
                    "true" if values["armed_completion_call"] else "false")
    return callme_settings(db)


def _parse_hhmm(value):
    parts = str(value or "").strip().split(":")
    if len(parts) != 2:
        raise ValueError("quiet hours must be HH:MM")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("quiet hours must be HH:MM")
    return time(hour, minute)


def in_quiet_hours(settings, now=None):
    try:
        start = _parse_hhmm(settings["quiet_start"])
        end = _parse_hhmm(settings["quiet_end"])
    except (ValueError, KeyError):
        return False
    if start == end:
        return False
    current = (now or datetime.now().astimezone()).time()
    if start < end:
        return start <= current < end
    return current >= start or current < end  # wraps midnight


def calls_today(db, now=None):
    today = (now or datetime.now().astimezone()).date()
    count = 0
    for row in db.query(CallMeActivity).filter(
            CallMeActivity.kind == "call").all():
        created = row.created_at
        if created is None:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created.astimezone().date() == today \
                and row.state in ("pending", "done"):
            count += 1
    return count


def trigger_guard(db, settings=None, now=None):
    """(allowed, reason) for AUTOMATIC triggers only."""
    settings = settings or callme_settings(db)
    if not callme_client.configured() and CLIENT_FACTORY is None:
        return False, "not_configured"
    if not settings["enabled"]:
        return False, "disabled"
    if in_quiet_hours(settings, now=now):
        return False, "quiet_hours"
    if calls_today(db, now=now) >= settings["max_calls_per_day"]:
        return False, "daily_cap"
    return True, ""


def last_call(db):
    row = db.query(CallMeActivity).filter(
        CallMeActivity.kind == "call").order_by(
            CallMeActivity.id.desc()).first()
    if row is None:
        return None
    created = row.created_at
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return {"id": row.id, "state": row.state,
            "at": created.isoformat() if created else None,
            "reason": row.reason or "",
            "transcript": row.transcript or None,
            "detail": row.detail or ""}


def status(db):
    settings = callme_settings(db)
    return {"configured": callme_client.configured()
            or CLIENT_FACTORY is not None,
            "enabled": settings["enabled"],
            "quiet_hours": {"start": settings["quiet_start"],
                            "end": settings["quiet_end"],
                            "active_now": in_quiet_hours(settings)},
            "max_calls_per_day": settings["max_calls_per_day"],
            "calls_today": calls_today(db),
            "armed_completion_call": settings["armed_completion_call"],
            "last_call": last_call(db),
            "attribution": callme_client.ATTRIBUTION}


def send_message(db, text):
    if not callme_client.configured() and CLIENT_FACTORY is None:
        raise CallMeError(
            "Call Me is not set up yet, Sir: run setup-agentring.bat "
            "to save your agentring API key into backend/.env. "
            "Never paste the key in chat.", code="not_configured")
    client = _client()
    client.initialize()
    result = client.send_message(text)
    row = CallMeActivity(kind="message", state="done",
                         reason=callme_client.clean_outgoing(text, 500),
                         detail=str(result)[:500],
                         finished_at=datetime.now(timezone.utc))
    db.add(row)
    db.commit()
    audit(db, "callme.message", f"chars={len(str(text or ''))}")
    return {"ok": True, "result": str(result)[:1000]}


def start_call(db, reason, context=None, urgent=None, background=True,
               session_factory=None):
    """Start a phone call. Returns immediately with the activity row
    id; the blocking MCP call runs on a daemon thread and stores the
    transcript. Failed/missed calls attempt a send_message fallback."""
    if not callme_client.configured() and CLIENT_FACTORY is None:
        raise CallMeError(
            "Call Me is not set up yet, Sir: run setup-agentring.bat "
            "to save your agentring API key into backend/.env. "
            "Never paste the key in chat.", code="not_configured")
    row = CallMeActivity(
        kind="call", state="pending",
        reason=callme_client.clean_outgoing(reason, 500))
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, "callme.call_start", f"activity={row.id}")
    if session_factory is None:
        from ..db import SessionLocal
        session_factory = SessionLocal

    def _run():
        session = session_factory()
        try:
            activity = session.get(CallMeActivity, row.id)
            try:
                client = _client()
                client.initialize()
                transcript = client.call(reason, context=context,
                                         urgent=urgent,
                                         caller_name="ULTRON")
                activity.state = "done"
                activity.transcript = str(transcript or "")[:8000]
            except Exception as e:
                activity.state = "failed"
                activity.detail = str(e)[:500]
                # Fallback note so Sir still hears about it.
                try:
                    client = _client()
                    client.initialize()
                    client.send_message(
                        "ULTRON tried to call you, Sir, but the call "
                        f"failed: {str(e)[:200]}. Reason: "
                        f"{callme_client.clean_outgoing(reason, 200)}")
                    activity.detail += " (fallback message sent)"
                except Exception:
                    activity.detail += " (fallback message also failed)"
            activity.finished_at = datetime.now(timezone.utc)
            session.commit()
        finally:
            session.close()

    if background:
        threading.Thread(target=_run, daemon=True,
                         name="ultron-callme").start()
    else:
        _run()
        db.refresh(row)
    return {"ok": True, "activity_id": row.id, "state": row.state,
            "message": "Calling you now, Sir."}


# ---------------------------------------------------------------- triggers
def maybe_trigger_call(db, reason, context=None, now=None):
    """Automatic trigger: only when enabled + not quiet + under cap.
    Returns (started_bool, guard_reason_or_activity)."""
    allowed, why = trigger_guard(db, now=now)
    if not allowed:
        return False, why
    result = start_call(db, reason, context=context)
    return True, result


def arm_completion_call(db, armed=True):
    set_setting(db, "callme_armed_completion",
                "true" if armed else "false")
    return armed


def completion_call_if_armed(db, summary=""):
    """Call once when work completes, then disarm. Wired into the
    Operator run completion path; safe no-op when not armed."""
    settings = callme_settings(db)
    if not settings["armed_completion_call"]:
        return False, "not_armed"
    arm_completion_call(db, armed=False)
    return maybe_trigger_call(
        db, "ULTRON finished the work Sir asked for.",
        context=summary or None)


def maybe_trigger_message(db, text, now=None):
    """Automatic message trigger (e.g. Operator approval needed):
    same enabled/quiet-hours guards; daily call cap does not apply
    to messages. Returns (sent, reason)."""
    settings = callme_settings(db)
    if not callme_client.configured() and CLIENT_FACTORY is None:
        return False, "not_configured"
    if not settings["enabled"]:
        return False, "disabled"
    if in_quiet_hours(settings, now=now):
        return False, "quiet_hours"
    try:
        send_message(db, text)
        return True, ""
    except Exception as e:
        return False, str(e)[:200]
