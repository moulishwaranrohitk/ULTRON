"""ULTRON v0.6.0 deterministic chat commands: Opensky switch matrix
(installed / not), switch-back no-kill, expanded local commands with
Ask-mode approval, point-to locate (mocked vision)."""
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ultron-switch-test-"))
os.environ.setdefault("ULTRON_DB_URL",
                      f"sqlite:///{(_TMP / 'test.db').as_posix()}")
os.environ.setdefault("ULTRON_WORKSPACE", str(_TMP))
os.environ.setdefault("ULTRON_BRAIN_DIR", str(_TMP / "brain_data"))
for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
           "ANTHROPIC_API_KEY", "OLLAMA_BASE_URL", "NVIDIA_API_KEY",
           "AGENTRING_API_KEY"):
    os.environ.setdefault(_k, "")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core import actions, orchestrator  # noqa: E402
from app.main import app  # noqa: E402
from app.operator import core as operator_core  # noqa: E402
from app.operator import locate as locate_mod  # noqa: E402
from app.opensky.manager import OpenskyError  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _chat(client, message):
    return client.post("/api/chat", json={"message": message}).json()


# ---------------------------------------------------------------- parsers
@pytest.mark.parametrize("phrase", [
    "switch to opensky", "opensky mode", "skydive mode",
    "open opensky", "opensky open pannu", "opensky-ku switch pannu",
    "opensky ku maathu", "ஓபன்ஸ்கை திற", "ஓபன்ஸ்கைக்கு மாறு",
])
def test_switch_to_opensky_phrases(phrase):
    assert actions.parse_switch_command(phrase) == {"engine": "opensky"}


@pytest.mark.parametrize("phrase", [
    "switch to ultron", "ultron mode", "back to ultron",
    "ultron-ku switch pannu", "அல்ட்ரானுக்கு மாறு",
])
def test_switch_back_phrases(phrase):
    assert actions.parse_switch_command(phrase) == {"engine": "ultron"}


def test_switch_parser_does_not_hijack_chat():
    assert actions.parse_switch_command("what is opensky") is None
    assert actions.parse_switch_command("tell me about ultron mode") \
        is None


@pytest.mark.parametrize("phrase,action,approval", [
    ("scroll down", "scroll", False),
    ("keezha scroll pannu", "scroll", False),
    ("mela scroll pannu", "scroll", False),
    ("கீழே ஸ்க்ரோல்", "scroll", False),
    ("click", "click_at_pointer", False),
    ("double click", "click_at_pointer", False),
    ("type hello sir", "type_text", True),
    ("press ctrl+a", "hotkey", False),
    ("press ctrl+c", "hotkey", False),
    ("press ctrl+v", "hotkey", True),
    ("ctrl+s", "hotkey", True),
    ("ctrl+x", "hotkey", True),
    ("ctrl+z", "hotkey", True),
    ("ctrl+f", "hotkey", False),
    ("alt+tab", "hotkey", False),
    ("next tab", "hotkey", False),
    ("previous tab", "hotkey", False),
    ("zoom in", "hotkey", False),
    ("zoom out", "hotkey", False),
    ("open downloads", "open_folder", False),
    ("documents open pannu", "open_folder", False),
    ("open desktop", "open_folder", False),
    ("screenshot", "screenshot_clipboard", False),
])
def test_local_command_parser(phrase, action, approval):
    cmd = actions.parse_local_command(phrase)
    assert cmd is not None and cmd["action"] == action
    assert cmd["approval"] is approval


def test_point_parser_variants():
    assert actions.parse_point_command(
        "point to the search box")["target"] == "search box"
    assert actions.parse_point_command(
        "enga iruku chrome")["target"] == "chrome"
    assert actions.parse_point_command(
        "chrome enga iruku")["target"] == "chrome"
    assert actions.parse_point_command(
        "குரோம் எங்கே இருக்கு")["target"] == "குரோம்"


# ---------------------------------------------------------------- switch chat
def test_chat_switch_installed_sets_engine(client, monkeypatch):
    opened = []
    monkeypatch.setattr(orchestrator.opensky_manager, "open_opensky",
                        lambda: opened.append(True) or {"ok": True})
    r = _chat(client, "switch to opensky")
    assert r["mode"] == "assistant-action"
    assert r["reply"] == ("Switching to Skydive Mode, Sir. "
                          "Press Ctrl+Space and speak.")
    assert opened == [True]
    assert client.get("/api/status").json()["active_engine"] == "opensky"
    r = _chat(client, "opensky open pannu")
    assert "Ctrl+Space" in r["reply"] and "Sir" in r["reply"]


def test_chat_switch_not_installed_honest_no_download(client, monkeypatch):
    def _raise():
        raise OpenskyError("not installed", code="not_installed")

    monkeypatch.setattr(orchestrator.opensky_manager, "open_opensky",
                        _raise)
    client.post("/api/opensky/switch", json={"engine": "ultron"})
    r = _chat(client, "skydive mode")
    assert "Install Opensky" in r["reply"] and "Sir" in r["reply"]
    # Nothing set, nothing downloaded.
    assert client.get("/api/status").json()["active_engine"] == "ultron"
    status = client.get("/api/opensky/status").json()
    assert status["download"]["state"] != "downloading"


