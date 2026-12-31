"""All HTTP/WebSocket API routes (contract: base http://127.0.0.1:8000)."""
import io
import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from ..agents.registry import AGENTS
from ..automation.scheduler import execute_automation
from ..brain import local as local_brain
from ..brain import providers
from ..config import VERSION
from ..core import orchestrator
from ..core.events import manager
from ..db import get_db
from ..memory.store import (current_settings, effective_operator_provider,
                            set_setting)
from ..models import AuditLog, Automation, Conversation, Memory, Project, Task
from ..schemas import (AgentRunIn, AutomationIn, AutomationPatch, BrowserFetchIn,
                       ChatIn, MemoryIn, ProjectAskIn, ProjectIn, ResearchIn,
                       SettingsIn, TaskIn, TestProviderIn)
from ..security.permissions import audit, resolve_inside
from ..tasks.engine import (TERMINAL, approve_task, create_task, iso,
                            serialize_task)
from ..tools import registry as tools

router = APIRouter()


def _now():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- health/status
# GET /api/health and /health live in api/operator_routes.py (v0.3.0 shape).


@router.get("/api/status")
def status(db: Session = Depends(get_db)):
    settings = current_settings(db)
    try:
        db.execute(sql_text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "error"
    configured = providers.is_configured(settings["provider"])
    total = db.query(Task).count()
    active = db.query(Task).filter(
        Task.status.in_(["Pending", "Planning", "Running", "Waiting for approval"])).count()
    brain = local_brain.manager.status()
    try:
        disk_free = shutil.disk_usage(
            settings["workspace_root"] or Path.home()).free
    except Exception:
        disk_free = None
    return {"backend": "ok", "database": database, "version": VERSION,
            "memory_count": db.query(Memory).count(),
            "disk_free_bytes": disk_free,
            "provider": settings["provider"],
            "model": settings["model"], "provider_configured": configured,
            "mode": "llm" if configured else "local-demo",
            # Operator selection for the HUD checklist: explicit setting
            # ("" = Same-as-Chat) plus the effective provider/model.
            "operator_provider": settings.get("operator_provider", ""),
            "operator_provider_effective":
                effective_operator_provider(settings),
            "operator_model": providers.effective_vision_model(
                effective_operator_provider(settings),
                settings.get("vision_model", "")),
            "brain": {"state": brain["state"],
                      "downloaded": brain.get(
                          "downloaded",
                          brain["state"] != "not_downloaded"),
                      "running": brain.get(
                          "running", brain["state"] == "running"),
                      "starting": brain.get(
                          "starting", brain["state"] == "starting"),
                      "installed_models": brain.get("installed_models", []),
                      "running_model": brain["running_model"],
                      "error": brain.get("error", ""),
                      "log_tail": brain.get("log_tail", ""),
                      "log_path": brain.get("log_path", "logs/brain.log"),
                      "pending_start_model":
                          brain.get("pending_start_model"),
                      "autostart": settings.get("brain_autostart", True)},
            # Gemini proof block: key_saved only, never the key.
            "gemini": providers.gemini_status(settings),
            # Readiness for every HUD provider (ultron-brain, gemini,
            # openai, anthropic, openrouter): key_saved is presence
            # only (local brain = downloaded), plus selected flags,
            # effective models and the persisted last test.
            "providers_status": providers.providers_status(settings),
            "active_tasks": active, "total_tasks": total, "agents": len(AGENTS),
            "active_engine": settings.get("active_engine", "ultron"),
            "workspace_root": settings["workspace_root"]}


# ---------------------------------------------------------------- providers/settings
@router.get("/api/providers")
def get_providers():
    return providers.list_providers()


def _settings_response(db):
    """Settings JSON + providers_status readiness block (key_saved is
    presence only, never a key value)."""
    settings = current_settings(db)
    return {**settings,
            "providers_status": providers.providers_status(settings)}


@router.get("/api/settings")
def get_settings(db: Session = Depends(get_db)):
    return _settings_response(db)


@router.put("/api/settings")
def put_settings(body: SettingsIn, db: Session = Depends(get_db)):
    before = current_settings(db)
    if body.provider is not None:
        if not providers.provider_def(body.provider):
            raise HTTPException(400, f"Unknown provider '{body.provider}'.")
        set_setting(db, "provider", body.provider)
        if body.model is None:
            set_setting(db, "model", providers.provider_def(body.provider)["default_model"])
    if body.model is not None:
        set_setting(db, "model", body.model)
    if body.operator_provider is not None:
        operator_provider = body.operator_provider.strip()
        if operator_provider and not providers.provider_def(operator_provider):
            raise HTTPException(
                400, f"Unknown operator provider '{operator_provider}', Sir.")
        set_setting(db, "operator_provider", operator_provider)
    if body.vision_model is not None:
        set_setting(db, "vision_model", body.vision_model.strip())
    elif (body.operator_provider is not None
          and body.operator_provider.strip() != before["operator_provider"]):
        # Vision model belonged to the old Operator provider (e.g. local
        # qwen2.5-vl-3b must not be sent to Gemini). Empty = new
        # provider's default vision model.
        set_setting(db, "vision_model", "")
    elif (body.provider is not None and body.provider != before["provider"]
          and not before["operator_provider"]
          and body.operator_provider is None):
        # Operator follows the chat provider, so its vision model must
        # reset to the new provider's default too.
        set_setting(db, "vision_model", "")
    if body.operator_mode is not None:
        if body.operator_mode not in ("ask", "auto"):
            raise HTTPException(400, "operator_mode must be 'ask' or 'auto'.")
        set_setting(db, "operator_mode", body.operator_mode)
    if body.operator_max_steps is not None:
        if not (1 <= body.operator_max_steps <= 100):
            raise HTTPException(400, "operator_max_steps must be between 1 and 100.")
        set_setting(db, "operator_max_steps", str(body.operator_max_steps))
    if body.tts_voice is not None:
        from ..voice import tts as _tts
        if body.tts_voice not in _tts.VOICES:
            raise HTTPException(400, f"Unknown voice '{body.tts_voice}', Sir. "
                                     "Allowed: " + ", ".join(_tts.VOICES))
        set_setting(db, "tts_voice", body.tts_voice)
    if body.speech_lang is not None:
        if body.speech_lang not in ("en-IN", "ta-IN"):
            raise HTTPException(400, "speech_lang must be 'en-IN' or 'ta-IN', Sir.")
        set_setting(db, "speech_lang", body.speech_lang)
    if body.brain_autostart is not None:
        set_setting(db, "brain_autostart",
                    "true" if body.brain_autostart else "false")
    if body.brain_engine is not None:
        engine = body.brain_engine.strip().lower()
        if engine not in ("cpu", "gpu"):
            raise HTTPException(400, "brain_engine must be 'cpu' or 'gpu'.")
        set_setting(db, "brain_engine", engine)
        from ..brain import local as _local_brain
        _setter = getattr(_local_brain.manager, "set_engine", None)
        if _setter is not None:
            _setter(engine)
    if body.weather_city is not None:
        set_setting(db, "weather_city", body.weather_city.strip()[:60])
    if body.workspace_root is not None:
        root = Path(body.workspace_root).expanduser()
        if not root.is_absolute():
            root = (Path(current_settings(db)["workspace_root"]) / root)
        try:
            root.resolve().mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise HTTPException(400, f"Cannot use workspace_root '{body.workspace_root}': {e}")
        set_setting(db, "workspace_root", str(root.resolve()))
    audit(db, "settings.update", json.dumps(body.model_dump(exclude_none=True)))
    return _settings_response(db)


def _persist_provider_test(db, result):
    """Save the last proof test per provider (never contains any key)
    as one settings JSON dict, so /api/status, Settings and
    diagnostics can show it after reloads. The legacy
    gemini_last_test row is kept in sync for Gemini."""
    provider = (result or {}).get("provider")
    if not provider:
        return result
    safe = {k: result.get(k) for k in
            ("ok", "provider", "model", "message", "hint", "text_ok",
             "vision_ok", "key_saved", "tested_at")}
    tests = dict(current_settings(db).get("provider_last_tests") or {})
    tests[provider] = safe
    set_setting(db, "provider_last_tests", json.dumps(tests))
    if provider == "gemini":
        set_setting(db, "gemini_last_test", json.dumps(safe))
    return result


def _persist_gemini_test(db, result):
    return _persist_provider_test(db, result)


@router.post("/api/settings/test-provider")
def test_provider(body: Optional[TestProviderIn] = None, db: Session = Depends(get_db)):
    """Test the chat provider by default, or a named provider/model.

    Settings uses this for separate Chat/Operator test buttons so Sir
    can verify any provider without moving the other selection. Every
    cloud provider (Gemini, OpenAI, Anthropic Claude, OpenRouter)
    runs BOTH a tiny text call and a tiny vision call (generated
    image); ULTRON Brain reports downloaded/running/vision state.
    Returns {ok, text_ok, vision_ok, message, hint, model, key_saved,
    tested_at, provider} and persists the result per provider
    (provider_last_tests settings JSON; gemini_last_test kept in
    sync). Model choice: explicit model, else the Operator vision
    model when testing the Operator provider, else the Chat model
    when testing the Chat provider, else the provider default — so
    any Chat/Operator combination tests the right model. The API key
    is never returned or logged.
    """
    settings = current_settings(db)
    provider = (body.provider.strip() if body and body.provider
                else settings["provider"])
    if not providers.provider_def(provider):
        raise HTTPException(400, f"Unknown provider '{provider}', Sir.")
    if body and body.model:
        model = body.model.strip()
    elif body and body.provider and provider == effective_operator_provider(settings):
        model = providers.effective_vision_model(
            provider, settings.get("vision_model", ""))
    elif provider == settings["provider"]:
        model = settings["model"]
    else:
        model = providers.provider_def(provider)["default_model"]
    result = providers.test_provider(provider, model)
    _persist_provider_test(db, result)
    audit(db, "settings.test_provider",
          f"{result.get('provider')} ok={result.get('ok')} "
          f"model={result.get('model')}")
    return result


@router.post("/api/settings/test-gemini")
def test_gemini(body: Optional[TestProviderIn] = None,
                db: Session = Depends(get_db)):
    """Gemini proof test: tiny text call + tiny vision call.

    Body optional: {"model": "gemini-3.5-flash-lite"}. Without a model,
    uses the Operator vision model when Gemini is the Operator, else
    the Chat model when Chat is Gemini, else the free-tier default
    gemini-3.5-flash-lite. Returns {ok, text_ok, vision_ok, message,
    hint, model, key_saved, tested_at} and persists it for /api/status.
    The API key is never returned.
    """
    settings = current_settings(db)
    if body and body.model:
        model = body.model.strip()
    else:
        model = providers.gemini_status(settings)["model"]
    result = providers.test_gemini(model)
    _persist_gemini_test(db, result)
    audit(db, "settings.test_gemini", f"ok={result['ok']} model={result['model']}")
    return result


# ---------------------------------------------------------------- chat/conversations
@router.post("/api/chat")
def chat(body: ChatIn, db: Session = Depends(get_db)):
    return orchestrator.chat(db, body.message, body.conversation_id)


@router.post("/api/chat/stream")
def chat_stream(body: ChatIn, db: Session = Depends(get_db)):
    result = orchestrator.chat(db, body.message, body.conversation_id)

    def events():
        for chunk in re.findall(r"\S+\s*", result["reply"]):
            yield f"data: {json.dumps({'delta': chunk})}\n\n"
        yield ("data: " + json.dumps({"done": True,
                                      "conversation_id": result["conversation_id"],
                                      "mode": result["mode"],
                                      "provider": result["provider"],
                                      "model": result["model"],
                                      "action_hint":
                                          result.get("action_hint")}) + "\n\n")

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/api/conversations")
def list_conversations(db: Session = Depends(get_db)):
    return [{"id": c.id, "title": c.title, "created_at": iso(c.created_at),
             "message_count": len(c.messages)}
            for c in db.query(Conversation).order_by(Conversation.id.desc()).all()]


@router.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: int, db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(404, "Conversation not found.")
    return {"id": conv.id, "title": conv.title,
            "messages": [{"role": m.role, "content": m.content,
                          "created_at": iso(m.created_at)} for m in conv.messages]}


@router.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(404, "Conversation not found.")
    db.delete(conv)
    db.commit()
    audit(db, "conversation.delete", f"#{conversation_id}")
    return {"ok": True}


# ---------------------------------------------------------------- memories
def _memory_dict(m):
    return {"id": m.id, "key": m.key, "value": m.value,
            "created_at": iso(m.created_at), "updated_at": iso(m.updated_at)}


@router.get("/api/memories")
def list_memories(db: Session = Depends(get_db)):
    return [_memory_dict(m) for m in db.query(Memory).order_by(Memory.id).all()]


@router.post("/api/memories")
def create_memory(body: MemoryIn, db: Session = Depends(get_db)):
    m = Memory(key=body.key, value=body.value)
    db.add(m)
    db.commit()
    db.refresh(m)
    audit(db, "memory.create", f"{m.key}={m.value}")
    return _memory_dict(m)


@router.put("/api/memories/{memory_id}")
def update_memory(memory_id: int, body: MemoryIn, db: Session = Depends(get_db)):
    m = db.get(Memory, memory_id)
    if not m:
        raise HTTPException(404, "Memory not found.")
    m.key, m.value = body.key, body.value
    db.commit()
    db.refresh(m)
    audit(db, "memory.update", f"#{m.id} {m.key}")
    return _memory_dict(m)


@router.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: int, db: Session = Depends(get_db)):
    m = db.get(Memory, memory_id)
    if not m:
        raise HTTPException(404, "Memory not found.")
    db.delete(m)
    db.commit()
    audit(db, "memory.delete", f"#{memory_id}")
    return {"ok": True}


