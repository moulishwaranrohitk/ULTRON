"""Operator + health/diagnostics API routes (ULTRON v0.5.0).

Health/diagnostics never include API key values - only provider ids, model
names, configured booleans and env var NAMES.
"""
import platform
import sys
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from ..brain import local as local_brain
from ..brain import providers
from ..config import VERSION
from ..db import get_db
from ..memory.store import current_settings, effective_operator_provider
from ..models import OperatorActionLog, OperatorRun
from ..operator import core, loop
from ..schemas import OperatorActionIn, OperatorRunIn
from ..tasks.engine import iso

router = APIRouter()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _db_status(db):
    try:
        db.execute(sql_text("SELECT 1"))
        return "ok"
    except Exception:
        return "error"


def _operator_provider_block(settings):
    """Effective Operator vision provider (may differ from Chat)."""
    provider = effective_operator_provider(settings)
    configured = providers.is_configured(provider)
    vision_model = providers.effective_vision_model(
        provider, settings.get("vision_model", ""))
    definition = providers.provider_def(provider) or {}
    return {"selected": provider,
            "name": definition.get("name", provider),
            "explicit": settings.get("operator_provider", ""),
            "model": vision_model, "vision_model": vision_model,
            "configured": configured,
            "cloud": providers.is_cloud_provider(provider),
            "mode": "llm" if configured else "local-demo"}


def _provider_block(settings):
    """Chat provider block (health/diagnostics legacy shape).

    ``vision_model`` is kept for older clients and means the effective
    Operator vision model; new clients should use the explicit
    operator_provider block in diagnostics / operator status.
    """
    provider = settings["provider"]
    configured = providers.is_configured(provider)
    operator = _operator_provider_block(settings)
    return {"selected": provider, "model": settings["model"],
            "vision_model": operator["vision_model"],
            "operator_provider": operator["selected"],
            "operator_model": operator["vision_model"],
            "operator_cloud": operator["cloud"],
            "configured": configured,
            "cloud": providers.is_cloud_provider(provider),
            "mode": "llm" if configured else "local-demo"}


# ---------------------------------------------------------------- health/diagnostics
@router.get("/api/health")
@router.get("/health")
def health(db: Session = Depends(get_db)):
    settings = current_settings(db)
    avail = core.availability()
    prov = _provider_block(settings)
    return {"status": "ok", "version": VERSION, "time": _now(),
            "database": _db_status(db),
            "operator": {"available": avail["available"], "reason": avail["reason"],
                         "mock": avail["mock"]},
            "providers": {"selected": prov["selected"], "model": prov["model"],
                          "configured": prov["configured"], "mode": prov["mode"]}}


@router.get("/api/diagnostics")
def diagnostics(db: Session = Depends(get_db)):
    settings = current_settings(db)
    prov = _provider_block(settings)
    ollama_configured = providers.is_configured("ollama")
    return {"version": VERSION, "python": sys.version.split()[0],
            "platform": platform.platform(), "database": _db_status(db),
            "operator": core.availability(),
            "provider": prov,
            "operator_provider": _operator_provider_block(settings),
            "providers": [{"id": p["id"], "name": p["name"],
                           "configured": p["configured"], "env": p["env"]}
                          for p in providers.list_providers()],
            "ollama_reachable": (providers.ollama_reachable(timeout=2)
                                 if ollama_configured else None),
            "gemini": providers.gemini_status(settings),
            "providers_status": providers.providers_status(settings),
            "brain": {k: local_brain.manager.status()[k]
                      for k in ("state", "running_model", "engine", "port",
                                "error", "log_tail", "log_path")},
            "workspace_root": settings["workspace_root"], "time": _now()}


