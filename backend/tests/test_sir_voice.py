"""ULTRON v0.5.0 "Sir" tests.

Covers wake phrases, Tamil/Tanglish actions, Sir addressing, edge-tts
(mocked), settings persistence, desktop-app static serving/fallbacks,
pet voice/wake helpers, Operator screenshot retention, and Gemini
hybrid Operator selection. No real apps, microphone, or network calls.
"""
import asyncio
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

if "app.main" not in sys.modules:
    _TMP = Path(tempfile.mkdtemp(prefix="ultron-sir-test-"))
    (_TMP / "workspace").mkdir(parents=True)
    os.environ["ULTRON_DB_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
    os.environ["ULTRON_WORKSPACE"] = str(_TMP / "workspace")
    os.environ["ULTRON_BRAIN_DIR"] = str(_TMP / "brain_data")
    for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
               "ANTHROPIC_API_KEY", "OLLAMA_BASE_URL"):
        os.environ[_k] = ""

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
ROOT = Path(__file__).resolve().parent.parent.parent

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.brain import providers  # noqa: E402
from app.core import actions, wake  # noqa: E402
from app.db import Base  # noqa: E402
from app.main import app, mount_frontend  # noqa: E402
from app.models import OperatorRun, OperatorStep  # noqa: E402
from app.operator import core as operator_core  # noqa: E402
from app.operator import loop as operator_loop  # noqa: E402
from app.voice import tts  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- wake phrases
@pytest.mark.parametrize("text,kind,command", [
    ("Hey Ultron", "hey", ""),
    ("hey ultron, open chrome!", "hey", "open chrome"),
    ("ULTRON WAKE UP", "hey", ""),
    ("Wake up Ultron chrome open pannu", "hey", "chrome open pannu"),
    ("Daddy is home", "home", ""),
    ("Daddy's home!", "home", ""),
    ("daddy is home open youtube", "home", "open youtube"),
])
def test_wake_matcher(text, kind, command):
    hit = wake.match_wake(text)
    assert hit["kind"] == kind
    assert hit["command"] == command


@pytest.mark.parametrize("text", [
    "I said hey ultron yesterday",
    "is daddy is home a phrase",
    "hello ultron",
    "",
])
def test_wake_matcher_no_false_positives(text):
    assert wake.match_wake(text) is None


def test_chat_wake_replies_address_sir(client):
    r = client.post("/api/chat", json={"message": "Hey Ultron"}).json()
    assert "At your service, Sir" in r["reply"]
    r = client.post("/api/chat", json={"message": "Daddy is home"}).json()
    assert "Welcome home, Sir. ULTRON is online." in r["reply"]


def test_chat_wake_plus_action_executes(client, monkeypatch):
    launched = []
    monkeypatch.setattr(actions, "launch_app",
                        lambda key: launched.append(key) or "Google Chrome")
    r = client.post("/api/chat",
                    json={"message": "Hey Ultron, open chrome"}).json()
    assert launched == ["chrome"]
    assert "At your service, Sir" in r["reply"]
    assert "Opening Google Chrome, Sir" in r["reply"]


# ---------------------------------------------------------------- Tamil/Tanglish
@pytest.mark.parametrize("text,expected", [
    ("open chrome", ("app", "chrome")),
    ("chrome open pannu", ("app", "chrome")),
    ("chrome thira", ("app", "chrome")),
    ("thira chrome", ("app", "chrome")),
    ("youtube podu", ("url", "https://www.youtube.com")),
    ("குரோம் திற", ("app", "chrome")),
    ("ஓபன் பண்ணு யூடியூப்", ("url", "https://www.youtube.com")),
    ("open chrome sir", ("app", "chrome")),
    ("chrome open pannu sir", ("app", "chrome")),
])
def test_tanglish_tamil_open_parser(text, expected):
    parsed = actions.parse_open_command(text)
    assert parsed is not None
    assert parsed[:2] == expected


def test_language_detection():
    assert actions.detect_language("open chrome") == "en"
    assert actions.detect_language("chrome open pannu") == "tanglish"
    assert actions.detect_language("enna nyabagam iruku") == "tanglish"
    assert actions.detect_language("குரோம் திற") == "ta"


