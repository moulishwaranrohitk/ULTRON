"""Operator tests: validation, safety, approval gating, agent loop, vision.

Headless-safe: a MockDriver is injected per-test (never the real desktop),
and no network/API keys are used (vision HTTP is mocked via httpx transport).
When run together with test_api.py, that module imports the app first with a
temp DB; when run alone, this module sets up its own temp DB before import.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

if "app.main" not in sys.modules:
    _TMP = Path(tempfile.mkdtemp(prefix="ultron-operator-test-"))
    (_TMP / "workspace").mkdir(parents=True)
    os.environ["ULTRON_DB_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
    os.environ["ULTRON_WORKSPACE"] = str(_TMP / "workspace")
    os.environ["ULTRON_BRAIN_DIR"] = str(_TMP / "brain_data")
    for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
               "ANTHROPIC_API_KEY", "OLLAMA_BASE_URL"):
        os.environ[_k] = ""

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.brain import providers  # noqa: E402
from app.main import app  # noqa: E402
from app.operator import core, loop, planner  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def mock_driver():
    driver = core.MockDriver()
    core.set_driver(driver)
    core.clear_emergency_stop()
    yield driver
    core.clear_emergency_stop()
    core.set_driver(None)


def wait_for_run(client, run_id, statuses, timeout=15):
    deadline = time.time() + timeout
    body = None
    while time.time() < deadline:
        body = client.get(f"/api/operator/runs/{run_id}").json()
        if body["status"] in statuses:
            return body
        time.sleep(0.1)
    raise AssertionError(f"run {run_id} never reached {statuses}; last={body}")


# ---------------------------------------------------------------- validation
@pytest.mark.parametrize("action,params", [
    ("click", {"x": 99999, "y": 10}),                 # out of bounds
    ("click", {"x": -1, "y": 10}),                    # negative
    ("click", {"x": "left", "y": 10}),                # not a number
    ("click", {"y": 10}),                             # missing x
    ("press_key", {"key": "super-secret-key"}),       # key not allowlisted
    ("hotkey", {"keys": ["ctrl", "alt", "shift", "a", "b"]}),  # too many keys
    ("hotkey", {"keys": "ctrl+s"}),                   # not a list
    ("type_text", {"text": "x" * 2001}),              # too long
    ("clipboard_set", {"text": "x" * 5001}),          # too long
    ("open_url", {"url": "ftp://example.com"}),       # bad scheme
    ("open_url", {"url": "javascript:alert(1)"}),     # bad scheme
    ("open_url", {"url": "example.com"}),             # no scheme
    ("open_app", {"app": "cmd"}),                     # shell not allowlisted
    ("open_app", {"app": "powershell"}),
    ("open_app", {"app": "terminal"}),
    ("wait", {"seconds": 31}),
    ("scroll", {"amount": 0}),
    ("nope", {}),                                     # unknown action
])
def test_action_validation_rejects_bad_params(action, params, mock_driver):
    with pytest.raises(ValueError):
        core.execute_action(action, params, driver=mock_driver)


def test_action_validation_accepts_good_params(mock_driver):
    result = core.execute_action("click", {"x": 10, "y": 20}, driver=mock_driver)
    assert result["ok"] and ("click", {"x": 10, "y": 20, "button": "left",
                                       "clicks": 1}) in mock_driver.calls
    core.execute_action("hotkey", {"keys": ["ctrl", "s"]}, driver=mock_driver)
    core.execute_action("open_app", {"app": "notepad"}, driver=mock_driver)
    assert ("open_app", {"app": "notepad"}) in mock_driver.calls


# ---------------------------------------------------------------- classification
@pytest.mark.parametrize("action,params,thought,risk", [
    ("screenshot", {}, "delete everything", "safe"),       # readonly always safe
    ("mouse_move", {"x": 1, "y": 1}, "buy now", "safe"),
    ("scroll", {"amount": -5}, "send it", "safe"),
    ("clipboard_get", {}, "", "safe"),
    ("press_key", {"key": "delete"}, "", "risky"),
    ("press_key", {"key": "enter"}, "", "safe"),
    ("hotkey", {"keys": ["alt", "f4"]}, "", "risky"),
    ("hotkey", {"keys": ["ctrl", "delete"]}, "", "risky"),
    ("hotkey", {"keys": ["ctrl", "s"]}, "", "safe"),
    ("type_text", {"text": "my password is hunter2"}, "", "risky"),
    ("type_text", {"text": "please delete this file"}, "", "risky"),
    ("type_text", {"text": "hello world"}, "", "safe"),
    ("clipboard_set", {"text": "shutdown now"}, "", "risky"),
    ("open_url", {"url": "https://example.com/checkout"}, "", "risky"),
    ("open_url", {"url": "https://example.com/login"}, "", "risky"),
    ("open_url", {"url": "https://example.com/news"}, "", "safe"),
    ("click", {"x": 1, "y": 1}, "click Delete button", "risky"),
    ("click", {"x": 1, "y": 1}, "click the Send button", "risky"),
    ("click", {"x": 1, "y": 1}, "open the document", "safe"),
    ("double_click", {"x": 1, "y": 1}, "sign in to continue", "risky"),
])
def test_classify_action(action, params, thought, risk):
    assert core.classify_action(action, params, thought)["risk"] == risk


# ---------------------------------------------------------------- planner parsing
def test_parse_plan_plain_fenced_and_prose():
    plan = planner.parse_plan('{"thought":"t","action":"click",'
                              '"params":{"x":10.4,"y":20},"done":false}')
    assert plan["action"] == "click" and plan["params"] == {"x": 10, "y": 20}
    fenced = planner.parse_plan('```json\n{"action":"wait","params":{"seconds":1}}\n```')
    assert fenced["action"] == "wait"
    prose = planner.parse_plan('Sure! Here is my plan: {"action":"done",'
                               '"done":true,"summary":"all done"} hope that helps')
    assert prose["done"] and prose["summary"] == "all done"


@pytest.mark.parametrize("text", [
    "no json here",
    '{"action":"launch_missiles","params":{}}',
    '{"params":{}}',
    '{"action":"click","params":"not-a-dict"}',
    '{"action":"click","params":{"x":"abc","y":1}}',
    '{"action":"click","params":{"x":1,"y":2}',  # unclosed
    "",
])
def test_parse_plan_rejects_invalid(text):
    with pytest.raises(ValueError):
        planner.parse_plan(text)


def test_screenshot_scaling_and_coord_conversion(mock_driver):
    shot = core.take_screenshot(max_width=640, driver=mock_driver)
    assert (shot["width"], shot["height"]) == (640, 400)
    assert (shot["original_width"], shot["original_height"]) == (1280, 800)
    assert shot["scale"] == 0.5 and shot["image_base64"]
    scaled = planner.scale_params({"x": 320, "y": 200, "x2": 100}, shot["scale"])
    assert scaled == {"x": 640, "y": 400, "x2": 200}
    assert planner.scale_params({"x": 5}, 1.0) == {"x": 5}


# ---------------------------------------------------------------- health/diagnostics/settings
def test_health_and_diagnostics_shape_and_no_key_leak(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-sentinel-do-not-leak")
    for path in ("/api/health", "/health", "/api/diagnostics",
                 "/api/providers", "/api/operator/status", "/api/settings"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert "sk-test-sentinel-do-not-leak" not in r.text, path
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["version"] == "0.7.0"
    assert health["database"] == "ok" and health["time"]
    assert health["operator"]["available"] is True
    assert health["operator"]["mock"] is True
    assert health["providers"]["selected"] and "configured" in health["providers"]
    diag = client.get("/api/diagnostics").json()
    assert diag["python"] and diag["platform"] and diag["workspace_root"]
    assert diag["provider"]["vision_model"]
    assert {p["env"] for p in diag["providers"]} >= {"OPENAI_API_KEY", "OLLAMA_BASE_URL"}
    assert diag["ollama_reachable"] is None  # not configured in tests


def test_operator_status_and_settings_roundtrip(client):
    status = client.get("/api/operator/status").json()
    assert status["available"] is True and status["mock"] is True
    assert status["screen"] == {"width": 1280, "height": 800}
    assert status["failsafe"] is True and status["demo_available"] is True
    assert status["default_mode"] in ("ask", "auto")
    try:
        s = client.put("/api/settings", json={
            "vision_model": "gpt-4o", "operator_mode": "auto",
            "operator_max_steps": 40}).json()
        assert s["vision_model"] == "gpt-4o" and s["operator_mode"] == "auto"
        assert s["operator_max_steps"] == 40
        assert client.put("/api/settings",
                          json={"operator_mode": "yolo"}).status_code == 400
        assert client.put("/api/settings",
                          json={"operator_max_steps": 0}).status_code in (400, 422)
        assert client.put("/api/settings",
                          json={"operator_max_steps": 101}).status_code in (400, 422)
    finally:
        client.put("/api/settings", json={"vision_model": "", "operator_mode": "ask",
                                          "operator_max_steps": 25,
                                          "provider": "openai", "model": "gpt-4o-mini"})


def test_providers_include_vision_and_env_names(client):
    providers_list = client.get("/api/providers").json()
    by_id = {p["id"]: p for p in providers_list}
    assert by_id["openai"]["default_vision_model"] == "gpt-6-luna"
    assert by_id["ollama"]["default_vision_model"] == "qwen2.5vl"
    assert "llava" in by_id["ollama"]["vision_models"]
    assert by_id["anthropic"]["env"] == "ANTHROPIC_API_KEY"


# ---------------------------------------------------------------- manual actions via API
def test_manual_action_approval_gating(client, mock_driver):
    r = client.post("/api/operator/action",
                    json={"action": "press_key", "params": {"key": "delete"}})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "needs_approval" and body["risk"] == "risky"
    assert not any(c[0] == "press_key" for c in mock_driver.calls)  # not executed

    r = client.post("/api/operator/action",
                    json={"action": "press_key", "params": {"key": "delete"},
                          "approved": True})
    assert r.json()["status"] == "executed"
    assert ("press_key", {"key": "delete"}) in mock_driver.calls

    r = client.post("/api/operator/action",
                    json={"action": "click", "params": {"x": 5, "y": 5}})
    assert r.json()["status"] == "executed" and r.json()["risk"] == "safe"

    assert client.post("/api/operator/action",
                       json={"action": "click",
                             "params": {"x": 99999, "y": 1}}).status_code == 400
    assert client.post("/api/operator/action",
                       json={"action": "open_app",
                             "params": {"app": "cmd"}}).status_code == 400
    assert client.post("/api/operator/action",
                       json={"action": "open_url",
                             "params": {"url": "ftp://x.example"}}).status_code == 400


def test_screenshot_endpoint_and_action_log_redaction(client, mock_driver):
    shot = client.post("/api/operator/screenshot").json()
    assert shot["width"] == 1280 and shot["scale"] == 1.0 and shot["image_base64"]

    secret = "hunter2secret-value"
    r = client.post("/api/operator/action", json={
        "action": "clipboard_set",
        "params": {"text": f"my password is {secret}"}, "approved": True})
    assert r.json()["status"] == "executed"
    got = client.post("/api/operator/action", json={"action": "clipboard_get"})
    assert got.json()["result"]["length"] == len(f"my password is {secret}")

    log = client.get("/api/operator/actions", params={"limit": 50}).json()
    assert log and log[0]["action"]
    assert secret not in json.dumps(log)  # clipboard content never stored


def test_emergency_stop_blocks_actions_but_not_screenshot(client, mock_driver):
    assert client.post("/api/operator/stop").json()["emergency_stopped"] is True
    try:
        r = client.post("/api/operator/action",
                        json={"action": "click", "params": {"x": 1, "y": 1}})
        assert r.status_code == 409
        assert client.post("/api/operator/screenshot").status_code == 200
        assert client.get("/api/operator/status").json()["emergency_stopped"] is True
    finally:
        assert client.post("/api/operator/reset-stop").json()["emergency_stopped"] is False
    r = client.post("/api/operator/action",
                    json={"action": "click", "params": {"x": 1, "y": 1}})
    assert r.json()["status"] == "executed"


# ---------------------------------------------------------------- agent loop (demo planner)
def test_demo_run_auto_completes_with_steps_and_screenshots(client, mock_driver):
    r = client.post("/api/operator/runs",
                    json={"goal": "show me the demo", "mode": "auto", "demo": True})
    assert r.status_code == 201, r.text
    run = wait_for_run(client, r.json()["id"], {"completed", "failed", "stopped"})
    assert run["status"] == "completed", run
    assert run["demo"] is True and "DEMO" in run["summary"]
    actions = [s["action"] for s in run["steps"]]
    assert actions == ["screenshot", "mouse_move", "wait", "done"]
    assert all(s["status"] == "executed" for s in run["steps"])
    assert run["steps"][0]["screenshot_b64"]  # post-action thumbnail stored
    assert ("mouse_move", {"x": 640, "y": 400}) in mock_driver.calls
    listed = client.get("/api/operator/runs").json()
    assert any(x["id"] == run["id"] and "steps" not in x for x in listed)


def test_demo_run_unconfigured_provider_is_labelled_demo(client, mock_driver):
    # No provider key in tests: even without demo=true it must say demo.
    r = client.post("/api/operator/runs", json={"goal": "demo please", "mode": "auto"})
    run = wait_for_run(client, r.json()["id"], {"completed", "failed"})
    assert run["demo"] is True and "DEMO" in run["summary"]


def test_ask_mode_waits_for_approval_then_approve_completes(client, mock_driver):
    r = client.post("/api/operator/runs", json={
        "goal": "open notepad and write hello", "mode": "ask", "demo": True})
    run_id = r.json()["id"]
    # Second run while one is active -> 409.
    conflict = client.post("/api/operator/runs",
                           json={"goal": "another", "mode": "auto", "demo": True})
    assert conflict.status_code == 409

    run = wait_for_run(client, run_id, {"waiting_approval"})
    assert run["pending_step_id"]
    pending = [s for s in run["steps"] if s["status"] == "waiting_approval"]
    assert pending and pending[0]["action"] == "open_app"
    assert not any(c[0] == "open_app" for c in mock_driver.calls)

    # Pause/resume around the approval gate.
    assert client.post(f"/api/operator/runs/{run_id}/pause").json()["status"] == "paused"
    assert client.post(f"/api/operator/runs/{run_id}/approve").status_code == 400
    assert client.post(f"/api/operator/runs/{run_id}/resume").json()["status"] == \
        "waiting_approval"

    # Approve each gated step until completion (open_app, then type_text).
    deadline = time.time() + 15
    while time.time() < deadline:
        run = client.get(f"/api/operator/runs/{run_id}").json()
        if run["status"] == "completed":
            break
        if run["status"] == "waiting_approval":
            assert client.post(f"/api/operator/runs/{run_id}/approve").status_code == 200
        time.sleep(0.1)
    assert run["status"] == "completed", run
    assert ("open_app", {"app": "notepad"}) in mock_driver.calls
    assert any(c[0] == "type_text" and "DEMO" in c[1]["text"]
               for c in mock_driver.calls)


def test_ask_mode_reject_stops_run_without_executing(client, mock_driver):
    r = client.post("/api/operator/runs", json={
        "goal": "open notepad", "mode": "ask", "demo": True})
    run_id = r.json()["id"]
    wait_for_run(client, run_id, {"waiting_approval"})
    run = client.post(f"/api/operator/runs/{run_id}/reject").json()
    assert run["status"] == "stopped" and "rejected" in run["summary"]
    assert any(s["status"] == "rejected" for s in run["steps"])
    assert not any(c[0] == "open_app" for c in mock_driver.calls)
    assert client.post(f"/api/operator/runs/{run_id}/approve").status_code == 400
    assert client.post(f"/api/operator/runs/{run_id}/reject").status_code == 400


def test_approval_timeout_fails_run(client, mock_driver, monkeypatch):
    monkeypatch.setattr(loop, "APPROVAL_TIMEOUT_SECONDS", 0.6)
    r = client.post("/api/operator/runs", json={
        "goal": "open notepad", "mode": "ask", "demo": True})
    run = wait_for_run(client, r.json()["id"], {"failed", "completed", "stopped"})
    assert run["status"] == "failed" and "timed out" in run["error"]


def test_emergency_stop_stops_active_run(client, mock_driver):
    r = client.post("/api/operator/runs", json={
        "goal": "open notepad", "mode": "ask", "demo": True})
    run_id = r.json()["id"]
    wait_for_run(client, run_id, {"waiting_approval"})
    try:
        assert client.post("/api/operator/stop").json()["stopped_run_id"] == run_id
        run = wait_for_run(client, run_id, {"stopped"})
        assert run["status"] == "stopped"
    finally:
        client.post("/api/operator/reset-stop")


def test_run_not_found_and_invalid_mode(client):
    assert client.get("/api/operator/runs/999999").status_code == 404
    assert client.post("/api/operator/runs/999999/pause").status_code == 404
    assert client.post("/api/operator/runs",
                       json={"goal": "x", "mode": "yolo"}).status_code == 400
    assert client.post("/api/operator/runs",
                       json={"goal": "", "mode": "auto"}).status_code == 422


def test_vision_planner_loop_scales_coordinates(client, mock_driver, monkeypatch):
    """Real-planner path with mocked vision: screenshot-space coords are scaled."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("ULTRON_SCREENSHOT_WIDTH", "640")  # shot 640x400, scale 0.5
    replies = iter([
        '{"thought":"click centre","action":"click","params":{"x":320,"y":200}}',
        '{"thought":"done","action":"done","done":true,"summary":"Clicked centre."}',
    ])
    monkeypatch.setattr(providers, "vision_chat",
                        lambda *a, **kw: next(replies))
    try:
        client.put("/api/settings", json={"provider": "openai",
                                          "model": "gpt-4o-mini", "vision_model": ""})
        r = client.post("/api/operator/runs",
                        json={"goal": "click the centre", "mode": "auto"})
        assert r.status_code == 201, r.text
        run = wait_for_run(client, r.json()["id"], {"completed", "failed"})
        assert run["status"] == "completed", run
        assert run["demo"] is False
        click_step = next(s for s in run["steps"] if s["action"] == "click")
        assert click_step["params"]["x"] == 640 and click_step["params"]["y"] == 400
        assert ("click", {"x": 640, "y": 400, "button": "left",
                          "clicks": 1}) in mock_driver.calls
    finally:
        client.put("/api/settings", json={"provider": "openai",
                                          "model": "gpt-4o-mini", "vision_model": ""})


