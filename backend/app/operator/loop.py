"""Agent loop: screenshot -> plan -> (approval gate) -> act -> repeat.

Runs in a background thread per run; all state lives in SQLite so the API can
poll/pause/approve/reject. Only one active run at a time. A rejected step
stops the run. Approval waits time out after 15 minutes (run fails).

Speed (v0.5.1): a step may be a small batch of actions planned in one
vision call (one approval covers the batch; it stops at the first
failure), and goals that are fully determined by their words (search
YouTube/Google for X, open Notepad and type X, open an allowlisted
app/site) skip the screenshot+vision round-trip entirely. Per-step
planning_ms/duration_ms and a narration line are persisted so Sir (and
we) can see where time actually goes. This narrows the gap to
real-time computer-use agents; it is not parity with them.
"""
import hashlib
import io
import json
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, true

from ..brain import providers
from ..db import SessionLocal
from ..memory.store import current_settings, effective_operator_provider
from ..models import OperatorRun, OperatorStep
from ..security.permissions import redact
from ..tasks.engine import iso
from . import core, planner

APPROVAL_TIMEOUT_SECONDS = 15 * 60
POLL_SECONDS = 0.2
ACTIVE_STATUSES = ("running", "waiting_approval", "paused")
TERMINAL_STATUSES = ("completed", "failed", "stopped")
# Stored step screenshots are 960px JPEG thumbnails. Keep them only for
# recent history: the newest 20 runs and at most 7 days after a run's last
# activity. Run/step text history is never removed by this cleanup.
SCREENSHOT_RETENTION_DAYS = 7
SCREENSHOT_RETENTION_RUNS = 20

_threads = {}
_threads_lock = threading.Lock()


class RunConflict(Exception):
    """Another operator run is already active."""


# ---------------------------------------------------------------- serialisation
def serialize_step(step):
    try:
        params = json.loads(step.params_json or "{}")
    except ValueError:
        params = {}
    if isinstance(params, dict) and isinstance(params.get("actions"), list):
        actions = params["actions"]
    else:
        actions = [{"action": step.action, "params": params}]
    return {"id": step.id, "run_id": step.run_id, "idx": step.idx,
            "thought": step.thought or "", "action": step.action,
            "params": params, "actions": actions,
            "risk": step.risk, "risk_reason": step.risk_reason or "",
            "status": step.status, "result": step.result or "",
            "narration": getattr(step, "narration", "") or "",
            "duration_ms": getattr(step, "duration_ms", None),
            "planning_ms": getattr(step, "planning_ms", None),
            "screenshot_b64": step.screenshot_b64,
            "created_at": iso(step.created_at)}


def serialize_run(run, include_steps=False):
    out = {"id": run.id, "goal": run.goal, "mode": run.mode, "status": run.status,
           "max_steps": run.max_steps, "step_count": run.step_count or 0,
           "summary": run.summary or "", "error": run.error or "",
           "provider": run.provider or "", "model": run.model or "",
           "demo": bool(run.demo), "pending_step_id": run.pending_step_id,
           "created_at": iso(run.created_at), "updated_at": iso(run.updated_at)}
    if include_steps:
        out["steps"] = [serialize_step(s) for s in run.steps]
        out["total_planning_ms"] = sum(
            s.planning_ms or 0 for s in run.steps)
        out["total_duration_ms"] = sum(
            s.duration_ms or 0 for s in run.steps)
    return out


def active_run(db):
    return (db.query(OperatorRun)
            .filter(OperatorRun.status.in_(ACTIVE_STATUSES))
            .order_by(OperatorRun.id.desc()).first())