def test_chat_action_replies_match_language_and_sir(client, monkeypatch):
    monkeypatch.setattr(actions, "launch_app", lambda key: "Google Chrome")
    en = client.post("/api/chat", json={"message": "open chrome"}).json()
    assert en["reply"] == "Opening Google Chrome, Sir."
    tanglish = client.post(
        "/api/chat", json={"message": "chrome open pannu"}).json()
    assert tanglish["reply"] == "Google Chrome open pandren, Sir."
    tamil = client.post("/api/chat", json={"message": "குரோம் திற"}).json()
    assert tamil["reply"] == "Google Chrome திறக்கிறேன், Sir."


def test_tanglish_and_tamil_remember_recall(client):
    marker = uuid.uuid4().hex[:8]
    r = client.post("/api/chat", json={
        "message": f"nyabagam vechuko en favourite colour cyan-{marker}"}).json()
    assert "Nyabagam vechutten, Sir" in r["reply"]
    recall = client.post(
        "/api/chat", json={"message": "enna nyabagam iruku"}).json()
    assert marker in recall["reply"] and "Sir" in recall["reply"]

    marker2 = uuid.uuid4().hex[:8]
    r = client.post("/api/chat", json={
        "message": f"நினைவில் வை என் பிடித்த நிறம் நீலம்-{marker2}"}).json()
    assert "Sir" in r["reply"] and "நினைவில்" in r["reply"]
    recall = client.post(
        "/api/chat", json={"message": "என்ன நினைவில் இருக்கு"}).json()
    assert marker2 in recall["reply"]


def test_system_prompt_sir_and_languages():
    prompt = providers.SYSTEM_PROMPT
    assert "ONLY as 'Sir'" in prompt
    assert "Tamil" in prompt and "Tanglish" in prompt
    assert "same language" in prompt
    assert "Never" in prompt and "cannot open applications" in prompt


# ---------------------------------------------------------------- TTS
def test_tts_clean_and_choose_voice():
    assert tts.clean_text("**Hello** [Sir](https://example.com) https://x.y") == "Hello Sir"
    assert len(tts.clean_text("word " * 500)) <= tts.MAX_TEXT_CHARS
    assert tts.choose_voice("Hello Sir") == "en-GB-RyanNeural"
    assert tts.choose_voice("Hello", saved="en-GB-SoniaNeural") == "en-GB-SoniaNeural"
    assert tts.choose_voice("வணக்கம் Sir") == "ta-IN-ValluvarNeural"
    assert tts.choose_voice("வணக்கம்", saved="ta-IN-PallaviNeural") == "ta-IN-PallaviNeural"
    assert tts.choose_voice("வணக்கம்", requested="en-GB-RyanNeural") == "en-GB-RyanNeural"


def test_tts_cache_uses_injected_synth(tmp_path, monkeypatch):
    monkeypatch.setenv("ULTRON_TTS_CACHE", str(tmp_path / "tts-cache"))
    calls = []

    async def fake_synth(text, voice):
        calls.append((text, voice))
        return b"ID3-fake-mp3"

    first = asyncio.run(tts.synthesize_cached(
        "At your service, Sir.", "en-GB-RyanNeural", synth_fn=fake_synth))
    second = asyncio.run(tts.synthesize_cached(
        "At your service, Sir.", "en-GB-RyanNeural", synth_fn=fake_synth))
    assert first == second == b"ID3-fake-mp3"
    assert calls == [("At your service, Sir.", "en-GB-RyanNeural")]


def test_tts_endpoint_success_tamil_and_errors(client, monkeypatch):
    original = client.get("/api/settings").json()
    seen = []

    async def fake_cached(text, voice):
        seen.append((text, voice))
        return b"ID3-fake-mp3"

    monkeypatch.setattr(tts, "synthesize_cached", fake_cached)
    try:
        client.put("/api/settings", json={"tts_voice": "en-GB-RyanNeural"})
        r = client.post("/api/tts", json={"text": "**At your service, Sir.**"})
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("audio/mpeg")
        assert r.headers["x-ultron-voice"] == "en-GB-RyanNeural"
        assert r.content == b"ID3-fake-mp3"

        r = client.post("/api/tts", json={"text": "வணக்கம் Sir"})
        assert r.status_code == 200
        assert r.headers["x-ultron-voice"] == "ta-IN-ValluvarNeural"
        assert seen[-1][1] == "ta-IN-ValluvarNeural"

        assert client.post("/api/tts", json={
            "text": "hello", "voice": "not-a-voice"}).status_code == 400
        assert client.post("/api/tts", json={
            "text": "*** https://example.com"}).status_code == 400

        async def offline(text, voice):
            raise tts.TTSUnavailable(
                "I could not reach the Microsoft voice service, Sir — "
                "edge-tts needs internet.")

        monkeypatch.setattr(tts, "synthesize_cached", offline)
        r = client.post("/api/tts", json={"text": "hello Sir"})
        assert r.status_code == 503
        assert "internet" in r.json()["detail"]

        voices = client.get("/api/tts/voices").json()
        assert voices["default"] == "en-GB-RyanNeural"
        assert voices["needs_internet"] is True
        assert {v["id"] for v in voices["voices"]} == set(tts.VOICES)
    finally:
        client.put("/api/settings", json={
            "tts_voice": original.get("tts_voice") or "en-GB-RyanNeural"})