# ---------------------------------------------------------------- projects
def _project_dict(p):
    return {"id": p.id, "name": p.name, "path": p.path,
            "description": p.description or "", "created_at": iso(p.created_at)}


@router.get("/api/projects")
def list_projects(db: Session = Depends(get_db)):
    return [_project_dict(p) for p in db.query(Project).order_by(Project.id).all()]


@router.post("/api/projects")
def create_project(body: ProjectIn, db: Session = Depends(get_db)):
    settings = current_settings(db)
    resolved = resolve_inside(settings["workspace_root"], body.path)
    if resolved is None:
        raise HTTPException(400, "Project path must be inside the workspace root "
                                 f"({settings['workspace_root']}).")
    resolved.mkdir(parents=True, exist_ok=True)
    p = Project(name=body.name, path=str(resolved), description=body.description or "")
    db.add(p)
    db.commit()
    db.refresh(p)
    audit(db, "project.create", f"#{p.id} {p.name} {p.path}")
    return _project_dict(p)


def _get_project(db, project_id):
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found.")
    return p


@router.get("/api/projects/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db)):
    return _project_dict(_get_project(db, project_id))


@router.delete("/api/projects/{project_id}")
def delete_project(project_id: int, db: Session = Depends(get_db)):
    p = _get_project(db, project_id)
    db.delete(p)
    db.commit()
    audit(db, "project.delete", f"#{project_id} {p.name} (files on disk kept)")
    return {"ok": True}


@router.get("/api/projects/{project_id}/files")
def project_files(project_id: int, db: Session = Depends(get_db)):
    p = _get_project(db, project_id)
    root = Path(p.path)
    if not root.is_dir():
        raise HTTPException(404, f"Project folder does not exist: {p.path}")
    return {"files": tools.walk_files(root, limit=500)}


@router.post("/api/projects/{project_id}/ask")
def project_ask(project_id: int, body: ProjectAskIn, db: Session = Depends(get_db)):
    p = _get_project(db, project_id)
    root = Path(p.path)
    if not root.is_dir():
        raise HTTPException(404, f"Project folder does not exist: {p.path}")
    keywords = [w for w in re.findall(r"[a-z0-9_]+", body.question.lower()) if len(w) > 3]
    candidates = []
    for entry in tools.walk_files(root, limit=500):
        if entry["is_dir"]:
            continue
        path = root / entry["path"]
        if not tools.is_text_file(path) or entry["size"] > 500_000:
            continue
        score = 0
        name = path.name.lower()
        if name.startswith("readme"):
            score += 5
        score += sum(2 for k in keywords if k in entry["path"].lower())
        try:
            content, _ = tools.read_text(path, cap=50_000)
        except OSError:
            continue
        score += sum(1 for k in keywords if k in content.lower())
        candidates.append((score, entry["path"], content))
    candidates.sort(key=lambda c: -c[0])
    chosen = candidates[:8]
    files_used = [c[1] for c in chosen]
    settings = current_settings(db)
    if providers.is_configured(settings["provider"]) and chosen:
        context = "\n\n".join(f"--- {path} ---\n{content[:4000]}" for _, path, content in chosen)
        try:
            answer = providers.chat_llm(
                settings["provider"], settings["model"],
                [{"role": "user", "content":
                  f"Answer using only these project files.\n\n{context}\n\nQuestion: {body.question}"}])
            mode = "llm"
        except providers.ProviderError as e:
            answer = f"LLM error: {e}"
            mode = "llm"
    else:
        mode = "local-demo"
        if not chosen:
            answer = "No readable text files found in this project yet."
        else:
            parts = [f"Local extractive answer (no LLM configured) from {len(chosen)} file(s):"]
            for _, path, content in chosen:
                excerpt = ""
                for line in content.splitlines():
                    if any(k in line.lower() for k in keywords) and line.strip():
                        excerpt = line.strip()[:300]
                        break
                parts.append(f"\n• {path}: {excerpt or tools.summarize_text(content, 2)[:300]}")
            answer = "\n".join(parts)
    audit(db, "project.ask", f"#{p.id} {body.question[:120]}")
    return {"answer": answer, "files_used": files_used, "mode": mode}


# ---------------------------------------------------------------- agents
@router.get("/api/agents")
def list_agents():
    return AGENTS


@router.post("/api/agents/{agent_id}/run")
def run_agent(agent_id: str, body: AgentRunIn, db: Session = Depends(get_db)):
    if agent_id not in {a["id"] for a in AGENTS}:
        raise HTTPException(404, f"Unknown agent '{agent_id}'.")
    payload = {"input": body.input, "url": body.url, "path": body.path}
    task = create_task(db, title=body.input[:120], description=body.input,
                       agent=agent_id, payload=payload)
    audit(db, "agent.run", f"{agent_id} task=#{task.id} status={task.status}")
    return serialize_task(task)


# ---------------------------------------------------------------- tasks
@router.get("/api/tasks")
def list_tasks(db: Session = Depends(get_db)):
    return [serialize_task(t) for t in db.query(Task).order_by(Task.id.desc()).all()]


@router.post("/api/tasks")
def create_task_route(body: TaskIn, db: Session = Depends(get_db)):
    if body.agent and body.agent not in {a["id"] for a in AGENTS}:
        raise HTTPException(400, f"Unknown agent '{body.agent}'.")
    task = create_task(db, title=body.title, description=body.description or "",
                       agent=body.agent or "general")
    return serialize_task(task)


def _get_task(db, task_id):
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(404, "Task not found.")
    return t


@router.get("/api/tasks/{task_id}")
def get_task(task_id: int, db: Session = Depends(get_db)):
    return serialize_task(_get_task(db, task_id))


@router.post("/api/tasks/{task_id}/approve")
def approve(task_id: int, db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    if task.status != "Waiting for approval":
        raise HTTPException(400, f"Task is '{task.status}', not waiting for approval.")
    return serialize_task(approve_task(db, task))


@router.post("/api/tasks/{task_id}/reject")
def reject(task_id: int, db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    if task.status in TERMINAL:
        raise HTTPException(400, f"Task is already '{task.status}'.")
    task.status = "Cancelled"
    task.progress = 100
    task.result = "Rejected by you; nothing was executed."
    db.commit()
    audit(db, "task.reject", f"#{task.id} {task.title}")
    manager.broadcast({"type": "task_update", "task": serialize_task(task)})
    return serialize_task(task)


@router.post("/api/tasks/{task_id}/cancel")
def cancel(task_id: int, db: Session = Depends(get_db)):
    task = _get_task(db, task_id)
    if task.status in TERMINAL:
        raise HTTPException(400, f"Task is already '{task.status}'.")
    task.status = "Cancelled"
    task.progress = 100
    task.result = "Cancelled by you."
    db.commit()
    audit(db, "task.cancel", f"#{task.id} {task.title}")
    manager.broadcast({"type": "task_update", "task": serialize_task(task)})
    return serialize_task(task)


# ---------------------------------------------------------------- automations
def _automation_dict(a):
    return {"id": a.id, "name": a.name, "description": a.description or "",
            "schedule_minutes": a.schedule_minutes, "action_type": a.action_type,
            "payload": a.payload or "", "enabled": bool(a.enabled),
            "last_run_at": iso(a.last_run_at), "next_run_at": iso(a.next_run_at),
            "run_count": a.run_count or 0, "created_at": iso(a.created_at)}


def _validate_action(action_type):
    if action_type not in ("task", "memory_note", "status_check"):
        raise HTTPException(400, "action_type must be 'task', 'memory_note' or 'status_check'.")


@router.get("/api/automations")
def list_automations(db: Session = Depends(get_db)):
    return [_automation_dict(a) for a in db.query(Automation).order_by(Automation.id).all()]


@router.post("/api/automations")
def create_automation(body: AutomationIn, db: Session = Depends(get_db)):
    _validate_action(body.action_type)
    a = Automation(name=body.name, description=body.description or "",
                   schedule_minutes=body.schedule_minutes, action_type=body.action_type,
                   payload=body.payload or "", enabled=True,
                   next_run_at=_now() + timedelta(minutes=body.schedule_minutes))
    db.add(a)
    db.commit()
    db.refresh(a)
    audit(db, "automation.create", f"#{a.id} {a.name}")
    return _automation_dict(a)


def _get_automation(db, automation_id):
    a = db.get(Automation, automation_id)
    if not a:
        raise HTTPException(404, "Automation not found.")
    return a


@router.put("/api/automations/{automation_id}")
def update_automation(automation_id: int, body: AutomationPatch,
                      db: Session = Depends(get_db)):
    a = _get_automation(db, automation_id)
    data = body.model_dump(exclude_none=True)
    if "action_type" in data:
        _validate_action(data["action_type"])
    for key, value in data.items():
        setattr(a, key, value)
    if "schedule_minutes" in data or data.get("enabled"):
        a.next_run_at = _now() + timedelta(minutes=a.schedule_minutes)
    db.commit()
    db.refresh(a)
    audit(db, "automation.update", f"#{a.id} {json.dumps(data)}")
    return _automation_dict(a)


@router.delete("/api/automations/{automation_id}")
def delete_automation(automation_id: int, db: Session = Depends(get_db)):
    a = _get_automation(db, automation_id)
    db.delete(a)
    db.commit()
    audit(db, "automation.delete", f"#{automation_id}")
    return {"ok": True}


@router.post("/api/automations/{automation_id}/run")
def run_automation(automation_id: int, db: Session = Depends(get_db)):
    a = _get_automation(db, automation_id)
    result = execute_automation(db, a)
    db.refresh(a)
    out = _automation_dict(a)
    out["result"] = result
    return out


# ---------------------------------------------------------------- files
def _workspace(db):
    return Path(current_settings(db)["workspace_root"]).resolve()


def _inside_or_403(db, path):
    root = _workspace(db)
    resolved = resolve_inside(str(root), path or ".")
    if resolved is None:
        raise HTTPException(403, "Path is outside the workspace root; access denied.")
    return root, resolved


@router.get("/api/files")
def list_files(path: str = Query("."), db: Session = Depends(get_db)):
    root, target = _inside_or_403(db, path)
    if not target.exists():
        raise HTTPException(404, f"Path not found: {path}")
    if target.is_file():
        return {"path": path, "entries": [{"name": target.name, "path": path,
                                           "is_dir": False, "size": target.stat().st_size}]}
    rel = target.relative_to(root).as_posix() if target != root else "."
    return {"path": rel, "entries": tools.list_dir(target, root)}


@router.get("/api/files/read")
def read_file(path: str = Query(...), db: Session = Depends(get_db)):
    root, target = _inside_or_403(db, path)
    if not target.is_file():
        raise HTTPException(404, f"File not found: {path}")
    if not tools.is_text_file(target):
        raise HTTPException(400, "Only text files can be read.")
    content, truncated = tools.read_text(target, cap=200_000)
    audit(db, "file.read", path)
    return {"path": path, "content": content, "truncated": truncated}


@router.get("/api/files/search")
def search_files(q: str = Query(..., min_length=1), db: Session = Depends(get_db)):
    root = _workspace(db)
    return {"results": tools.search_files(root, q)}


# ---------------------------------------------------------------- research/browser/computer
@router.post("/api/research")
def research(body: ResearchIn, db: Session = Depends(get_db)):
    audit(db, "research", body.url or body.query or "")
    if body.url:
        if not tools.valid_http_url(body.url):
            return {"title": "", "summary": "", "sources": [], "mode": "error",
                    "error": "URL must start with http:// or https://"}
        try:
            page = tools.fetch_url(body.url)
        except httpx.HTTPError as e:
            return {"title": "", "summary": "", "sources": [], "mode": "error",
                    "error": f"Could not fetch that URL (network error): {e}"}
        return {"title": page["title"], "summary": tools.summarize_text(page["text"], 8),
                "sources": [{"title": page["title"], "url": body.url,
                             "snippet": page["text"][:300]}], "mode": "extractive"}
    if not body.query:
        return {"title": "", "summary": "", "sources": [], "mode": "error",
                "error": "Provide a query or a url."}
    try:
        results = tools.ddg_search(body.query)
    except httpx.HTTPError as e:
        return {"title": body.query, "summary": "", "sources": [], "mode": "error",
                "error": f"Web search unreachable (network error): {e}"}
    summary = " ".join(r["snippet"] for r in results if r["snippet"])[:1200]
    return {"title": body.query, "summary": summary, "sources": results, "mode": "extractive"}


@router.post("/api/browser/fetch")
def browser_fetch(body: BrowserFetchIn, db: Session = Depends(get_db)):
    if not tools.valid_http_url(body.url):
        raise HTTPException(400, "URL must start with http:// or https://")
    try:
        page = tools.fetch_url(body.url)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not fetch that URL (network error): {e}")
    audit(db, "browser.fetch", body.url)
    return {"url": page["url"], "title": page["title"], "text": page["text"][:8000]}


@router.get("/api/computer/status")
def computer_status():
    from ..operator import core as operator_core

    avail = operator_core.availability()
    if avail["available"] and avail["mock"]:
        message = ("Operator is in MOCK mode (synthetic screen, no real control). "
                   "Unset ULTRON_OPERATOR_MOCK on Windows for real mouse/keyboard.")
    elif avail["available"]:
        message = ("Operator ready: screenshot, mouse and keyboard control are "
                   "available with approval gating and emergency stop.")
    else:
        message = avail["reason"]
    return {"screenshot_supported": avail["available"],
            "mouse_keyboard": avail["available"],
            "mock": avail["mock"], "screen": avail["screen"],
            "emergency_stopped": operator_core.emergency_stopped(),
            "message": message}


@router.get("/api/computer/screenshot")
def computer_screenshot(db: Session = Depends(get_db)):
    import base64 as _b64

    from ..operator import core as operator_core

    try:
        shot = operator_core.take_screenshot(fmt="png")
    except operator_core.OperatorUnavailable as e:
        raise HTTPException(501, str(e))
    audit(db, "computer.screenshot", f"{shot['width']}x{shot['height']}")
    operator_core.log_action(db, "screenshot", {}, "safe", "executed",
                             f"{shot['width']}x{shot['height']} (computer endpoint)")
    return Response(content=_b64.b64decode(shot["image_base64"]),
                    media_type="image/png")


# ---------------------------------------------------------------- audit + websocket
@router.get("/api/audit")
def list_audit(db: Session = Depends(get_db)):
    return [{"id": a.id, "action": a.action, "detail": a.detail or "",
             "created_at": iso(a.created_at)}
            for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(100).all()]


@router.websocket("/ws/tasks")
async def ws_tasks(ws: WebSocket):
    await manager.connect(ws)
    try:
        await ws.send_text(json.dumps({"type": "hello"}))
        while True:
            msg = await ws.receive_text()
            try:
                data = json.loads(msg)
            except ValueError:
                data = {}
            if data.get("type") == "ping" or msg.strip().lower() == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        manager.disconnect(ws)
