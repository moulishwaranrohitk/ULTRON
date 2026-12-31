"""v0.7.0 Builder Agent + launcher.log fix tests."""
import os
from pathlib import Path

import pytest

from app.builder import core as builder
from app.core import actions

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def builder_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("ULTRON_BUILDER_ROOT", str(tmp_path / "built"))
    return tmp_path


def test_create_requires_confirm():
    with pytest.raises(builder.BuilderError):
        builder.create_project("portfolio", "Mine")


@pytest.mark.parametrize("template", list(builder.TEMPLATES))
def test_create_each_template_and_check_passes(template):
    r = builder.create_project(template, f"My {template}", confirm=True)
    folder = Path(r["folder"])
    for f in ("index.html", "style.css", "app.js", "README.md"):
        assert (folder / f).exists(), f
    assert r["check"]["ok"], r["check"]["issues"]
    assert builder.list_projects()[0]["slug"] == r["slug"]


def test_no_overwrite_without_approval():
    builder.create_project("todo", "Tasks", confirm=True)
    with pytest.raises(builder.BuilderError):
        builder.create_project("todo", "Tasks", confirm=True)
    r = builder.create_project("todo", "Tasks", confirm=True,
                               overwrite=True)
    assert r["check"]["ok"]


def test_slug_sanitised_and_traversal_refused():
    assert builder.slugify("../../etc/passwd") == "etc-passwd"
    r = builder.create_project("landing", "../../Evil Site", confirm=True)
    assert ".." not in r["slug"]
    with pytest.raises(builder.BuilderError):
        builder.preview_file(r["slug"], "../secret.txt")


def test_check_and_fix_broken_project():
    r = builder.create_project("portfolio", "Broken", confirm=True)
    folder = Path(r["folder"])
    (folder / "style.css").unlink()
    (folder / "index.html").write_text(
        "<html><head></head><body>hi", encoding="utf-8")
    check = builder.check_project(r["slug"])
    assert not check["ok"] and len(check["issues"]) >= 3
    with pytest.raises(builder.BuilderError):
        builder.fix_project(r["slug"])  # needs confirm
    fixed = builder.fix_project(r["slug"], confirm=True)
    assert fixed["fixed"] and fixed["check"]["ok"], fixed


def test_unknown_template_refused():
    with pytest.raises(builder.BuilderError):
        builder.plan_project("banking-app", "Money")


@pytest.mark.parametrize("text,template", [
    ("build a portfolio website", "portfolio"),
    ("create a todo app", "todo"),
    ("todo app create pannu", "todo"),
    ("website create pannu", "portfolio"),
    ("make a calculator called My Calc", "calculator"),
    ("build expense tracker", None),  # not a clear template command
])
def test_parse_builder_command(text, template):
    got = actions.parse_builder_command(text)
    if template is None:
        assert got is None or got["template"] in builder.TEMPLATES
    else:
        assert got and got["template"] == template


def test_launcher_log_write_cannot_print_red_error():
    ps1 = (ROOT / "scripts" / "launch-ultron.ps1").read_text(
        encoding="utf-8", errors="replace")
    # The fresh-install bug: Add-Content without -ErrorAction Stop is
    # non-terminating, so try/catch never caught "Stream was not
    # readable". Every log/stamp/pid write must now use Stop.
    for line in ps1.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "Add-Content" in line or (
                "Set-Content" in line and "try" in line):
            assert "-ErrorAction Stop" in line, line
    assert "launcher-fallback.log" in ps1
    assert "New-Item -ItemType Directory -Path $LogDir" in ps1