def test_voice_and_speech_settings_persist_and_validate(client):
    original = client.get("/api/settings").json()
    try:
        saved = client.put("/api/settings", json={
            "tts_voice": "ta-IN-PallaviNeural", "speech_lang": "ta-IN"}).json()
        assert saved["tts_voice"] == "ta-IN-PallaviNeural"
        assert saved["speech_lang"] == "ta-IN"
        assert client.put("/api/settings", json={
            "tts_voice": "bad-voice"}).status_code == 400
        assert client.put("/api/settings", json={
            "speech_lang": "fr-FR"}).status_code == 400
    finally:
        client.put("/api/settings", json={
            "tts_voice": original.get("tts_voice") or "en-GB-RyanNeural",
            "speech_lang": original.get("speech_lang") or "en-IN"})


# ---------------------------------------------------------------- static app serving
def test_static_frontend_spa_fallback_and_api_priority(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "nested").mkdir()
    (dist / "index.html").write_text("<h1>ULTRON HUD</h1>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ultron')",
                                            encoding="utf-8")
    (dist / "nested" / "file.txt").write_text("nested-ok", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("do-not-serve", encoding="utf-8")

    fresh = FastAPI()

    @fresh.get("/api/ping")
    def ping():
        return {"ok": True}

    mount_frontend(fresh, dist)
    with TestClient(fresh) as c:
        assert "ULTRON HUD" in c.get("/").text
        assert "ULTRON HUD" in c.get("/settings").text
        assert c.get("/api/ping").json() == {"ok": True}
        unknown = c.get("/api/unknown")
        assert unknown.status_code == 404
        assert unknown.json() == {"detail": "Not found"}
        assert "console.log" in c.get("/assets/app.js").text
        assert c.get("/nested/file.txt").text == "nested-ok"
        traversal = c.get("/%2e%2e/secret.txt")
        assert "do-not-serve" not in traversal.text


# ---------------------------------------------------------------- app shell
def test_app_shell_launch_logic_and_fallbacks(monkeypatch):
    shell = load_module("ultron_app_v05", ROOT / "app" / "ultron_app.py")
    assert shell.choose_launch_mode(True, "edge.exe") == "pywebview"
    assert shell.choose_launch_mode(False, "edge.exe") == "browser-app"
    assert shell.choose_launch_mode(False, None) == "browser"
    assert shell.browser_app_argv("msedge.exe", "http://127.0.0.1:8000/") == [
        "msedge.exe", "--app=http://127.0.0.1:8000/",
        "--window-size=1280,820"]
    assert shell.webview_available(importer=lambda: None) is True

    def broken_import():
        raise ImportError("pythonnet unavailable")
    assert shell.webview_available(importer=broken_import) is False

    env = {"ProgramFiles": r"C:\Program Files",
           "ProgramFiles(x86)": r"C:\Program Files (x86)",
           "LOCALAPPDATA": r"C:\Users\Sir\AppData\Local"}
    found = shell.find_browser_app(
        env=env, system="Windows", which=lambda name: None,
        exists=lambda path: path.endswith(r"Edge\Application\msedge.exe"))
    assert found.endswith(r"Microsoft\Edge\Application\msedge.exe")

    class Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
    assert shell.wait_for_backend(opener=lambda url, timeout=3: Resp(),
                                  sleep=lambda _: None,
                                  clock=lambda: 0) is True
    ticks = iter([0, 0, 2, 3])
    assert shell.wait_for_backend(
        timeout=1,
        opener=lambda url, timeout=3: (_ for _ in ()).throw(OSError("down")),
        sleep=lambda _: None, clock=lambda: next(ticks)) is False

    # pywebview failure must automatically fall back to Edge --app.
    opened = []
    monkeypatch.setattr(shell, "log", lambda message: None)
    monkeypatch.setattr(shell, "find_browser_app", lambda: "msedge.exe")
    monkeypatch.setattr(shell, "webview_available", lambda: True)
    monkeypatch.setattr(
        shell, "open_pywebview",
        lambda url: (_ for _ in ()).throw(RuntimeError("WebView2 failed")))
    monkeypatch.setattr(shell, "open_browser_app",
                        lambda exe, url: opened.append((exe, url)))
    assert shell.open_app("http://127.0.0.1:8000/") == "browser-app"
    assert opened == [("msedge.exe", "http://127.0.0.1:8000/")]

    # No pywebview and no Edge/Chrome -> default browser, clearly logged.
    browser_opened = []
    monkeypatch.setattr(shell, "find_browser_app", lambda: None)
    monkeypatch.setattr(shell, "webview_available", lambda: False)
    monkeypatch.setattr(shell, "webbrowser",
                        SimpleNamespace(open=browser_opened.append))
    assert shell.open_app("http://127.0.0.1:8000/") == "browser"
    assert browser_opened == ["http://127.0.0.1:8000/"]


# ---------------------------------------------------------------- pet helpers
def test_pet_config_wake_voice_and_app_open(tmp_path, monkeypatch):
    pet = load_module("ultron_pet_v05", ROOT / "pet" / "ultron_pet.py")
    # roam=True is intended (desktop pet wanders when idle; toggleable).
    assert pet.DEFAULT_CONFIG == {"voice_replies": True,
                                  "wake_listening": False,
                                  "roam": True, "hotkey": True,
                                  "announced_reminder_ids": []}
    cfg = tmp_path / "pet-config.json"
    assert pet.load_config(cfg) == pet.DEFAULT_CONFIG
    assert pet.save_config({"voice_replies": False,
                            "wake_listening": True}, cfg) is True
    assert pet.load_config(cfg) == {"voice_replies": False,
                                    "wake_listening": True,
                                    "roam": True, "hotkey": True,
                                    "announced_reminder_ids": []}
    cfg.write_text("{not json", encoding="utf-8")
    assert pet.load_config(cfg) == pet.DEFAULT_CONFIG

    assert pet.match_wake("Hey Ultron open chrome") == ("hey", "open chrome")
    assert pet.match_wake("Daddy's home") == ("home", "")
    assert pet.match_wake("I said hey ultron yesterday") is None

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): self.close(); return False

    seen = {}
    def opener(req, timeout=None):
        seen["url"] = req.full_url
        seen["body"] = json.loads(req.data)
        return Resp(b"ID3-pet-voice")
    assert pet.fetch_tts_mp3("At your service, Sir.", opener=opener) == b"ID3-pet-voice"
    assert seen["url"].endswith("/api/tts")
    assert seen["body"] == {"text": "At your service, Sir."}
    assert pet.speak_text(
        "hello", opener=lambda req, timeout=None: (_ for _ in ()).throw(
            OSError("offline"))) is False

    monkeypatch.setattr(pet, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(pet, "play_mp3_windows", lambda path: True)
    assert pet.speak_text("At your service, Sir.", opener=opener) is True
    assert list((tmp_path / "logs" / "tts-pet").glob("*.mp3"))

    spawned = []
    monkeypatch.setattr(pet, "HUD_URL", "")
    assert pet.open_ultron_app(
        spawn=lambda argv, **kw: spawned.append((argv, kw)),
        browser_open=lambda url: (_ for _ in ()).throw(
            AssertionError("browser should not open"))) == "app"
    assert spawned[0][0][1].endswith("ultron_app.py")
    assert spawned[0][1]["cwd"] == str(tmp_path)

    browsed = []
    monkeypatch.setattr(pet, "HUD_URL", "http://127.0.0.1:5173/")
    assert pet.open_ultron_app(browser_open=browsed.append) == "browser"
    assert browsed == ["http://127.0.0.1:5173/"]

    assert pet.wake_listener_command(which=lambda name: None) is None
    cmd = pet.wake_listener_command(
        which=lambda name: r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
    assert cmd[1:] == ["-NoProfile", "-ExecutionPolicy", "Bypass",
                       "-File", str(pet.WAKE_SCRIPT)]


# ---------------------------------------------------------------- screenshot retention
def _retention_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(
        engine, tables=[OperatorRun.__table__, OperatorStep.__table__])
    return sessionmaker(bind=engine)()


def _add_run(db, when, status="completed", screenshot="thumb"):
    run = OperatorRun(goal="goal text stays", mode="ask", status=status,
                      max_steps=5, step_count=1, summary="summary stays",
                      created_at=when, updated_at=when)
    db.add(run)
    db.commit()
    db.refresh(run)
    db.add(OperatorStep(run_id=run.id, idx=0, thought="thought stays",
                        action="click", params_json="{}", risk="safe",
                        status="executed", result="result stays",
                        screenshot_b64=screenshot, created_at=when))
    db.commit()
    return run.id


def test_screenshot_retention_age_and_active_exemption():
    assert operator_loop.SCREENSHOT_RETENTION_DAYS == 7
    assert operator_loop.SCREENSHOT_RETENTION_RUNS == 20
    db = _retention_session()
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    old_id = _add_run(db, now - timedelta(days=8))
    recent_id = _add_run(db, now - timedelta(days=1))
    active_id = _add_run(db, now - timedelta(days=30), status="paused")
    assert operator_loop.prune_old_screenshots(db, now=now) == 1
    steps = {s.run_id: s for s in db.query(OperatorStep).all()}
    assert steps[old_id].screenshot_b64 is None
    assert steps[old_id].thought == "thought stays"
    assert steps[old_id].result == "result stays"
    assert steps[recent_id].screenshot_b64 == "thumb"
    assert steps[active_id].screenshot_b64 == "thumb"  # never mid-run
    assert db.get(OperatorRun, old_id).goal == "goal text stays"
    db.close()


def test_screenshot_retention_keeps_newest_20_runs():
    db = _retention_session()
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    ids = []
    for i in range(25):  # oldest first, newest last
        ids.append(_add_run(db, now - timedelta(minutes=25 - i)))
    cleared = operator_loop.prune_old_screenshots(
        db, now=now, max_age_days=3650, keep_recent_runs=20)
    assert cleared == 5
    steps = {s.run_id: s for s in db.query(OperatorStep).all()}
    assert all(steps[run_id].screenshot_b64 is None for run_id in ids[:5])
    assert all(steps[run_id].screenshot_b64 == "thumb" for run_id in ids[5:])
    db.close()


# ---------------------------------------------------------------- Gemini hybrid
def test_gemini_catalog_defaults_and_cloud_flag():
    gemini = providers.provider_def("gemini")
    assert gemini["default_model"] == "gemini-3.5-flash-lite"
    assert gemini["models"] == ["gemini-3.5-flash-lite", "gemini-3.6-flash"]
    assert providers.default_vision_model("gemini") == "gemini-3.5-flash-lite"
    assert providers.is_cloud_provider("gemini") is True
    assert providers.is_cloud_provider("ultron-brain") is False
    listed = {p["id"]: p for p in providers.list_providers()}
    assert listed["gemini"]["cloud"] is True
    assert listed["ollama"]["cloud"] is False


def test_gemini_vision_payload_omits_temperature(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "plan-json"}}]})

    monkeypatch.setattr(
        providers, "CLIENT_FACTORY",
        lambda timeout: httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout))
    out = providers.vision_chat(
        "gemini", "gemini-3.5-flash-lite", "look", "QUJD", "jpeg")
    assert out == "plan-json"
    assert "generativelanguage.googleapis.com" in captured["url"]
    assert captured["json"]["model"] == "gemini-3.5-flash-lite"
    assert "temperature" not in captured["json"]
    content = captured["json"]["messages"][1]["content"]
    assert content[1]["image_url"]["url"] == "data:image/jpeg;base64,QUJD"


