"""ULTRON Brain API routes (built-in local model download/run control).

Every control on the frontend Brain page maps to one of these endpoints.
Downloads only ever come from the hardcoded official catalog in
app.brain.local; request bodies carry a catalog model_id and nothing else.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..brain import local as local_brain
from ..db import get_db
from ..memory.store import current_settings, set_setting
from ..schemas import BrainModelIn
from ..security.permissions import audit

router = APIRouter()


def _call(fn, *args):
    try:
        return fn(*args)
    except local_brain.BrainError as e:
        raise HTTPException(400, str(e))


def _use_local_brain(db, model_id):
    """Point Chat at ULTRON Brain + this model.

    Operator follows Chat by default, so its vision model is wired too —
    unless Sir explicitly chose a separate Operator provider (for example
    Gemini cloud for speed), which starting the local brain must not
    silently overwrite.
    """
    entry = local_brain.catalog_entry(model_id)
    before = current_settings(db)
    set_setting(db, "provider", "ultron-brain")
    set_setting(db, "model", model_id)
    if before.get("operator_provider") in ("", "ultron-brain"):
        set_setting(db, "vision_model",
                    model_id if entry and entry["kind"] == "vision" else "")
    return current_settings(db)


def _sync_engine(db):
    """Settings are the source of truth for brain_engine; the manager
    holds the live copy. Sync before any start/download so a setting
    changed in another session (or before a restart) takes effect."""
    engine = current_settings(db).get("brain_engine", "cpu")
    setter = getattr(local_brain.manager, "set_engine", None)
    if setter is not None:
        try:
            setter(engine)
        except local_brain.BrainError:
            setter("cpu")
    return engine


@router.get("/api/brain/status")
def brain_status(db: Session = Depends(get_db)):
    settings = current_settings(db)
    return {**local_brain.manager.status(),
            "autostart": settings.get("brain_autostart", True),
            "brain_engine": settings.get("brain_engine", "cpu")}


@router.post("/api/brain/download")
def brain_download(body: BrainModelIn, db: Session = Depends(get_db)):
    if body.start_after:
        return brain_download_and_start(body, db)
    _sync_engine(db)
    status = _call(local_brain.manager.start_download, body.model_id)
    audit(db, "brain.download", body.model_id)
    return status


@router.post("/api/brain/download-and-start")
def brain_download_and_start(body: BrainModelIn,
                             db: Session = Depends(get_db)):
    """One click: download if needed, then start automatically.

    Wires Chat to this model immediately (Operator too, unless a
    separate Operator provider was explicitly chosen). Status carries
    pending_start_model while downloading; state/error/log_tail show
    the outcome honestly.
    """
    _sync_engine(db)
    status = _call(local_brain.manager.download_and_start, body.model_id)
    settings = _use_local_brain(db, body.model_id)
    audit(db, "brain.download_and_start", body.model_id)
    return {**status, "settings": settings}


@router.post("/api/brain/download/cancel")
def brain_download_cancel(db: Session = Depends(get_db)):
    status = _call(local_brain.manager.cancel_download)
    audit(db, "brain.download_cancel", "")
    return status


@router.post("/api/brain/start")
def brain_start(body: BrainModelIn, db: Session = Depends(get_db)):
    _sync_engine(db)
    status = _call(local_brain.manager.start, body.model_id)
    # Pressing Start means "use this as my brain": wire Chat to it
    # immediately (and Operator too, unless a separate Operator provider
    # was explicitly chosen in Settings).
    settings = _use_local_brain(db, body.model_id)
    audit(db, "brain.start", body.model_id)
    return {**status, "settings": settings}


@router.post("/api/brain/stop")
def brain_stop(db: Session = Depends(get_db)):
    status = local_brain.manager.stop()
    audit(db, "brain.stop", status.get("running_model") or "")
    return status


@router.post("/api/brain/use")
def brain_use(body: BrainModelIn, db: Session = Depends(get_db)):
    entry = local_brain.catalog_entry(body.model_id)
    if entry is None:
        raise HTTPException(400, f"Unknown brain model '{body.model_id}'.")
    if not local_brain.manager.model_installed(entry):
        raise HTTPException(
            400, f"{entry['name']} is not downloaded yet. Press Download first.")
    settings = _use_local_brain(db, body.model_id)
    audit(db, "brain.use", body.model_id)
    return {**local_brain.manager.status(), "settings": settings}


@router.delete("/api/brain/models/{model_id}")
def brain_delete_model(model_id: str, db: Session = Depends(get_db)):
    result = _call(local_brain.manager.delete_model, model_id)
    audit(db, "brain.delete_model", model_id)
    return {**result, "status": local_brain.manager.status()}


@router.post("/api/brain/benchmark")
def brain_benchmark(db: Session = Depends(get_db)):
    """Short generation on the running brain -> tokens/sec + engine.

    400 with an honest message when the brain is stopped; never
    fabricates a speed number.
    """
    result = _call(local_brain.manager.benchmark)
    audit(db, "brain.benchmark",
          f"{result.get('model')} {result.get('engine')} "
          f"{result.get('tokens_per_second')} tok/s")
    return result
