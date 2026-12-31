"""v0.5.1 backend quality pass tests.

Part 1: Operator speed — deterministic direct actions (no vision),
planner action batching (one approval, stops on failure), per-step
timing + narration, stuck-loop recovery.
Part 2: Brain+ — verified 7B catalog entry, Vulkan GPU engine variant
with CPU fallback, benchmark endpoint.

All mocked/headless: MockDriver + mocked vision, no network.
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if "app.main" not in sys.modules:
    _TMP = Path(tempfile.mkdtemp(prefix="ultron-v051speed-test-"))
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

from app.brain import local, providers  # noqa: E402
from app.brain.local import BrainError, BrainManager  # noqa: E402
from app.core import actions  # noqa: E402
from app.main import app  # noqa: E402
from app.operator import core, planner  # noqa: E402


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


@pytest.fixture
def openai_operator(client, monkeypatch):
    """Configured (mocked) vision provider so runs are not demo mode."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    client.put("/api/settings", json={"provider": "openai",
                                      "model": "gpt-4o-mini",
                                      "vision_model": "",
                                      "operator_provider": ""})
    yield
    client.put("/api/settings", json={"provider": "ultron-brain",
                                      "model": "qwen2.5-vl-3b",
                                      "vision_model": "",
                                      "operator_provider": ""})


# ------------------------------------------------------------- direct actions
@pytest.mark.parametrize("text,kind,site,query", [
    ("search youtube for lofi beats", "search", "youtube", "lofi beats"),
    ("search for tamil songs on youtube", "search", "youtube", "tamil songs"),
    ("search google for weather in chennai", "search", "google",
     "weather in chennai"),
    ("open youtube and search cats", "search", "youtube", "cats"),
    ("play shape of you on youtube", "play", "youtube", "shape of you"),
    ("play anirudh songs", "play", "youtube", "anirudh songs"),
    ("youtube la vijay songs search pannu", "search", "youtube",
     "vijay songs"),
    ("anirudh songs youtube la thedu", "search", "youtube", "anirudh songs"),
    ("google la bus timing search pannu", "search", "google", "bus timing"),
    ("vijay songs play pannu", "play", "youtube", "vijay songs"),
])
def test_parse_direct_search_play(text, kind, site, query):
    direct = actions.parse_direct_action(text)
    assert direct["kind"] == kind and direct["site"] == site
    assert direct["query"] == query
    assert query.replace(" ", "+") in direct["url"]


@pytest.mark.parametrize("text,typed", [
    ("open notepad and type hello sir", "hello sir"),
    ("type meeting at 5 in notepad", "meeting at 5"),
    ("notepad open panni hello type pannu", "hello"),
])
def test_parse_direct_notepad_type(text, typed):
    direct = actions.parse_direct_action(text)
    assert direct == {"kind": "notepad_type", "text": typed,
                      "display": "Notepad"}
    steps = actions.direct_action_steps(direct)
    assert [a for a, _ in steps] == ["open_app", "wait", "type_text"]


@pytest.mark.parametrize("text", [
    "what is youtube", "play", "open chrome", "tell me a joke",
    "search youtube for " + "x" * 300,  # over-long: no silent truncation
])
def test_parse_direct_rejects_non_direct(text):
    assert actions.parse_direct_action(text) is None


def test_chat_direct_search_and_play_are_honest(client, mock_driver):
    r = client.post("/api/chat",
                    json={"message": "search youtube for lofi beats"}).json()
    assert r["mode"] == "assistant-action"
    assert "results for 'lofi beats'" in r["reply"]
    assert ("open_url", {"url": "https://www.youtube.com/results"
                                 "?search_query=lofi+beats"}) in mock_driver.calls

    r = client.post("/api/chat",
                    json={"message": "play anirudh songs"}).json()
    # Honest: results opened, playback NOT claimed.
    assert "search results" in r["reply"] and "tap" in r["reply"]


def test_chat_direct_notepad_type(client, mock_driver):
    r = client.post("/api/chat",
                    json={"message": "open notepad and type hello sir"}).json()
    assert "typed" in r["reply"]
    names = [c[0] for c in mock_driver.calls]
    assert names == ["open_app", "wait", "type_text"]
    assert mock_driver.calls[-1][1]["text"] == "hello sir"


def test_chat_direct_risky_text_not_typed_blindly(client, mock_driver):
    r = client.post("/api/chat", json={
        "message": "open notepad and type my password is hunter2"}).json()
    assert "approval" in r["reply"]
    assert not any(c[0] == "type_text" for c in mock_driver.calls)