# ---------------------------------------------------------------- vision payloads (mocked HTTP)
def _capture_client(captured, response_json):
    def handler(request):
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["json"] = json.loads(request.content) if request.content else None
        return httpx.Response(200, json=response_json)
    return lambda timeout: httpx.Client(transport=httpx.MockTransport(handler),
                                        timeout=timeout)


def test_vision_payload_openai_compat(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    captured = {}
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _capture_client(
        captured, {"choices": [{"message": {"content": "plan-json"}}]}))
    out = providers.vision_chat("openai", "gpt-4o-mini", "prompt here", "QUJD", "jpeg")
    assert out == "plan-json"
    assert captured["url"].endswith("/v1/chat/completions")
    content = captured["json"]["messages"][1]["content"]
    assert content[0] == {"type": "text", "text": "prompt here"}
    assert content[1]["image_url"]["url"] == "data:image/jpeg;base64,QUJD"
    assert captured["headers"]["authorization"] == "Bearer sk-test-not-real"


def test_vision_payload_anthropic(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-real")
    captured = {}
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _capture_client(
        captured, {"content": [{"type": "text", "text": "claude-plan"}]}))
    out = providers.vision_chat("anthropic", "claude-3-5-sonnet-latest",
                                "look", "QUJD", "png")
    assert out == "claude-plan"
    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert captured["headers"]["x-api-key"] == "sk-ant-test-not-real"
    blocks = captured["json"]["messages"][0]["content"]
    assert blocks[0]["type"] == "image"
    assert blocks[0]["source"] == {"type": "base64", "media_type": "image/png",
                                   "data": "QUJD"}
    assert blocks[1] == {"type": "text", "text": "look"}


def test_vision_payload_ollama_and_reachable(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    captured = {}
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _capture_client(
        captured, {"message": {"content": "ollama-plan"}}))
    assert providers.is_configured("ollama") is True
    out = providers.vision_chat("ollama", "qwen2.5vl", "look", "QUJD", "jpeg")
    assert out == "ollama-plan"
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["json"]["messages"][1]["images"] == ["QUJD"]
    assert captured["json"]["stream"] is False
    assert providers.ollama_reachable(timeout=1) is True


def test_vision_unconfigured_raises_clear_error(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(providers.ProviderError, match="GEMINI_API_KEY"):
        providers.vision_chat("gemini", "gemini-3.5-flash-lite", "x", "QUJD")
    assert providers.ollama_reachable() is None or isinstance(
        providers.ollama_reachable(), bool)
