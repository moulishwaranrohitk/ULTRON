"""Builder Agent API (v0.7.0). Create/fix need explicit confirm."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..builder import core as builder

router = APIRouter(tags=["builder"])


class BuilderIn(BaseModel):
    template: str = "portfolio"
    name: str = ""
    confirm: bool = False
    overwrite: bool = False


class FixIn(BaseModel):
    confirm: bool = False


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except builder.BuilderError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/builder/templates")
def templates():
    return [{"id": k, "description": v}
            for k, v in builder.TEMPLATES.items()]


@router.post("/api/builder/plan")
def plan(body: BuilderIn):
    return _call(builder.plan_project, body.template, body.name)


@router.post("/api/builder/create")
def create(body: BuilderIn):
    return _call(builder.create_project, body.template, body.name,
                 confirm=body.confirm, overwrite=body.overwrite)


@router.get("/api/builder/projects")
def projects():
    return builder.list_projects()


@router.get("/api/builder/projects/{slug}/check")
def check(slug: str):
    return builder.check_project(slug)


@router.post("/api/builder/projects/{slug}/fix")
def fix(slug: str, body: FixIn):
    return _call(builder.fix_project, slug, confirm=body.confirm)


@router.get("/builder-preview/{slug}/{filename:path}")
def preview(slug: str, filename: str):
    path = _call(builder.preview_file, slug, filename or "index.html")
    return FileResponse(path)