def prune_old_screenshots(db, now=None,
                          max_age_days=SCREENSHOT_RETENTION_DAYS,
                          keep_recent_runs=SCREENSHOT_RETENTION_RUNS):
    """Clear stored Operator screenshot thumbnails outside retention.

    A finished run keeps its step screenshots only while it is both among
    the ``keep_recent_runs`` most recently active runs and no older than
    ``max_age_days`` since its last update (creation time for legacy rows
    without an update time). Only ``OperatorStep.screenshot_b64`` is
    cleared; goals, thoughts, actions, results and all other history stay.

    Active/paused runs are exempt so cleanup can never remove a screenshot
    from a run Sir is still using. Returns the number of thumbnails cleared.
    """
    if max_age_days < 0 or keep_recent_runs < 0:
        raise ValueError("Screenshot retention limits cannot be negative.")
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - timedelta(days=max_age_days)

    last_active = func.coalesce(OperatorRun.updated_at, OperatorRun.created_at)
    recent_ids = [row[0] for row in (
        db.query(OperatorRun.id)
        .order_by(last_active.desc(), OperatorRun.id.desc())
        .limit(keep_recent_runs)
        .all())]

    outside_retention = [last_active < cutoff]
    if recent_ids:
        outside_retention.append(~OperatorRun.id.in_(recent_ids))
    elif keep_recent_runs == 0:
        outside_retention.append(true())

    run_ids = [row[0] for row in (
        db.query(OperatorRun.id)
        .filter(OperatorRun.status.in_(TERMINAL_STATUSES))
        .filter(or_(*outside_retention))
        .all())]
    if not run_ids:
        return 0

    cleared = (db.query(OperatorStep)
               .filter(OperatorStep.run_id.in_(run_ids))
               .filter(OperatorStep.screenshot_b64.isnot(None))
               .update({OperatorStep.screenshot_b64: None},
                       synchronize_session=False))
    db.commit()
    return int(cleared or 0)


def _params_json(action, params):
    p = dict(params or {})
    if action in ("clipboard_set", "clipboard_get") and "text" in p:
        p["text"] = f"<{len(str(p['text']))} chars, not stored>"
    elif isinstance(p.get("text"), str) and len(p["text"]) > 500:
        p["text"] = p["text"][:500] + f"…[truncated, {len(p['text'])} chars total]"
    return redact(json.dumps(p, default=str))


def _step_params_json(actions):
    """Persisted params for a step: single action keeps the original
    flat shape; a batch stores {"actions": [{action, params}, ...]},
    each entry redacted/truncated exactly like a single step."""
    if len(actions) == 1:
        return _params_json(actions[0]["action"], actions[0]["params"])
    entries = []
    for a in actions:
        entries.append({"action": a["action"],
                        "params": json.loads(
                            _params_json(a["action"], a["params"]))})
    return redact(json.dumps({"actions": entries}, default=str))


def _direct_plan(goal):
    """Deterministic fast path for goals fully determined by their words.

    Returns a plan dict (direct=True, final summary) or None to use the
    vision planner. Anything the safety classifier calls risky (e.g.
    typed text containing 'password'/'delete', a login URL) is NOT
    fast-pathed: it goes through the planner + approval gate instead.
    The goal text itself is Sir's explicit command, which is the
    approval for these allowlisted actions (same rule as chat).
    """
    from ..core import actions as chat_actions

    direct = chat_actions.parse_direct_action(goal)
    if direct is not None:
        steps = chat_actions.direct_action_steps(direct)
        if direct["kind"] == "notepad_type":
            summary = ("Opened Notepad and typed your text, Sir "
                       f"({len(direct['text'])} chars).")
            thought = "Direct action (no vision needed): open Notepad, type."
        elif direct["kind"] == "play":
            summary = (f"YouTube search results for '{direct['query']}' "
                       "are open, Sir — tap the video you want.")
            thought = "Direct action (no vision needed): YouTube search."
        else:
            summary = (f"{direct['display']} results for "
                       f"'{direct['query']}' are open, Sir.")
            thought = f"Direct action (no vision needed): {direct['site']} search."
    else:
        parsed = chat_actions.parse_open_command(goal)
        if parsed is None or parsed[0] == "unknown":
            return None
        kind, value, display = parsed
        steps = [("open_app", {"app": value})] if kind == "app" \
            else [("open_url", {"url": value})]
        summary = f"Opening {display}, Sir."
        thought = "Direct action (no vision needed): open."
    actions = [{"action": a, "params": p} for a, p in steps]
    for a in actions:
        if core.classify_action(a["action"], a["params"])["risk"] == "risky":
            return None
    return {"thought": thought, "action": actions[0]["action"],
            "params": actions[0]["params"], "actions": actions,
            "done": False, "summary": summary, "narration": "",
            "direct": True}


