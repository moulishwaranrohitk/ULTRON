"""Opensky Bridge API (ULTRON v0.6.0)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..memory.store import current_settings, set_setting
from ..opensky.manager import OpenskyError, manager
from ..security.permissions import audit

router = APIRouter()


class ConfirmIn(BaseModel):
    confirm: bool = False


class SwitchIn(BaseModel):
    engine: str


def _active_engine(db):
    return current_settings(db).get("active_engine", "ultron")


def _raise(error):
    status = {"not_installed": 404, "already_downloading": 409,
              "confirm_required": 400, "not_verified": 409,
              "bad_url": 400, "no_release": 502}.get(error.code, 502)
    raise HTTPException(status, str(error))


@router.get("/api/opensky/status")
def opensky_status(db: Session = Depends(get_db)):
    return manager.status(active_engine=_active_engine(db))


@router.post("/api/opensky/check-release")
def opensky_check_release(db: Session = Depends(get_db)):
    try:
        release = manager.check_release()
    except OpenskyError as e:
        _raise(e)
    audit(db, "opensky.check_release",
          f"version={release.get('version')}")
    return {"release": release,
            "status": manager.status(active_engine=_active_engine(db))}


@router.post("/api/opensky/download")
def opensky_download(body: Optional[ConfirmIn] = None,
                     db: Session = Depends(get_db)):
    if body is None or not body.confirm:
        raise HTTPException(
            400, "Downloading Opensky needs confirm=true, Sir "
                 "(press Install Opensky in the HUD).")
    try:
        download = manager.start_download(confirm=True)
    except OpenskyError as e:
        _raise(e)
    audit(db, "opensky.download_start",
          f"asset={download.get('asset_name')}")
    return {"download": download,
            "status": manager.status(active_engine=_active_engine(db))}


@router.post("/api/opensky/download/cancel")
def opensky_download_cancel(db: Session = Depends(get_db)):
    download = manager.cancel_download()
    audit(db, "opensky.download_cancel", "")
    return {"download": download,
            "status": manager.status(active_engine=_active_engine(db))}


@router.post("/api/opensky/install")
def opensky_install(body: Optional[ConfirmIn] = None,
                    db: Session = Depends(get_db)):
    if body is None or not body.confirm:
        raise HTTPException(
            400, "Installing Opensky needs confirm=true, Sir.")
    try:
        result = manager.install(confirm=True)
    except OpenskyError as e:
        _raise(e)
    audit(db, "opensky.install", f"version={result.get('version')}")
    return {**result,
            "status": manager.status(active_engine=_active_engine(db))}


@router.post("/api/opensky/open")
def opensky_open(db: Session = Depends(get_db)):
    try:
        result = manager.open_opensky()
    except OpenskyError as e:
        _raise(e)
    audit(db, "opensky.open",
          f"already_running={result.get('already_running')}")
    return {**result,
            "status": manager.status(active_engine=_active_engine(db))}


@router.post("/api/opensky/switch")
def opensky_switch(body: SwitchIn, db: Session = Depends(get_db)):
    engine = (body.engine or "").strip().lower()
    if engine not in ("opensky", "ultron"):
        raise HTTPException(400, "engine must be 'opensky' or 'ultron', Sir.")
    if engine == "opensky":
        try:
            result = manager.open_opensky()
        except OpenskyError as e:
            _raise(e)  # nothing is set when Opensky is not installed
        set_setting(db, "active_engine", "opensky")
        audit(db, "opensky.switch", "engine=opensky")
        reply = ("Switching to Skydive Mode, Sir. "
                 "Press Ctrl+Space and speak.")
        return {"ok": True, "active_engine": "opensky", "reply": reply,
                **result,
                "status": manager.status(active_engine="opensky")}
    # Switch back: focus ULTRON, never kill Opensky.
    focused = manager.focus_ultron()
    set_setting(db, "active_engine", "ultron")
    audit(db, "opensky.switch", "engine=ultron")
    reply = ("Back to ULTRON, Sir. Opensky stays open and ready — "
             "say 'switch to opensky' anytime.")
    return {"ok": True, "active_engine": "ultron", "reply": reply,
            "focused": focused,
            "status": manager.status(active_engine="ultron")}
