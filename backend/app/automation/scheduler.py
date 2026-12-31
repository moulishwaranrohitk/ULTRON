"""Real background scheduler: checks every 30s and runs due automations."""
import asyncio
from datetime import datetime, timedelta, timezone

from ..db import SessionLocal
from ..memory.store import save_memory
from ..models import Automation, Task
from ..security.permissions import audit


def _aware(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def execute_automation(db, auto):
    """Run one automation now; returns a human-readable result string."""
    now = datetime.now(timezone.utc)
    if auto.action_type == "task":
        from ..tasks.engine import create_task
        title = (auto.payload or auto.name).strip() or auto.name
        task = create_task(db, title=title, description=auto.description or "",
                           agent="general")
        result = f"Created task #{task.id} '{task.title}' (status: {task.status})."
    elif auto.action_type == "memory_note":
        value = auto.payload or f"Automation '{auto.name}' ran at {now.isoformat()}"
        save_memory(db, f"automation:{auto.name}", value)
        result = f"Saved memory note 'automation:{auto.name}'."
    else:  # status_check
        total = db.query(Task).count()
        active = db.query(Task).filter(
            Task.status.in_(["Pending", "Planning", "Running", "Waiting for approval"])).count()
        result = f"Status check OK at {now.isoformat()}: {active} active / {total} total tasks."
    auto.last_run_at = now
    auto.next_run_at = now + timedelta(minutes=max(1, auto.schedule_minutes))
    auto.run_count = (auto.run_count or 0) + 1
    db.commit()
    audit(db, "automation.run", f"#{auto.id} {auto.name}: {result}")
    return result


async def scheduler_loop():
    while True:
        try:
            await asyncio.sleep(30)
            db = SessionLocal()
            try:
                now = datetime.now(timezone.utc)
                due = [a for a in db.query(Automation).filter(Automation.enabled.is_(True)).all()
                       if _aware(a.next_run_at) is None or _aware(a.next_run_at) <= now]
                for auto in due:
                    execute_automation(db, auto)
                # v0.6.0 reminders: mark due; optional Call Me phone
                # trigger (guarded: enabled + quiet hours + daily cap).
                try:
                    from ..core import reminders as reminder_core

                    for row in reminder_core.check_due_reminders(db):
                        audit(db, "reminder.due", f"#{row.id} {row.text[:80]}")
                        if getattr(row, "call_on_due", False):
                            from ..callme import service as callme_service

                            callme_service.maybe_trigger_call(
                                db, f"Reminder for Sir: {row.text}")
                except Exception:
                    pass
            finally:
                db.close()
        except asyncio.CancelledError:
            raise
        except Exception:
            continue  # keep the loop alive; failures surface via audit on next run
