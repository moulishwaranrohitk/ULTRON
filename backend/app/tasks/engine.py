"""Task engine: plan -> (approval gate) -> execute -> verify, with one retry
on recoverable failure. Execution is synchronous so simple tasks finish promptly."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ..agents.registry import RecoverableError, execute_agent
from ..core.events import manager
from ..memory.store import current_settings
from ..models import Task
from ..security.permissions import audit, destructive_keyword, resolve_inside

TERMINAL = {"Completed", "Failed", "Cancelled"}
RUN_TESTS_RE = re.compile(r"(?i)\b(run (the )?tests?|pytest|npm test)\b")


def iso(dt):
    return dt.isoformat() if dt else None


def serialize_task(t):
    try:
        steps = json.loads(t.steps_json or "[]")
    except ValueError:
        steps = []
    return {"id": t.id, "title": t.title, "description": t.description or "",
            "agent": t.agent, "status": t.status, "progress": t.progress,
            "steps": steps, "result": t.result or "",
            "created_at": iso(t.created_at), "updated_at": iso(t.updated_at)}


def _set_steps(db, task, steps):
    task.steps_json = json.dumps(steps)
    db.commit()
    manager.broadcast({"type": "task_update", "task": serialize_task(task)})


def _plan(agent):
    return [{"name": "Plan task", "status": "pending", "detail": f"Agent: {agent}"},
            {"name": "Execute", "status": "pending", "detail": ""},
            {"name": "Verify result", "status": "pending", "detail": ""}]


def approval_reason(task, payload):
    text = f"{task.title} {task.description or ''}"
    if task.agent == "coding" and RUN_TESTS_RE.search(text):
        return "Running tests executes code, so it needs your approval first."
    kw = destructive_keyword(text)
    if kw:
        return f"This looks destructive/sensitive (keyword: '{kw}') and needs your approval first."
    return None


def create_task(db, title, description="", agent="general", payload=None, execute=True):
    payload = payload or {}
    task = Task(title=title, description=description or "", agent=agent or "general",
                status="Planning", progress=10, steps_json=json.dumps(_plan(agent or "general")),
                payload_json=json.dumps(payload))
    db.add(task)
    db.commit()
    db.refresh(task)
    audit(db, "task.create", f"#{task.id} [{task.agent}] {task.title}")
    steps = _plan(task.agent)
    steps[0].update(status="completed", detail=f"Planned for agent '{task.agent}'")
    reason = approval_reason(task, payload)
    if reason:
        task.status = "Waiting for approval"
        task.progress = 25
        task.result = reason
        steps[1].update(status="pending", detail="Waiting for your approval")
        _set_steps(db, task, steps)
        audit(db, "task.waiting_approval", f"#{task.id} {reason}")
        return task
    _set_steps(db, task, steps)
    if execute:
        execute_task(db, task)
    return task


def execute_task(db, task):
    steps = json.loads(task.steps_json or "[]") or _plan(task.agent)
    payload = json.loads(task.payload_json or "{}")
    task.status = "Running"
    task.progress = 50
    steps[1].update(status="running", detail=f"Running {task.agent} agent")
    _set_steps(db, task, steps)
    text = task.description or task.title
    # Agent-run tasks carry the raw input in description; plain tasks use title+description.
    if payload.get("input"):
        text = payload["input"]
    last_error = None
    for attempt in (1, 2):
        try:
            result = execute_agent(db, task.agent, text, payload)
            steps[1].update(status="completed",
                            detail="Done" + (" (after 1 retry)" if attempt == 2 else ""))
            steps[2].update(status="completed" if result else "failed",
                            detail="Result produced" if result else "Empty result")
            task.result = result or ""
            task.status = "Completed" if result else "Failed"
            task.progress = 100
            _set_steps(db, task, steps)
            audit(db, "task.completed", f"#{task.id} {task.title}")
            return task
        except RecoverableError as e:
            last_error = e
            if attempt == 1:
                steps[1].update(status="running", detail=f"Recoverable failure, retrying: {e}")
                _set_steps(db, task, steps)
                continue
        except Exception as e:  # honest failure, no fake success
            last_error = e
            break
    steps[1].update(status="failed", detail=str(last_error))
    steps[2].update(status="failed", detail="Nothing to verify")
    task.result = f"Failed: {last_error}"
    task.status = "Failed"
    task.progress = 100
    _set_steps(db, task, steps)
    audit(db, "task.failed", f"#{task.id} {last_error}")
    return task


def _run_approved_tests(db, task, payload):
    text = f"{task.title} {task.description or ''} {payload.get('input', '')}".lower()
    settings = current_settings(db)
    root = Path(settings["workspace_root"]).resolve()
    cwd = resolve_inside(str(root), payload.get("path") or ".") or root
    if "npm" in text:
        npm = shutil.which("npm")
        if not npm:
            return False, "Approved, but npm was not found on this machine, so tests could not run."
        cmd = [npm, "test"]
    else:
        cmd = [sys.executable, "-m", "pytest", "-q"]
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return False, f"Test command timed out after 180s: {' '.join(cmd)}"
    output = (proc.stdout + "\n" + proc.stderr).strip()[-4000:]
    return proc.returncode == 0, f"$ {' '.join(cmd)} (in {cwd})\nexit code {proc.returncode}\n{output}"


def _run_approved_delete(db, task):
    text = f"{task.title} {task.description or ''}"
    m = re.search(r"(?i)delete\s+(?:the\s+)?(?:file\s+)?[\"']?([^\s\"']+)", text)
    if not m:
        return None
    settings = current_settings(db)
    target = resolve_inside(settings["workspace_root"], m.group(1).strip(".,"))
    if target is None:
        return False, f"Approved, but '{m.group(1)}' is outside the workspace, so I refused to delete it."
    if target.is_dir():
        return False, f"Approved, but '{target}' is a folder; I only delete single files after approval."
    if not target.is_file():
        return False, f"Approved, but no file exists at '{target}', so nothing was deleted."
    target.unlink()
    return True, f"Deleted file: {target}"


def approve_task(db, task):
    payload = json.loads(task.payload_json or "{}")
    audit(db, "task.approve", f"#{task.id} {task.title}")
    text = f"{task.title} {task.description or ''} {payload.get('input', '')}"
    if task.agent == "coding" and RUN_TESTS_RE.search(text):
        ok, result = _run_approved_tests(db, task, payload)
        _finish(db, task, ok, result)
        return task
    if destructive_keyword(text) == "delete":
        outcome = _run_approved_delete(db, task)
        if outcome is not None:
            _finish(db, task, outcome[0], outcome[1])
            return task
    if destructive_keyword(text):
        _finish(db, task, True,
                "Approved by you. However, I could not parse a concrete safe action from this "
                "task (for example an exact file path inside the workspace), so nothing was "
                "executed. Re-create the task with the exact target if you want me to act.")
        return task
    return execute_task(db, task)


def _finish(db, task, ok, result):
    steps = json.loads(task.steps_json or "[]") or _plan(task.agent)
    steps[1].update(status="completed" if ok else "failed", detail="Approved action executed")
    steps[2].update(status="completed" if ok else "failed", detail="Verified outcome")
    task.result = result
    task.status = "Completed" if ok else "Failed"
    task.progress = 100
    _set_steps(db, task, steps)
    audit(db, "task.completed" if ok else "task.failed", f"#{task.id} {result[:200]}")