def test_operator_provider_settings_status_and_test(client, monkeypatch):
    original = client.get("/api/settings").json()
    tested = []

    def fake_test(provider, model):
        tested.append((provider, model))
        return {"ok": True, "provider": provider, "model": model,
                "message": "Connected."}

    monkeypatch.setattr(providers, "test_provider", fake_test)
    try:
        saved = client.put("/api/settings", json={
            "provider": "ultron-brain", "model": "qwen2.5-vl-3b",
            "operator_provider": "gemini", "vision_model": ""}).json()
        assert saved["provider"] == "ultron-brain"       # Chat stays local
        assert saved["operator_provider"] == "gemini"    # Operator cloud
        assert saved["operator_provider_effective"] == "gemini"

        status = client.get("/api/operator/status").json()
        assert status["chat_provider"] == "ultron-brain"
        assert status["operator_provider"] == "gemini"
        assert status["operator_provider_name"] == "Google Gemini"
        assert status["operator_model"] == "gemini-3.5-flash-lite"
        assert status["vision_model"] == "gemini-3.5-flash-lite"
        assert status["operator_cloud"] is True

        r = client.post("/api/settings/test-provider",
                        json={"provider": "gemini"})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert tested == [("gemini", "gemini-3.5-flash-lite")]

        assert client.put("/api/settings", json={
            "operator_provider": "not-a-provider"}).status_code == 400

        # Clearing operator_provider returns to same-as-chat behaviour.
        saved = client.put("/api/settings", json={
            "operator_provider": "", "vision_model": "qwen2.5-vl-3b"}).json()
        assert saved["operator_provider"] == ""
        assert saved["operator_provider_effective"] == "ultron-brain"
    finally:
        client.put("/api/settings", json={
            "provider": original.get("provider") or "ultron-brain",
            "model": original.get("model") or "qwen2.5-vl-3b",
            "operator_provider": original.get("operator_provider") or "",
            "vision_model": original.get("vision_model") or ""})