def test_operator_direct_goal_skips_vision(client, mock_driver,
                                           openai_operator, monkeypatch):
    def no_vision(*a, **kw):
        raise AssertionError("vision must not be called for direct goals")
    monkeypatch.setattr(providers, "vision_chat", no_vision)
    # Ask mode: Sir's exact goal is the approval, no waiting step.
    r = client.post("/api/operator/runs", json={
        "goal": "search youtube for lofi beats", "mode": "ask"})
    assert r.status_code == 201, r.text
    run = wait_for_run(client, r.json()["id"], {"completed", "failed"})
    assert run["status"] == "completed", run
    assert run["demo"] is False and len(run["steps"]) == 1
    step = run["steps"][0]
    assert step["action"] == "open_url"
    assert step["planning_ms"] == 0
    assert step["duration_ms"] is not None
    assert step["narration"].startswith("Step 1:") \
        and step["narration"].endswith(", Sir.")
    assert "lofi beats" in run["summary"]
    assert run["total_planning_ms"] == 0


# ------------------------------------------------------------- batching
def test_parse_plan_batch_and_single_compat():
    plan = planner.parse_plan(
        '{"thought":"search","narration":"searching for cats","actions":['
        '{"action":"click","params":{"x":10,"y":20}},'
        '{"action":"type_text","params":{"text":"cats"}},'
        '{"action":"press_key","params":{"key":"enter"}}]}')
    assert [a["action"] for a in plan["actions"]] == [
        "click", "type_text", "press_key"]
    assert plan["action"] == "click" and plan["narration"] == "searching for cats"
    single = planner.parse_plan('{"action":"click","params":{"x":1,"y":2}}')
    assert single["actions"] == [{"action": "click",
                                  "params": {"x": 1, "y": 2}}]


@pytest.mark.parametrize("text", [
    # stale coords after opening a page
    '{"actions":[{"action":"open_url","params":{"url":"https://x.com"}},'
    '{"action":"click","params":{"x":1,"y":1}}]}',
    # read whose result the planner cannot see mid-batch
    '{"actions":[{"action":"screenshot","params":{}}]}',
    '{"actions":[{"action":"done","params":{}}]}',
    # too many
    '{"actions":[' + ",".join(
        ['{"action":"wait","params":{"seconds":1}}'] * 6) + "]}",
    '{"actions":[]}',
    '{"actions":[{"action":"click","params":{"x":"a","y":1}}]}',
])
def test_parse_plan_batch_rejects_unsafe(text):
    with pytest.raises(ValueError):
        planner.parse_plan(text)


def test_simulated_operator_batch_goal_one_approval(
        client, mock_driver, openai_operator, monkeypatch):
    """Mocked-vision multi-step goal: batch step + done, Ask mode with
    exactly one approval covering click+type+enter."""
    replies = iter([
        '{"thought":"click search box and search","narration":'
        '"clicking the search box and searching for cats","actions":['
        '{"action":"click","params":{"x":100,"y":50}},'
        '{"action":"type_text","params":{"text":"cats"}},'
        '{"action":"press_key","params":{"key":"enter"}}]}',
        '{"thought":"results shown","action":"done","done":true,'
        '"summary":"Searched for cats."}',
    ])
    monkeypatch.setattr(providers, "vision_chat",
                        lambda *a, **kw: next(replies))
    r = client.post("/api/operator/runs", json={
        "goal": "search the page for cats", "mode": "ask"})
    run_id = r.json()["id"]
    run = wait_for_run(client, run_id, {"waiting_approval"})
    pending = [s for s in run["steps"] if s["status"] == "waiting_approval"]
    assert len(pending) == 1
    assert pending[0]["action"] == "click+type_text+press_key"
    assert [a["action"] for a in pending[0]["actions"]] == [
        "click", "type_text", "press_key"]
    assert pending[0]["narration"] == \
        "Step 1: clicking the search box and searching for cats, Sir."
    assert not mock_driver.calls or all(
        c[0] == "screenshot" for c in mock_driver.calls)

    assert client.post(f"/api/operator/runs/{run_id}/approve").status_code == 200
    run = wait_for_run(client, run_id, {"completed", "failed"})
    assert run["status"] == "completed", run
    names = [c[0] for c in mock_driver.calls if c[0] != "screenshot"]
    assert names == ["click", "type_text", "press_key"]
    batch = run["steps"][0]
    assert batch["status"] == "executed"
    assert batch["planning_ms"] is not None and batch["planning_ms"] >= 0
    assert batch["duration_ms"] is not None and batch["duration_ms"] >= 0
    assert run["steps"][1]["action"] == "done"
    assert run["total_duration_ms"] >= 0 and run["total_planning_ms"] >= 0