def operator_selection(settings):
    """Resolve which provider/model Operator vision will use.

    This is intentionally separate from the chat provider: Chat may stay
    on the local ULTRON Brain while Operator uses Gemini cloud for speed.
    Empty operator_provider follows the chat provider (old behaviour).
    """
    provider = effective_operator_provider(settings)
    vision_model = providers.effective_vision_model(
        provider, settings.get("vision_model", ""))
    return {"provider": provider, "vision_model": vision_model,
            "configured": providers.is_configured(provider),
            "cloud": providers.is_cloud_provider(provider)}


# ---------------------------------------------------------------- lifecycle (API side)
def start_run(db, goal, mode=None, max_steps=None, demo=False):
    """Create + launch a run. Raises RunConflict / OperatorUnavailable /
    EmergencyStopped / ValueError."""
    if core.emergency_stopped():
        raise core.EmergencyStopped(
            "Emergency stop is engaged. Reset it before starting a run.")
    existing = active_run(db)
    if existing:
        raise RunConflict(f"Operator run #{existing.id} is already active "
                          f"({existing.status}). Stop it before starting another.")
    avail = core.availability()
    if not avail["available"]:
        raise core.OperatorUnavailable(avail["reason"])
    settings = current_settings(db)
    mode = (mode or settings["operator_mode"] or "ask").lower()
    if mode not in ("ask", "auto"):
        raise ValueError("mode must be 'ask' or 'auto'.")
    max_steps = int(max_steps or settings["operator_max_steps"] or 25)
    max_steps = max(1, min(100, max_steps))
    selection = operator_selection(settings)
    provider = selection["provider"]
    configured = selection["configured"]
    demo_effective = bool(demo) or not configured
    vision_model = selection["vision_model"]
    run = OperatorRun(
        goal=redact(goal.strip())[:2000], mode=mode, status="running",
        max_steps=max_steps, step_count=0, summary="", error="",
        provider=provider, model=vision_model, demo=demo_effective)
    if demo_effective and not demo:
        hint = (" Run setup-gemini.bat, restart the backend, then test it "
                "in Settings." if provider == "gemini" else "")
        run.summary = (f"DEMO mode: Operator provider '{provider}' is not "
                       "configured, so the scripted demo planner is being "
                       f"used (no AI model).{hint}")
    db.add(run)
    db.commit()
    db.refresh(run)
    thread = threading.Thread(target=_run_loop, args=(run.id,),
                              name=f"ultron-operator-{run.id}", daemon=True)
    with _threads_lock:
        _threads[run.id] = thread
    thread.start()
    return run


def _get_run(db, run_id):
    run = db.get(OperatorRun, run_id)
    if not run:
        raise LookupError("Operator run not found.")
    return run


def pause_run(db, run_id):
    run = _get_run(db, run_id)
    if run.status not in ("running", "waiting_approval"):
        raise ValueError(f"Run is '{run.status}'; only a running run can be paused.")
    run.status = "paused"
    db.commit()
    db.refresh(run)
    return run


def resume_run(db, run_id):
    run = _get_run(db, run_id)
    if run.status != "paused":
        raise ValueError(f"Run is '{run.status}'; only a paused run can be resumed.")
    run.status = "waiting_approval" if run.pending_step_id else "running"
    db.commit()
    db.refresh(run)
    return run


def stop_run(db, run_id, reason="Stopped by Sir."):
    run = _get_run(db, run_id)
    if run.status in TERMINAL_STATUSES:
        raise ValueError(f"Run is already '{run.status}'.")
    if run.pending_step_id:
        step = db.get(OperatorStep, run.pending_step_id)
        if step and step.status == "waiting_approval":
            step.status = "skipped"
            step.result = "Skipped: run stopped before approval."
    run.status = "stopped"
    run.pending_step_id = None
    if not run.summary:
        run.summary = reason
    db.commit()
    db.refresh(run)
    return run


