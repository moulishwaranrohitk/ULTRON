"""ULTRON backend entry point.

Run from the backend/ folder:
    uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
import asyncio
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api.brain_routes import router as brain_router
from .api.builder_routes import router as builder_router
from .api.callme_routes import router as callme_router
from .api.opensky_routes import router as opensky_router
from .api.reminder_routes import router as reminder_router
from .api.operator_routes import router as operator_router
from .api.routes import router
from .api.voice_routes import router as voice_router
from .automation.scheduler import scheduler_loop
from .brain import local as local_brain
from .config import PROJECT_ROOT, VERSION
from .db import SessionLocal, init_db
from .operator.loop import prune_old_screenshots


def maybe_autostart_brain(db=None):
    """Start the downloaded local brain on backend startup.

    Runs when a model is downloaded AND the brain_autostart setting is
    on (default). ULTRON_BRAIN_AUTOSTART=0/1 in the environment
    overrides the setting (tests/support). Starting never changes the
    Chat/Operator provider selection — no silent switch. Returns the
    brain status dict when a start was attempted, else None. Failures
    are recorded in brain status (error/log_tail), never raised.
    """
    env = (os.environ.get("ULTRON_BRAIN_AUTOSTART") or "").strip().lower()
    if env in ("0", "false", "no", "off"):
        return None
    from .memory.store import current_settings

    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        settings = current_settings(db)
    finally:
        if own_session:
            db.close()
    if env not in ("1", "true", "yes", "on") \
            and not settings.get("brain_autostart", True):
        return None
    mgr = local_brain.manager
    try:
        mgr.set_engine(settings.get("brain_engine", "cpu"))
    except Exception:
        pass
    if mgr.is_running() or getattr(mgr, "is_starting", lambda: False)():
        return mgr.status()
    installed = [e["id"] for e in local_brain.CATALOG
                 if mgr.model_installed(e)]
    # GPU preference with only the CPU engine downloaded still
    # autostarts (start() falls back with a visible status message).
    if not installed or not (mgr.find_binary() or mgr.find_binary("cpu")):
        return None
    selected = settings.get("model") or ""
    model_id = selected if selected in installed else installed[0]
    try:
        status = mgr.start(model_id)
        print(f"[ULTRON] Brain auto-start: {model_id} "
              f"(state={status['state']}).", flush=True)
        return status
    except local_brain.BrainError as e:
        print(f"[ULTRON] Brain auto-start failed: {e}", flush=True)
        return mgr.status()


def autostart_brain_background():
    """Run maybe_autostart_brain() on a daemon thread.

    Backend startup must never block on the brain (model checks, port
    probe, engine spawn): the HUD/health come up immediately, the
    brain loads behind them, and any failure is logged here and
    surfaced via brain status error/log_tail. Returns the thread.
    """
    def _run():
        try:
            maybe_autostart_brain()
        except Exception as e:  # never take the backend down with it
            print(f"[ULTRON] Brain auto-start skipped: {e}", flush=True)

    thread = threading.Thread(target=_run, daemon=True,
                              name="ultron-brain-autostart")
    thread.start()
    return thread


@asynccontextmanager
async def lifespan(app):
    init_db()
    # Auto-start the downloaded brain (setting default on) in the
    # background: downloaded-but-not-started is exactly the state
    # this fixes, without delaying backend/HUD startup.
    autostart_brain_background()
    # Screenshot-thumbnail retention (7 days / newest 20 finished runs).
    # Cleanup is best-effort: it must never stop the backend from starting.
    try:
        with SessionLocal() as db:
            cleared = prune_old_screenshots(db)
        if cleared:
            print(f"[ULTRON] Cleared {cleared} old Operator screenshot "
                  "thumbnail(s); run history text was kept.", flush=True)
    except Exception as e:
        print(f"[ULTRON] Screenshot cleanup skipped: {e}", flush=True)
    task = asyncio.create_task(scheduler_loop())
    try:
        yield
    finally:
        task.cancel()
        local_brain.manager.stop()  # never orphan the engine subprocess


app = FastAPI(title="ULTRON Backend", version=VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173",
                   "http://localhost:8000", "http://127.0.0.1:8000",
                   "tauri://localhost", "https://tauri.localhost", "http://tauri.localhost"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(operator_router)
app.include_router(brain_router)
app.include_router(voice_router)
app.include_router(opensky_router)
app.include_router(reminder_router)
app.include_router(callme_router)
app.include_router(builder_router)


def frontend_dist_dir():
    """Built frontend folder, or None. ULTRON_FRONTEND_DIST overrides
    (tests); default is <project>/frontend/dist."""
    override = os.environ.get("ULTRON_FRONTEND_DIST")
    dist = Path(override) if override else PROJECT_ROOT / "frontend" / "dist"
    return dist if (dist / "index.html").is_file() else None


def mount_frontend(app, dist):
    """Serve the built HUD from the backend itself (desktop-app mode).

    API/WS routes are registered before this is called and always win;
    the catch-all only handles GET page/asset requests, returns a JSON
    404 for unknown /api/* paths, and falls back to index.html for SPA
    routes. In dev, Vite on 5173 keeps working exactly as before.
    """
    dist = Path(dist).resolve()
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)),
                  name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith(("api/", "ws/")) or full_path in ("api", "ws"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (dist / full_path).resolve() if full_path else dist
        if full_path and candidate.is_file() and \
                str(candidate).startswith(str(dist) + os.sep):
            return FileResponse(str(candidate))
        return FileResponse(str(dist / "index.html"))


_dist = frontend_dist_dir()
if _dist is not None:
    mount_frontend(app, _dist)

init_db()  # also create tables when imported without lifespan (e.g. tests)