def test_batch_stops_on_first_failure(client, openai_operator, monkeypatch):
    class FailingDriver(core.MockDriver):
        def type_text(self, text):
            raise RuntimeError("keyboard exploded")
    driver = FailingDriver()
    core.set_driver(driver)
    replies = iter([
        '{"thought":"batch","actions":['
        '{"action":"click","params":{"x":10,"y":10}},'
        '{"action":"type_text","params":{"text":"cats"}},'
        '{"action":"press_key","params":{"key":"enter"}}]}',
    ])
    monkeypatch.setattr(providers, "vision_chat",
                        lambda *a, **kw: next(replies))
    r = client.post("/api/operator/runs", json={
        "goal": "do the batch thing", "mode": "auto"})
    run = wait_for_run(client, r.json()["id"], {"completed", "failed"})
    assert run["status"] == "failed"
    assert "Batch stopped at action 2/3" in run["error"]
    names = [c[0] for c in driver.calls]
    assert "click" in names and "press_key" not in names  # enter never ran


def test_stuck_loop_notice_then_honest_stop(client, mock_driver,
                                            openai_operator, monkeypatch):
    prompts = []

    def always_same_click(provider, model, prompt, *a, **kw):
        prompts.append(prompt)
        return ('{"thought":"click it","action":"click",'
                '"params":{"x":100,"y":100}}')
    monkeypatch.setattr(providers, "vision_chat", always_same_click)
    r = client.post("/api/operator/runs", json={
        "goal": "click the unresponsive button", "mode": "auto",
        "max_steps": 25})
    run = wait_for_run(client, r.json()["id"], {"completed", "failed"})
    assert run["status"] == "failed"
    assert "stuck" in run["error"]
    assert len(prompts) == 2  # planner was warned, repeated, then stopped
    assert "did NOT change" in prompts[1]
    assert "Ctrl+L" in prompts[0]  # keyboard-shortcut guidance present


def test_demo_run_steps_have_timing_and_narration(client, mock_driver):
    r = client.post("/api/operator/runs", json={
        "goal": "show me the demo", "mode": "auto", "demo": True})
    run = wait_for_run(client, r.json()["id"], {"completed", "failed"})
    assert run["status"] == "completed"
    for step in run["steps"]:
        assert step["planning_ms"] is not None
        assert step["duration_ms"] is not None
        assert step["narration"].startswith("Step ")
        assert step["narration"].endswith(", Sir.")


def test_operator_step_column_migration(tmp_path, monkeypatch):
    """Existing DBs (pre-v0.5.1) gain timing/narration columns in place."""
    from sqlalchemy import create_engine, inspect, text

    from app import db as db_module
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE operator_steps (id INTEGER PRIMARY KEY, "
            "run_id INTEGER, idx INTEGER, action VARCHAR)"))
    monkeypatch.setattr(db_module, "engine", engine)
    db_module._migrate_added_columns()
    cols = {c["name"] for c in inspect(engine).get_columns("operator_steps")}
    assert {"duration_ms", "planning_ms", "narration"} <= cols
    db_module._migrate_added_columns()  # idempotent


# ------------------------------------------------------------- brain: 7B
def test_catalog_7b_verified_entry_and_3b_still_default():
    entry = local.catalog_entry("qwen2.5-vl-7b")
    assert entry is not None and entry["kind"] == "vision"
    assert entry["recommended"] is False
    assert entry["ram_gb"] == 16 and "16 GB" in entry["ram_note"]
    files = {f["role"]: f for f in entry["files"]}
    # Verified 2026-12-24 via HF API blobs=true (ggml-org repo).
    assert files["model"]["filename"] == \
        "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"
    assert files["model"]["size"] == 4683072032
    assert files["model"]["sha256"] == (
        "9258bf05b12686d097ff3b6b18d968ab393649780aa2b3cd67fec43d50554392")
    assert files["mmproj"]["filename"] == \
        "mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf"
    assert files["mmproj"]["size"] == 853119712
    assert files["mmproj"]["sha256"] == (
        "2ddb555391bae966e412deab9e07b58afa18bcc06930ba0f1c78a3695ab9e506")
    assert local.DEFAULT_MODEL_ID == "qwen2.5-vl-3b"
    assert local.catalog_entry("qwen2.5-vl-3b")["recommended"] is True


# ------------------------------------------------------------- brain: GPU
def _manager(tmp_path, transport=None, port=18091, engine=None):
    return BrainManager(root=tmp_path / "brain_data", port=port,
                        transport=transport, engine=engine)


def _install_fake_model(mgr, entry):
    mgr.models_dir.mkdir(parents=True, exist_ok=True)
    for f in entry["files"]:
        with open(mgr.models_dir / f["filename"], "wb") as fh:
            fh.truncate(f["size"])


def _install_binary(mgr, variant, body="#!/bin/sh\nexit 0\n"):
    bindir = mgr.engine_variant_dir(variant) / "btest"
    bindir.mkdir(parents=True, exist_ok=True)
    binary = bindir / "llama-server"
    binary.write_text(body)
    binary.chmod(0o755)
    return binary