def approve_run(db, run_id):
    run = _get_run(db, run_id)
    if run.status != "waiting_approval" or not run.pending_step_id:
        raise ValueError(f"Run is '{run.status}', not waiting for approval.")
    step = db.get(OperatorStep, run.pending_step_id)
    if not step or step.status != "waiting_approval":
        raise ValueError("No step is waiting for approval.")
    step.status = "proposed"  # approved; the loop thread executes it next
    step.result = "Approved by Sir."
    run.status = "running"
    db.commit()
    db.refresh(run)
    return run


def reject_run(db, run_id):
    """Rejecting a step stops the whole run (nothing further is executed)."""
    run = _get_run(db, run_id)
    if run.status != "waiting_approval" or not run.pending_step_id:
        raise ValueError(f"Run is '{run.status}', not waiting for approval.")
    step = db.get(OperatorStep, run.pending_step_id)
    if step:
        step.status = "rejected"
        step.result = "Rejected by Sir; not executed."
    run.status = "stopped"
    run.pending_step_id = None
    run.summary = "Stopped: Sir rejected a proposed step; it was not executed."
    db.commit()
    db.refresh(run)
    return run


def emergency_stop(db):
    core.set_emergency_stop()
    run = active_run(db)
    if run:
        try:
            stop_run(db, run.id, reason="Emergency stop engaged by Sir.")
        except ValueError:
            pass
    return run


# ---------------------------------------------------------------- loop thread
def _finish(db, run, status, summary="", error=""):
    run.status = status
    run.pending_step_id = None
    if summary:
        run.summary = redact(summary)[:2000]
    if error:
        run.error = redact(error)[:2000]
    db.commit()
    # Retention cleanup after every finished run. A cleanup failure must
    # never turn a completed Operator run into a backend failure.
    try:
        prune_old_screenshots(db)
    except Exception:
        db.rollback()
    # v0.6.0 Call Me: if Sir armed "call me when done", phone him
    # once on completion (guarded; never breaks the run).
    if status == "completed":
        try:
            from ..callme import service as callme_service

            callme_service.completion_call_if_armed(
                db, summary=summary or run.summary or "")
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass


def _thumbnail_b64(image_b64):
    try:
        import base64

        from PIL import Image

        img = Image.open(io.BytesIO(base64.b64decode(image_b64)))
        return core.encode_screenshot(img, max_width=960, fmt="jpeg")["image_base64"]
    except Exception:
        return None


def _summarize_result(action, result):
    if action == "screenshot":
        return f"Screenshot taken ({result.get('width')}x{result.get('height')})."
    if action == "clipboard_get":
        return f"Clipboard read ({result.get('length', 0)} chars; content not stored)."
    if action == "clipboard_set":
        return f"Clipboard set ({result.get('length', 0)} chars; content not stored)."
    if action == "screen_size":
        return f"Screen is {result.get('width')}x{result.get('height')}."
    return redact(f"Executed {action} {json.dumps(result.get('params', {}), default=str)}")[:500]


def _plan(db, run, shot, notice=""):
    """Return a parsed plan dict. Raises ProviderError/ValueError."""
    if run.demo:
        return planner.demo_plan(run.goal, run.step_count or 0,
                                 shot["width"], shot["height"])
    history = []
    steps = (db.query(OperatorStep).filter(OperatorStep.run_id == run.id)
             .order_by(OperatorStep.idx).all())
    for s in steps[-8:]:
        history.append(f"#{s.idx} {s.action} {s.params_json} -> {s.status}: "
                       f"{(s.result or '')[:120]}")
    feedback = ""
    last_error = None
    for _attempt in range(2):  # one retry with error feedback on invalid JSON
        prompt = planner.build_prompt(run.goal, history, shot["width"],
                                      shot["height"], feedback=feedback,
                                      notice=notice)
        text = providers.vision_chat(run.provider, run.model, prompt,
                                     shot["image_base64"], shot["format"])
        try:
            return planner.parse_plan(text)
        except ValueError as e:
            last_error = e
            feedback = str(e)
    raise ValueError(f"Planner returned invalid JSON twice. Last error: {last_error}")