# ---------------------------------------------------------------- operator status/actions
@router.get("/api/operator/status")
def operator_status(db: Session = Depends(get_db)):
    settings = current_settings(db)
    avail = core.availability()
    prov = _operator_provider_block(settings)
    active = loop.active_run(db)
    return {"available": avail["available"], "reason": avail["reason"],
            "mock": avail["mock"], "screen": avail["screen"],
            "failsafe": True, "emergency_stopped": core.emergency_stopped(),
            "active_run_id": active.id if active else None,
            # provider/model/vision_model describe OPERATOR vision here,
            # which may be Gemini cloud while Chat stays local.
            "provider": prov["selected"], "model": prov["vision_model"],
            "vision_model": prov["vision_model"],
            "provider_configured": prov["configured"],
            "operator_provider": prov["selected"],
            "operator_provider_name": prov["name"],
            "operator_provider_explicit": prov["explicit"],
            "operator_model": prov["vision_model"],
            "operator_provider_configured": prov["configured"],
            "operator_cloud": prov["cloud"],
            "chat_provider": settings["provider"],
            "chat_model": settings["model"],
            # Gemini banner fields: proof without ever exposing the key.
            "gemini": providers.gemini_status(settings),
            "gemini_key_saved": providers.gemini_status(settings)["key_saved"],
            "gemini_last_test": settings.get("gemini_last_test"),
            "providers_status": providers.providers_status(settings),
            "brain": {k: local_brain.manager.status()[k]
                      for k in ("state", "running_model", "error",
                                "log_tail", "log_path")},
            "demo_available": True,
            "active_engine": settings.get("active_engine", "ultron"),
            "default_mode": settings["operator_mode"],
            "default_max_steps": settings["operator_max_steps"]}


@router.post("/api/operator/screenshot")
def operator_screenshot(db: Session = Depends(get_db)):
    try:
        shot = core.execute_action("screenshot", {})
    except core.OperatorUnavailable as e:
        core.log_action(db, "screenshot", {}, "safe", "error", str(e))
        raise HTTPException(503, str(e))
    core.log_action(db, "screenshot", {}, "safe", "executed",
                    f"{shot['width']}x{shot['height']}")
    return shot


@router.post("/api/operator/action")
def operator_action(body: OperatorActionIn, db: Session = Depends(get_db)):
    driver, _reason = core.get_driver()
    screen = None
    if driver is not None:
        try:
            screen = driver.screen_size()
        except Exception:
            screen = None
    try:
        params = core.validate_action(body.action, body.params, screen=screen)
    except ValueError as e:
        core.log_action(db, body.action, body.params, "risky", "blocked", str(e))
        raise HTTPException(400, str(e))
    verdict = core.classify_action(body.action, params)
    if verdict["risk"] == "risky" and not body.approved:
        core.log_action(db, body.action, params, verdict["risk"],
                        "needs_approval", verdict["reason"])
        return {"status": "needs_approval", "risk": verdict["risk"],
                "reason": verdict["reason"], "action": body.action, "params": params}
    try:
        result = core.execute_action(body.action, params)
    except core.EmergencyStopped as e:
        core.log_action(db, body.action, params, verdict["risk"], "blocked", str(e))
        raise HTTPException(409, str(e))
    except core.OperatorUnavailable as e:
        core.log_action(db, body.action, params, verdict["risk"], "error", str(e))
        raise HTTPException(503, str(e))
    except ValueError as e:
        core.log_action(db, body.action, params, verdict["risk"], "blocked", str(e))
        raise HTTPException(400, str(e))
    log_result = loop._summarize_result(body.action, result)
    core.log_action(db, body.action, params, verdict["risk"], "executed", log_result)
    return {"status": "executed", "risk": verdict["risk"],
            "reason": verdict["reason"], "action": body.action,
            "params": params, "result": result}


@router.get("/api/operator/actions")
def operator_actions(limit: int = Query(50, ge=1, le=500),
                     db: Session = Depends(get_db)):
    rows = (db.query(OperatorActionLog)
            .order_by(OperatorActionLog.id.desc()).limit(limit).all())
    return [{"id": r.id, "action": r.action, "params_json": r.params_json,
             "risk": r.risk, "status": r.status, "result": r.result or "",
             "created_at": iso(r.created_at)} for r in rows]


@router.post("/api/operator/stop")
def operator_stop(db: Session = Depends(get_db)):
    run = loop.emergency_stop(db)
    core.log_action(db, "emergency_stop", {}, "risky", "executed",
                    f"active_run={run.id if run else None}")
    return {"ok": True, "emergency_stopped": True,
            "stopped_run_id": run.id if run else None}


@router.post("/api/operator/reset-stop")
def operator_reset_stop(db: Session = Depends(get_db)):
    core.clear_emergency_stop()
    core.log_action(db, "reset_stop", {}, "safe", "executed", "")
    return {"ok": True, "emergency_stopped": False}


