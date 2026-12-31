"""Assistant action layer tests: chat commands must act, not chatbot-refuse.

Regression for 2026-12-24: Moulish typed "open chrome" in AI Chat and the
local model replied it could not open applications. Clear action commands
are now routed to ULTRON's allowlisted app/site launcher before the LLM.
"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ultron-actions-test-"))
os.environ.setdefault("ULTRON_DB_URL", f"sqlite:///{(_TMP / 'test.db').as_posix()}")
os.environ.setdefault("ULTRON_WORKSPACE", str(_TMP))
os.environ.setdefault("ULTRON_BRAIN_DIR", str(_TMP / "brain_data"))
for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
           "ANTHROPIC_API_KEY", "OLLAMA_BASE_URL"):
    os.environ.setdefault(_k, "")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core import actions  # noqa: E402
from app.main import app  # noqa: E402
from app.operator import core as operator_core  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_parse_open_commands():
    assert actions.parse_open_command("open chrome") == (
        "app", "chrome", "Google Chrome")
    assert actions.parse_open_command("Open Chrome.") == (
        "app", "chrome", "Google Chrome")
    assert actions.parse_open_command("please launch vs code") == (
        "app", "vscode", "Visual Studio Code")
    assert actions.parse_open_command("open file explorer")[1] == "explorer"
    assert actions.parse_open_command("open youtube")[0] == "url"
    assert actions.parse_open_command("open youtube.com")[1] == \
        "https://youtube.com"
    assert actions.parse_open_command("open spotify")[0] == "unknown"
    assert actions.parse_open_command("what is chrome") is None
    assert actions.parse_open_command("tell me a joke") is None


def test_chat_open_chrome_launches_app(client, monkeypatch):
    launched = []
    monkeypatch.setattr(actions, "launch_app",
                        lambda key: launched.append(key) or "Google Chrome")
    r = client.post("/api/chat", json={"message": "open chrome"}).json()
    assert launched == ["chrome"]
    assert r["mode"] == "assistant-action"
    assert "Opening Google Chrome" in r["reply"]
    assert "language model" not in r["reply"].lower()


def test_chat_open_website(client, monkeypatch):
    opened = []
    monkeypatch.setattr(actions, "open_url",
                        lambda url: opened.append(url) or url)
    r = client.post("/api/chat", json={"message": "open youtube"}).json()
    assert opened == ["https://www.youtube.com"]
    assert "Opening" in r["reply"]


def test_chat_unknown_app_guides_to_operator(client):
    r = client.post("/api/chat", json={"message": "open spotify"}).json()
    assert "operator: open spotify" in r["reply"]


def test_chat_remember_and_recall(client):
    r = client.post("/api/chat", json={
        "message": "remember my name is Moulish"}).json()
    assert "Moulish" in r["reply"]
    r = client.post("/api/chat", json={
        "message": "what do you remember about me?"}).json()
    assert "Moulish" in r["reply"]


def test_windows_candidate_paths_cover_chrome(monkeypatch):
    monkeypatch.setenv("ProgramFiles", "/tmp/pf")
    monkeypatch.setenv("ProgramFiles(x86)", "/tmp/pf86")
    monkeypatch.setenv("LOCALAPPDATA", "/tmp/local")
    paths = operator_core._windows_candidate_paths("chrome")
    assert paths and all(p.endswith("chrome.exe") for p in paths)
    assert any("Google" in p and "Chrome" in p for p in paths)
    edge = operator_core._windows_candidate_paths("edge")
    assert edge and all(p.endswith("msedge.exe") for p in edge)