def _wait_for_approval(db, run, step):
    """Block until approved. Returns True to execute, False if run should end."""
    deadline = time.monotonic() + APPROVAL_TIMEOUT_SECONDS
    while True:
        time.sleep(POLL_SECONDS)
        db.expire_all()
        run = db.get(OperatorRun, run.id)
        step = db.get(OperatorStep, step.id)
        if run is None or step is None:
            return False
        if core.emergency_stopped():
            if run.status not in TERMINAL_STATUSES:
                _finish(db, run, "stopped", summary="Emergency stop engaged.")
            return False
        if run.status in TERMINAL_STATUSES:  # rejected / stopped via API
            return False
        if run.status == "paused":
            deadline += POLL_SECONDS  # pausing does not burn approval time
            continue
        if step.status == "proposed":  # approved via API
            return True
        if time.monotonic() > deadline:
            step.status = "skipped"
            step.result = "Approval timed out; not executed."
            _finish(db, run, "failed",
                    error=f"Approval timed out after {APPROVAL_TIMEOUT_SECONDS // 60} "
                          "minutes; the step was not executed and the run stopped.")
            return False


def _shot_hash(shot):
    if not shot:
        return None
    return hashlib.sha256(shot["image_base64"].encode("ascii")).hexdigest()


def _run_loop(run_id):
    db = SessionLocal()
    # Stuck-loop state (this run only): signature of the last executed
    # step, the screenshot hash from before it ran, and how many times
    # in a row the identical step has executed.
    last_sig = None
    last_shot_hash = None
    last_mutating = False
    repeat_count = 0
    try:
        while True:
            db.expire_all()
            run = db.get(OperatorRun, run_id)
            if run is None or run.status in TERMINAL_STATUSES:
                return
            if core.emergency_stopped():
                _finish(db, run, "stopped", summary="Emergency stop engaged.")
                return
            if run.status == "paused":
                time.sleep(POLL_SECONDS)
                continue
            if (run.step_count or 0) >= run.max_steps:
                _finish(db, run, "failed",
                        error=f"Reached max steps ({run.max_steps}) without "
                              "completing the goal.")
                return
            idx = run.step_count or 0

            # --- plan: direct fast path, else screenshot + vision ---
            plan = None
            shot = None
            planning_ms = 0
            if idx == 0 and not run.demo:
                plan = _direct_plan(run.goal)
            if plan is None:
                plan_started = time.monotonic()
                try:
                    shot = core.take_screenshot()
                except Exception as e:
                    _finish(db, run, "failed", error=f"Screenshot failed: {e}")
                    return
                notice = ""
                unchanged = (
                    last_mutating and last_shot_hash is not None
                    and _shot_hash(shot) == last_shot_hash)
                if unchanged and repeat_count >= 2:
                    _finish(
                        db, run, "failed",
                        error="Stopped: the same step ran twice and the "
                              "screen did not change, so ULTRON is stuck "
                              "on this goal, Sir. Try rephrasing it or "
                              "doing the first click yourself, then ask "
                              "again.")
                    return
                if unchanged:
                    notice = (
                        "WARNING: the screen did NOT change after your "
                        "last step. Do not repeat the same action/"
                        "coordinates. Try a keyboard shortcut (Ctrl+L, "
                        "Ctrl+F, Tab+Enter, Esc), different coordinates, "
                        "a wait, or finish with done=true explaining "
                        "what is blocking you.")
                elif repeat_count >= 2:
                    notice = (
                        "WARNING: you have repeated the identical step "
                        "twice. Change approach (keyboard shortcut or "
                        "different target) or finish with done=true "
                        "explaining the problem.")
                try:
                    plan = _plan(db, run, shot, notice=notice)
                except Exception as e:
                    _finish(db, run, "failed", error=f"Planner failed: {e}")
                    return
                planning_ms = int((time.monotonic() - plan_started) * 1000)

            db.expire_all()
            run = db.get(OperatorRun, run_id)
            if run is None or run.status in TERMINAL_STATUSES:
                return
            idx = run.step_count or 0
            shot_hash = _shot_hash(shot)
            scale = shot["scale"] if shot else 1.0

            if plan["done"]:
                summary = plan["summary"] or plan["thought"] or "Goal completed."
                if run.demo and "DEMO" not in summary:
                    summary = "DEMO planner: " + summary
                step = OperatorStep(
                    run_id=run.id, idx=idx, thought=plan["thought"], action="done",
                    params_json="{}", risk="safe", risk_reason="Run finished.",
                    status="executed", result=redact(summary)[:1000],
                    narration=planner.narrate(
                        idx, [{"action": "done", "params": {}}],
                        narration=plan.get("narration", "")),
                    planning_ms=planning_ms, duration_ms=0,
                    screenshot_b64=_thumbnail_b64(shot["image_base64"])
                    if shot else None)
                db.add(step)
                run.step_count = idx + 1
                db.commit()
                db.refresh(run)
                _finish(db, run, "completed", summary=summary)
                return

            # --- validate every action in the step before any runs ---
            raw_actions = plan.get("actions") or [
                {"action": plan["action"], "params": plan["params"]}]
            actions = [{"action": a["action"],
                        "params": planner.scale_params(a["params"], scale)}
                       for a in raw_actions]
            action_name = "+".join(a["action"] for a in actions)
            driver, _reason = core.get_driver()
            screen = driver.screen_size() if driver else None
            try:
                actions = [{"action": a["action"],
                            "params": core.validate_action(
                                a["action"], a["params"], screen=screen)}
                           for a in actions]
            except ValueError as e:
                step = OperatorStep(
                    run_id=run.id, idx=idx, thought=plan["thought"],
                    action=action_name,
                    params_json=_step_params_json(actions), risk="risky",
                    risk_reason="Invalid params.", status="error",
                    result=redact(str(e))[:1000],
                    narration=planner.narrate(
                        idx, actions, plan["thought"],
                        plan.get("narration", "")),
                    planning_ms=planning_ms, duration_ms=0)
                db.add(step)
                run.step_count = idx + 1
                db.commit()
                db.refresh(run)
                _finish(db, run, "failed",
                        error=f"Planner proposed an invalid action: {e}")
                return

            verdicts = [core.classify_action(a["action"], a["params"],
                                             thought=plan["thought"])
                        for a in actions]
            risky = [v for v in verdicts if v["risk"] == "risky"]
            verdict = ({"risk": "risky",
                        "reason": "; ".join(v["reason"] for v in risky)}
                       if risky else
                       {"risk": "safe",
                        "reason": "No risky pattern detected."})
            thought = plan["thought"]
            if scale != 1.0 and raw_actions != actions:
                thought += f" [screenshot coords {raw_actions} -> screen coords {actions}]"
            if plan.get("direct"):
                # Sir's exact words are the approval (allowlisted,
                # classifier-safe actions only; see _direct_plan).
                needs_approval = False
            else:
                needs_approval = (
                    (run.mode == "ask" and any(
                        a["action"] not in core.READONLY_ACTIONS
                        for a in actions))
                    or (run.mode == "auto" and verdict["risk"] == "risky"))
            step = OperatorStep(
                run_id=run.id, idx=idx, thought=redact(thought)[:1000],
                action=action_name,
                params_json=_step_params_json(actions), risk=verdict["risk"],
                risk_reason=verdict["reason"],
                status="waiting_approval" if needs_approval else "proposed",
                result="",
                narration=planner.narrate(idx, actions, plan["thought"],
                                          plan.get("narration", "")),
                planning_ms=planning_ms)
            db.add(step)
            db.commit()
            db.refresh(step)
            db.refresh(run)

            if needs_approval:
                run.status = "waiting_approval"
                run.pending_step_id = step.id
                db.commit()
                # v0.6.0 Call Me: message Sir that approval is needed
                # (only if he enabled auto-triggers; guarded).
                try:
                    from ..callme import service as callme_service

                    callme_service.maybe_trigger_message(
                        db, "ULTRON Operator needs your approval, Sir: "
                            f"{action_name} ({verdict['reason']}). "
                            "Open ULTRON to approve or reject.")
                except Exception:
                    pass
                if not _wait_for_approval(db, run, step):
                    return
                db.expire_all()
                run = db.get(OperatorRun, run_id)
                step = db.get(OperatorStep, step.id)
                if run is None or run.status in TERMINAL_STATUSES:
                    return

            # Pause/stop may have landed while planning or waiting.
            while run.status == "paused":
                time.sleep(POLL_SECONDS)
                db.expire_all()
                run = db.get(OperatorRun, run_id)
                if run is None or run.status in TERMINAL_STATUSES \
                        or core.emergency_stopped():
                    if run is not None and run.status not in TERMINAL_STATUSES:
                        _finish(db, run, "stopped", summary="Emergency stop engaged.")
                    return
            step = db.get(OperatorStep, step.id)

            # --- execute the step; a batch stops at its first failure ---
            exec_started = time.monotonic()
            summaries = []
            shot_result = None
            failure = None
            for pos, a in enumerate(actions):
                try:
                    result = core.execute_action(a["action"], a["params"])
                except core.EmergencyStopped as e:
                    step.status = "skipped"
                    step.result = str(e)
                    step.duration_ms = int(
                        (time.monotonic() - exec_started) * 1000)
                    db.commit()
                    db.refresh(run)
                    _finish(db, run, "stopped",
                            summary="Emergency stop engaged.")
                    return
                except Exception as e:
                    failure = (pos, a, e)
                    break
                if a["action"] == "screenshot":
                    shot_result = result
                summaries.append(_summarize_result(a["action"], result))
                core.log_action(db, a["action"], a["params"],
                                verdicts[pos]["risk"], "executed",
                                summaries[-1])
            duration_ms = int((time.monotonic() - exec_started) * 1000)

            if failure is not None:
                pos, a, e = failure
                if len(actions) == 1:
                    message = f"Action '{a['action']}' failed: {e}"
                else:
                    message = (
                        f"Batch stopped at action {pos + 1}/{len(actions)} "
                        f"({a['action']}): {e}. The {pos} earlier "
                        "action(s) in the batch did run.")
                step.status = "error"
                step.result = redact(message)[:1000]
                step.duration_ms = duration_ms
                run.step_count = idx + 1
                db.commit()
                core.log_action(db, a["action"], a["params"],
                                verdicts[pos]["risk"], "error", str(e))
                db.refresh(run)
                _finish(db, run, "failed", error=message)
                return

            summary = " | ".join(summaries)
            thumb = None
            try:
                if shot_result is not None:
                    thumb = _thumbnail_b64(shot_result["image_base64"])
                else:
                    thumb = core.take_screenshot(max_width=960)["image_base64"]
            except Exception:
                thumb = None
            db.expire_all()
            run = db.get(OperatorRun, run_id)
            step = db.get(OperatorStep, step.id)
            step.status = "executed"
            step.result = summary
            step.screenshot_b64 = thumb
            step.duration_ms = duration_ms
            run.step_count = idx + 1
            run.pending_step_id = None
            if run.status not in TERMINAL_STATUSES and run.status != "paused":
                run.status = "running"
            db.commit()

            sig = json.dumps(actions, sort_keys=True, default=str)
            repeat_count = repeat_count + 1 if sig == last_sig else 1
            last_sig = sig
            last_shot_hash = shot_hash
            last_mutating = any(a["action"] not in core.READONLY_ACTIONS
                                for a in actions)

            if plan.get("direct"):
                _finish(db, run, "completed",
                        summary=plan["summary"] or summary)
                return
    except Exception as e:  # never crash the backend from the loop thread
        try:
            db.rollback()
            run = db.get(OperatorRun, run_id)
            if run and run.status not in TERMINAL_STATUSES:
                _finish(db, run, "failed", error=f"Operator loop error: {e}")
        except Exception:
            pass
    finally:
        with _threads_lock:
            _threads.pop(run_id, None)
        db.close()