# ---------------------------------------------------------------- operator runs
@router.post("/api/operator/runs", status_code=201)
def create_run(body: OperatorRunIn, db: Session = Depends(get_db)):
    try:
        run = loop.start_run(db, body.goal, mode=body.mode,
                             max_steps=body.max_steps, demo=body.demo)
    except loop.RunConflict as e:
        raise HTTPException(409, str(e))
    except core.EmergencyStopped as e:
        raise HTTPException(409, str(e))
    except core.OperatorUnavailable as e:
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return loop.serialize_run(run)


@router.get("/api/operator/runs")
def list_runs(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    runs = (db.query(OperatorRun).order_by(OperatorRun.id.desc())
            .limit(limit).all())
    return [loop.serialize_run(r) for r in runs]


@router.get("/api/operator/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)):
    run = db.get(OperatorRun, run_id)
    if not run:
        raise HTTPException(404, "Operator run not found.")
    return loop.serialize_run(run, include_steps=True)


def _run_transition(fn, db, run_id):
    try:
        run = fn(db, run_id)
    except LookupError:
        raise HTTPException(404, "Operator run not found.")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return loop.serialize_run(run, include_steps=True)


@router.post("/api/operator/runs/{run_id}/pause")
def pause_run(run_id: int, db: Session = Depends(get_db)):
    return _run_transition(loop.pause_run, db, run_id)


@router.post("/api/operator/runs/{run_id}/resume")
def resume_run(run_id: int, db: Session = Depends(get_db)):
    return _run_transition(loop.resume_run, db, run_id)


@router.post("/api/operator/runs/{run_id}/stop")
def stop_run(run_id: int, db: Session = Depends(get_db)):
    return _run_transition(loop.stop_run, db, run_id)


@router.post("/api/operator/runs/{run_id}/approve")
def approve_run(run_id: int, db: Session = Depends(get_db)):
    return _run_transition(loop.approve_run, db, run_id)


@router.post("/api/operator/runs/{run_id}/reject")
def reject_run(run_id: int, db: Session = Depends(get_db)):
    return _run_transition(loop.reject_run, db, run_id)


# ---------------------------------------------------------------- point-to (v0.6.0)
from pydantic import BaseModel as _BaseModel  # noqa: E402
from pydantic import Field as _Field  # noqa: E402

from ..operator import locate as _locate  # noqa: E402
from ..security.permissions import audit as _audit  # noqa: E402


class LocateIn(_BaseModel):
    target: str = _Field(min_length=1, max_length=200)
    move: bool = False


@router.post("/api/operator/locate")
def operator_locate(body: LocateIn, db: Session = Depends(get_db)):
    """Point to something on screen: vision-locate, optionally move
    the mouse there. Never clicks."""
    settings = current_settings(db)
    try:
        result = _locate.locate_target(body.target, settings,
                                       move=body.move)
    except _locate.LocateError as e:
        raise HTTPException(422, str(e))
    _audit(db, "operator.locate",
           f"target={body.target[:80]} move={body.move} "
           f"at=({result['screen_x']},{result['screen_y']})")
    return result


# ---------------------------------------------------------------- Safe Lab (v0.6.1)
from ..operator import lab as _lab  # noqa: E402


class LabIn(_BaseModel):
    goal: str = _Field(min_length=1, max_length=500)


@router.post("/api/operator/lab")
def operator_lab(body: LabIn, db: Session = Depends(get_db)):
    """Safe Lab dry-run: plan + simulated executor + assessor report.
    Nothing is executed; no mouse/keyboard/app launches."""
    report = _lab.lab_report(body.goal)
    _audit(db, "operator.lab",
           f"goal={body.goal[:100]} verdict={report['verdict']}")
    return report


@router.get("/api/self-test")
def self_test(db: Session = Depends(get_db)):
    return _lab.self_test(db)


@router.get("/api/operator/runs/{run_id}/replay")
def run_replay(run_id: int, db: Session = Depends(get_db)):
    run = db.get(OperatorRun, run_id)
    if not run:
        raise HTTPException(404, "Operator run not found.")
    out = loop.serialize_run(run, include_steps=True)
    out["assessor"] = _lab.assess_run(out)
    out["phases"] = ["Plan", "Act", "Check"]
    return out