FAKE_SERVER = '''#!/usr/bin/env python3
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = b'{"status":"ok"}'
        self.send_response(200); self.send_header("Content-Type","application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
HTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def _wait_running(mgr, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if mgr.is_running():
            return True
        time.sleep(0.1)
    return False


def test_gpu_asset_suffix_and_offload_args(tmp_path):
    assert local.engine_asset_suffix("Windows", "AMD64", "gpu") == \
        "win-vulkan-x64"
    assert local.engine_asset_suffix("Linux", "x86_64", "gpu") == \
        "ubuntu-vulkan-x64"
    assert local.engine_asset_suffix("Windows", "AMD64", "cpu") == \
        "win-cpu-x64"
    assert local.PINNED_ENGINE_SIZES["win-vulkan-x64"] == 31161518

    mgr = _manager(tmp_path, engine="gpu")
    _install_binary(mgr, "gpu")
    _install_binary(mgr, "cpu")
    gpu_cmd = mgr.build_command("qwen2.5-vl-3b")
    assert "engine-vulkan" in gpu_cmd[0]
    assert gpu_cmd[gpu_cmd.index("-ngl") + 1] == "99"
    cpu_cmd = mgr.build_command("qwen2.5-vl-3b", engine="cpu")
    assert "-ngl" not in cpu_cmd
    info = mgr.engine_info()
    assert info["preference"] == "gpu"
    assert info["variants"] == {"cpu": True, "gpu": True}
    with pytest.raises(BrainError, match="brain_engine"):
        mgr.set_engine("quantum")


@pytest.mark.skipif(sys.platform == "win32", reason="fake server script")
def test_gpu_missing_binary_falls_back_to_cpu_visibly(tmp_path):
    mgr = _manager(tmp_path, port=18192, engine="gpu")
    _install_fake_model(mgr, local.catalog_entry("qwen2.5-1.5b"))
    _install_binary(mgr, "cpu", FAKE_SERVER)  # no GPU binary installed
    try:
        status = mgr.start("qwen2.5-1.5b")
        assert "GPU (Vulkan) engine is not downloaded" in \
            status["engine"]["message"]
        assert _wait_running(mgr), mgr.status()
        assert mgr.status()["engine"]["active"] == "cpu"
    finally:
        mgr.stop()


@pytest.mark.skipif(sys.platform == "win32", reason="fake server script")
def test_gpu_start_failure_falls_back_to_cpu(tmp_path):
    mgr = _manager(tmp_path, port=18193, engine="gpu")
    _install_fake_model(mgr, local.catalog_entry("qwen2.5-1.5b"))
    _install_binary(mgr, "gpu", "#!/bin/sh\necho vulkan boom >&2\nexit 3\n")
    _install_binary(mgr, "cpu", FAKE_SERVER)
    try:
        mgr.start("qwen2.5-1.5b")
        assert _wait_running(mgr), mgr.status()
        status = mgr.status()
        assert status["engine"]["active"] == "cpu"
        assert "fell back to the CPU engine" in status["engine"]["message"]
    finally:
        mgr.stop()


# ------------------------------------------------------------- benchmark
def test_benchmark_mocked_and_stopped_is_honest(tmp_path):
    def handler(request):
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "1 2 3 4 5"}}],
            "usage": {"completion_tokens": 50}})
    mgr = _manager(tmp_path, httpx.MockTransport(handler), port=18194,
                   engine="gpu")
    with pytest.raises(BrainError, match="not running"):
        mgr.benchmark()
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"])
    mgr._process = proc
    mgr._running_model = "qwen2.5-vl-7b"
    mgr._engine_active = "gpu"
    mgr._starting = False
    try:
        result = mgr.benchmark()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    assert result["ok"] and result["model"] == "qwen2.5-vl-7b"
    assert result["engine"] == "gpu" and result["tokens"] == 50
    assert result["tokens_per_second"] > 0 and result["elapsed_ms"] >= 0


def test_brain_engine_setting_and_benchmark_route(client, tmp_path,
                                                  monkeypatch):
    mgr = _manager(tmp_path, port=18195)
    monkeypatch.setattr(local, "manager", mgr)
    try:
        r = client.put("/api/settings", json={"brain_engine": "gpu"})
        assert r.status_code == 200 and r.json()["brain_engine"] == "gpu"
        assert mgr.engine_preference == "gpu"
        assert client.put("/api/settings",
                          json={"brain_engine": "quantum"}).status_code == 400
        status = client.get("/api/brain/status").json()
        assert status["brain_engine"] == "gpu"
        assert status["engine"]["preference"] == "gpu"
        assert any(m["id"] == "qwen2.5-vl-7b" for m in status["models"])
        # Stopped brain: honest 400, no invented tok/s.
        r = client.post("/api/brain/benchmark", json={})
        assert r.status_code == 400 and "not running" in r.json()["detail"]
    finally:
        client.put("/api/settings", json={"brain_engine": "cpu"})