def test_operator_loop_uses_gemini_while_chat_stays_local(client, monkeypatch):
    original = client.get("/api/settings").json()
    captured = {}

    def fake_vision(provider, model, prompt, image_b64, image_format="jpeg",
                    timeout=90.0):
        captured.update(provider=provider, model=model)
        return ('{"thought":"done","action":"done","done":true,'
                '"summary":"Gemini saw the screen."}')

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(providers, "vision_chat", fake_vision)
    operator_core.set_driver(operator_core.MockDriver())
    operator_core.clear_emergency_stop()
    try:
        client.put("/api/settings", json={
            "provider": "ultron-brain", "model": "qwen2.5-vl-3b",
            "operator_provider": "gemini", "vision_model": ""})
        r = client.post("/api/operator/runs", json={
            "goal": "check the screen", "mode": "auto", "demo": False})
        assert r.status_code == 201, r.text
        run_id = r.json()["id"]
        deadline = time.time() + 15
        run = None
        while time.time() < deadline:
            run = client.get(f"/api/operator/runs/{run_id}").json()
            if run["status"] in ("completed", "failed", "stopped"):
                break
            time.sleep(0.1)
        assert run["status"] == "completed", run
        assert run["provider"] == "gemini"
        assert run["model"] == "gemini-3.5-flash-lite"
        assert run["demo"] is False
        assert captured == {"provider": "gemini",
                            "model": "gemini-3.5-flash-lite"}
        assert client.get("/api/settings").json()["provider"] == "ultron-brain"
    finally:
        operator_core.clear_emergency_stop()
        operator_core.set_driver(None)
        client.put("/api/settings", json={
            "provider": original.get("provider") or "ultron-brain",
            "model": original.get("model") or "qwen2.5-vl-3b",
            "operator_provider": original.get("operator_provider") or "",
            "vision_model": original.get("vision_model") or ""})


def test_gemini_setup_helper_is_masked_and_crlf():
    bat = (ROOT / "setup-gemini.bat").read_bytes()
    assert b"\r\n" in bat and bat.count(b"\n") == bat.count(b"\r\n")
    assert b"scripts\\setup-gemini.ps1" in bat
    # setup-gemini.ps1 is now a delegating wrapper; the masked-key
    # logic lives in the shared setup-api-key.ps1 (intended design,
    # same prompts/messages for Gemini).
    wrapper = (ROOT / "scripts" / "setup-gemini.ps1").read_text(
        encoding="utf-8")
    assert "setup-api-key.ps1" in wrapper
    assert "-Provider gemini" in wrapper
    script = (ROOT / "scripts" / "setup-api-key.ps1").read_text(
        encoding="utf-8")
    assert "Read-Host" in script and "-AsSecureString" in script
    assert ".env.example" in script and "Copy-Item" in script
    assert "WriteAllText" in script
    assert "Test Operator provider" in script
    # The key variables must never be printed (wrapper or shared).
    for text in (wrapper, script):
        assert "Write-Host $plainKey" not in text
        assert "Write-Host $value" not in text
        assert 'Write-Host "GEMINI_' + "API" + "_KEY=" not in text