def test_chat_switch_back_never_kills(client, monkeypatch):
    focused = []
    monkeypatch.setattr(orchestrator.opensky_manager, "focus_ultron",
                        lambda: focused.append(True) or True)
    r = _chat(client, "back to ultron")
    assert r["reply"].startswith("Back to ULTRON, Sir.")
    assert "stays open" in r["reply"]
    assert focused == [True]
    assert client.get("/api/status").json()["active_engine"] == "ultron"


# ---------------------------------------------------------------- local chat
@pytest.fixture()
def executed(monkeypatch):
    calls = []
    monkeypatch.setattr(
        operator_core, "execute_action",
        lambda action, params=None: calls.append((action, params))
        or {"ok": True})
    monkeypatch.setattr(operator_core, "mouse_position",
                        lambda: (640, 400))
    monkeypatch.setattr(operator_core, "open_folder",
                        lambda folder: {"ok": True, "folder": folder,
                                        "path": f"/home/sir/{folder}"})
    monkeypatch.setattr(operator_core, "screenshot_to_clipboard",
                        lambda: {"ok": True})
    return calls


def test_chat_scroll_click_zoom_tab_execute(client, executed):
    _chat(client, "keezha scroll pannu")
    _chat(client, "click")
    _chat(client, "zoom in")
    _chat(client, "next tab")
    _chat(client, "open downloads")
    assert ("scroll", {"amount": -600}) in executed
    assert ("click", {"x": 640, "y": 400, "button": "left",
                      "clicks": 1}) in executed
    assert ("hotkey", {"keys": ["ctrl", "="]}) in executed
    assert ("hotkey", {"keys": ["ctrl", "tab"]}) in executed


def test_chat_type_requires_approval_in_ask_mode(client, executed):
    client.put("/api/settings", json={"operator_mode": "ask"})
    r = _chat(client, "type hello sir")
    assert "confirm: type hello sir" in r["reply"]
    assert not any(a == "type_text" for a, _p in executed)
    r = _chat(client, "confirm: type hello sir")
    assert "Done, Sir" in r["reply"]
    assert ("type_text", {"text": "hello sir"}) in executed


def test_chat_paste_requires_approval_safe_hotkey_does_not(
        client, executed):
    client.put("/api/settings", json={"operator_mode": "ask"})
    _chat(client, "press ctrl+a")
    assert ("hotkey", {"keys": ["ctrl", "a"]}) in executed
    r = _chat(client, "press ctrl+v")
    assert "confirm:" in r["reply"]
    assert ("hotkey", {"keys": ["ctrl", "v"]}) not in executed


def test_chat_type_executes_in_auto_mode(client, executed):
    client.put("/api/settings", json={"operator_mode": "auto"})
    try:
        r = _chat(client, "type auto hello")
        assert "Done, Sir" in r["reply"]
        assert ("type_text", {"text": "auto hello"}) in executed
    finally:
        client.put("/api/settings", json={"operator_mode": "ask"})


def test_chat_screenshot_clipboard_honest_failure(client, monkeypatch):
    def _fail():
        raise operator_core.OperatorUnavailable(
            "Screenshot-to-clipboard needs pywin32 on this PC, Sir.")

    monkeypatch.setattr(operator_core, "screenshot_to_clipboard", _fail)
    r = _chat(client, "screenshot")
    assert "pywin32" in r["reply"] and "Sir" in r["reply"]


# ---------------------------------------------------------------- locate
def test_locate_mocked_vision_moves_never_clicks(monkeypatch):
    from app.brain import providers

    monkeypatch.setattr(providers, "is_configured", lambda p: True)
    moves = []
    result = locate_mod.locate_target(
        "search box",
        {"provider": "gemini", "operator_provider": "",
         "vision_model": ""},
        move=True,
        vision_fn=lambda *a, **k: '{"x": 320, "y": 200, '
                                  '"thought": "top centre"}',
        screenshot_fn=lambda: {"image_base64": "x", "format": "jpeg",
                               "width": 640, "height": 400,
                               "scale": 0.5},
        execute_fn=lambda action, params: moves.append((action, params)))
    assert result["x"] == 320 and result["screen_x"] == 640
    assert result["screen_y"] == 400
    assert result["provider"] == "gemini" and result["thought"]
    assert moves == [("mouse_move", {"x": 640, "y": 400})]
    assert result["clicked"] is False


def test_locate_api_and_chat_point(client, monkeypatch):
    monkeypatch.setattr(
        locate_mod, "locate_target",
        lambda target, settings, move=False: {
            "target": target, "x": 10, "y": 20, "screen_x": 20,
            "screen_y": 40, "provider": "gemini", "model": "m",
            "thought": "there", "moved": move, "clicked": False})
    r = client.post("/api/operator/locate",
                    json={"target": "chrome icon", "move": True}).json()
    assert r["screen_x"] == 20 and r["moved"] is True
    assert r["clicked"] is False
    r = _chat(client, "point to chrome icon")
    assert "(20, 40)" in r["reply"] and "without" in r["reply"]
