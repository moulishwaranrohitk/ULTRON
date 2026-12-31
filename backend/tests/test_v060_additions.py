"""ULTRON v0.6.0 additions: instant commands, reminders, Pilot,
screen-explain, morning brief, NVIDIA provider, Call Me (agentring).
All external systems mocked; no live call, no real key."""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ultron-v060-test-"))
os.environ.setdefault("ULTRON_DB_URL",
                      f"sqlite:///{(_TMP / 'test.db').as_posix()}")
os.environ.setdefault("ULTRON_WORKSPACE", str(_TMP))
os.environ.setdefault("ULTRON_BRAIN_DIR", str(_TMP / "brain_data"))
for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
           "ANTHROPIC_API_KEY", "OLLAMA_BASE_URL", "NVIDIA_API_KEY",
           "AGENTRING_API_KEY"):
    os.environ.setdefault(_k, "")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.brain import providers  # noqa: E402
from app.callme import client as callme_client  # noqa: E402
from app.callme import service as callme_service  # noqa: E402
from app.core import actions, orchestrator, reminders, system_control  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _chat(client, message):
    return client.post("/api/chat", json={"message": message}).json()


# ---------------------------------------------------------------- instant
@pytest.mark.parametrize("phrase,kind", [
    ("time enna", "time"), ("நேரம் என்ன", "time"),
    ("date enna", "date"), ("volume up", "volume_up"),
    ("sound kammi pannu", "volume_down"), ("mute pannu", "mute"),
    ("paatu pause pannu", "media_play_pause"),
    ("next song", "media_next"), ("adutha paatu", "media_next"),
    ("brightness up", "brightness_up"), ("lock pc", "lock"),
    ("pc lock pannu", "lock"), ("weather today", "weather"),
    ("innai weather", "weather"),
])
def test_instant_parser(phrase, kind):
    assert actions.parse_instant_command(phrase)["kind"] == kind


def test_instant_parser_values():
    assert actions.parse_instant_command("volume 40") == {
        "kind": "volume_set", "percent": 40}
    assert actions.parse_instant_command("brightness 60") == {
        "kind": "brightness_set", "percent": 60}
    assert actions.parse_instant_command(
        "weather in chennai")["city"] == "Chennai"


def test_chat_time_date_volume_media(client, monkeypatch):
    calls = []
    monkeypatch.setattr(system_control, "volume_set",
                        lambda pct, **k: calls.append(pct)
                        or f"Volume set to about {pct}%, Sir.")
    monkeypatch.setattr(system_control, "media_play_pause",
                        lambda **k: "Play/pause pressed, Sir.")
    assert "time" in _chat(client, "time enna")["reply"].lower()
    assert "Sir" in _chat(client, "நேரம் என்ன")["reply"]
    assert "40%" in _chat(client, "volume 40")["reply"]
    assert calls == [40]
    assert "Play/pause" in _chat(client, "paatu pause pannu")["reply"]


def test_volume_keys_injectable():
    sent = []
    system_control.volume_up(sender=sent.append)
    assert sent == [system_control.VK_VOLUME_UP] * 2
    sent.clear()
    system_control.volume_set(50, sender=sent.append)
    assert sent.count(system_control.VK_VOLUME_DOWN) == 50
    assert sent.count(system_control.VK_VOLUME_UP) == 25
    with pytest.raises(system_control.SystemControlError):
        system_control.volume_up(system="linux")


def test_brightness_wmi_injectable_and_honest_failure():
    seen = []

    def runner(argv):
        seen.append(argv)
        return 0, "50\n", ""

    reply = system_control.brightness_step(1, runner=runner)
    assert "60%" in reply
    assert all(isinstance(a, list) for a in seen)
    with pytest.raises(system_control.SystemControlError):
        system_control.brightness_set(
            50, runner=lambda argv: (3, "", "no wmi"))


def test_chat_lock_requires_confirm(client, monkeypatch):
    locked = []
    monkeypatch.setattr(system_control, "lock_pc",
                        lambda **k: locked.append(True)
                        or "PC locked, Sir.")
    r = _chat(client, "lock pc")
    assert "confirm: lock pc" in r["reply"] and locked == []
    r = _chat(client, "confirm: lock pc")
    assert "locked" in r["reply"] and locked == [True]


def test_chat_weather_city_saved_and_cited(client, monkeypatch):
    monkeypatch.setattr(
        system_control, "fetch_weather",
        lambda city, **k: {"city": city, "temp_c": "31",
                           "feels_like_c": "34",
                           "description": "Sunny", "humidity": "60",
                           "min_c": "26", "max_c": "33",
                           "source": "wttr.in"})
    r = _chat(client, "weather in chennai")
    assert "Chennai" in r["reply"] and "wttr.in" in r["reply"]
    assert client.get("/api/settings").json()["weather_city"] == "Chennai"
    r = _chat(client, "weather today")
    assert "Chennai" in r["reply"]


def test_weather_offline_honest():
    def factory(timeout):
        def handler(request):
            raise httpx.ConnectError("offline", request=request)
        return httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(system_control.SystemControlError) as exc:
        system_control.fetch_weather("Chennai", client_factory=factory)
    assert "offline" in str(exc.value)


# ---------------------------------------------------------------- reminders
def test_reminder_parser_variants():
    now = datetime(2026, 12, 24, 18, 0,
                   tzinfo=timezone(timedelta(hours=5, minutes=30)))
    parsed = reminders.parse_reminder_command(
        "remind me in 20 minutes to stretch", now=now)
    assert parsed["text"] == "stretch"
    assert parsed["due_at"] == now.astimezone(timezone.utc) \
        + timedelta(minutes=20)
    parsed = reminders.parse_reminder_command(
        "20 minutes-la stretch remind pannu", now=now)
    assert parsed["text"] == "stretch"
    parsed = reminders.parse_reminder_command(
        "remind me to drink water at 7", now=now)
    # 18:00 now: next 7 is 19:00 today.
    assert parsed["due_at"].astimezone(now.tzinfo).hour == 19
    parsed = reminders.parse_reminder_command(
        "7 manikku call amma remind pannu", now=now)
    assert parsed["text"] == "call amma"
    parsed = reminders.parse_reminder_command(
        "20 நிமிடத்தில் தண்ணீர் குடி நினைவூட்டு", now=now)
    assert parsed is not None and parsed["action"] == "create"
    assert reminders.parse_reminder_command(
        "list reminders")["action"] == "list"
    assert reminders.parse_reminder_command(
        "cancel reminder 3") == {"action": "cancel", "id": 3}
    assert reminders.parse_reminder_command("hello") is None


def test_reminders_api_due_queue_and_chat(client):
    r = client.post("/api/reminders",
                    json={"text": "stretch", "in_minutes": 30})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert any(x["id"] == rid
               for x in client.get("/api/reminders").json())
    # Force due, then pet queue consumes once.
    past = (datetime.now(timezone.utc)
            - timedelta(minutes=1)).isoformat()
    r2 = client.post("/api/reminders",
                     json={"text": "drink water", "due_at": past})
    due = client.get("/api/reminders/due").json()["due"]
    assert any(x["id"] == r2.json()["id"] for x in due)
    due2 = client.get("/api/reminders/due").json()["due"]
    assert not any(x["id"] == r2.json()["id"] for x in due2)
    assert client.delete(f"/api/reminders/{rid}").status_code == 200
    assert client.delete("/api/reminders/999999").status_code == 404
    r = _chat(client, "remind me in 15 minutes to walk")
    assert "walk" in r["reply"] and "Sir" in r["reply"]
    r = _chat(client, "list reminders")
    assert "walk" in r["reply"]


def test_morning_brief(client, monkeypatch):
    monkeypatch.setattr(
        system_control, "fetch_weather",
        lambda city, **k: {"city": city, "temp_c": "31",
                           "feels_like_c": "34",
                           "description": "Sunny", "humidity": "60",
                           "min_c": "26", "max_c": "33",
                           "source": "wttr.in"})
    r = _chat(client, "morning brief")
    assert "Good morning, Sir" in r["reply"]
    assert "Active tasks" in r["reply"]
    assert "Opensky" in r["reply"]
    assert actions.parse_morning_brief("kaalai brief")


# ---------------------------------------------------------------- pilot/screen
def test_pilot_alias_starts_ask_run(client, monkeypatch):
    from app.operator import loop as operator_loop

    class FakeRun:
        id = 42

    seen = {}
    monkeypatch.setattr(
        operator_loop, "start_run",
        lambda db, goal, mode="ask": seen.update(goal=goal, mode=mode)
        or FakeRun())
    r = _chat(client, "Pilot mode. open notepad and type hi")
    assert "Pilot mode on, Sir" in r["reply"]
    assert seen == {"goal": "open notepad and type hi", "mode": "ask"}
    assert actions.parse_pilot_command(
        "pilot mode-la chrome open pannu")["goal"] \
        == "chrome open pannu"


def test_screen_explain_cloud_warning(client, monkeypatch):
    monkeypatch.setattr(
        orchestrator.operator_locate, "explain_screen",
        lambda settings: {"explanation": "Chrome is open, Sir.",
                          "provider": "gemini", "model": "m",
                          "cloud": True})
    r = _chat(client, "screen-la enna iruku")
    assert "Chrome is open" in r["reply"]
    assert "cloud" in r["reply"]
    assert actions.parse_screen_explain("what's on my screen")
    assert actions.parse_screen_explain("ஸ்கிரீனில் என்ன இருக்கு")


# ---------------------------------------------------------------- NVIDIA
def test_nvidia_provider_registered_and_openai_compat(monkeypatch):
    definition = providers.provider_def("nvidia")
    assert definition["env"] == "NVIDIA_API_KEY"
    assert definition["default_model"] == \
        "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert providers.is_cloud_provider("nvidia")
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"choices": [
            {"message": {"content": "hello Sir"}}]})

    monkeypatch.setenv("NVIDIA_API_KEY", "test-nvidia-key")
    monkeypatch.setattr(
        providers, "CLIENT_FACTORY",
        lambda timeout: httpx.Client(
            transport=httpx.MockTransport(handler)))
    reply = providers.chat_llm(
        "nvidia", "", [{"role": "user", "content": "hi"}])
    assert reply == "hello Sir"
    assert seen["url"] == \
        "https://integrate.api.nvidia.com/v1/chat/completions"
    assert seen["auth"] == "Bearer test-nvidia-key"


# ---------------------------------------------------------------- Call Me
def test_callme_parser_matrix():
    assert actions.parse_callme_command("call me")["kind"] == "call"
    assert actions.parse_callme_command(
        "enakku call pannu")["kind"] == "call"
    assert actions.parse_callme_command(
        "phone-ku call pannu")["kind"] == "call"
    assert actions.parse_callme_command(
        "எனக்கு கால் பண்ணு")["kind"] == "call"
    assert actions.parse_callme_command(
        "call me when done")["kind"] == "arm_completion"
    assert actions.parse_callme_command(
        "mudinjadhum call pannu")["kind"] == "arm_completion"
    parsed = actions.parse_callme_command("message me dinner ready")
    assert parsed == {"kind": "message", "text": "dinner ready"}
    assert actions.parse_callme_command(
        "enakku message pannu dinner ready")["text"] == "dinner ready"


def test_callme_client_jsonrpc_session_and_sse():
    requests = []

    def handler(request):
        import json as _json

        body = _json.loads(request.content)
        requests.append((body, dict(request.headers)))
        if body["method"] == "initialize":
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"],
                           "result": {"protocolVersion": "2025-03-26"}},
                headers={"Mcp-Session-Id": "sess-123"})
        if body["method"] == "notifications/initialized":
            return httpx.Response(202, json={})
        # tools/call answered as SSE with keep-alive comments.
        payload = {"jsonrpc": "2.0", "id": body["id"], "result": {
            "content": [{"type": "text", "text": "call done"}]}}
        return httpx.Response(
            200, text=f": keep-alive\n\ndata: {_json.dumps(payload)}\n\n",
            headers={"content-type": "text/event-stream"})

    client_obj = callme_client.AgentringClient(
        key="test-key", url="https://agentring.io/mcp",
        client_factory=lambda timeout: httpx.Client(
            transport=httpx.MockTransport(handler)))
    client_obj.initialize()
    assert client_obj.session_id == "sess-123"
    result = client_obj.call("Sir asked", context="task done")
    assert result == "call done"
    tool_body, tool_headers = requests[-1]
    assert tool_body["method"] == "tools/call"
    assert tool_body["params"]["name"] == "call"
    assert tool_body["params"]["arguments"]["reason"] == "Sir asked"
    assert tool_headers["mcp-session-id"] == "sess-123"
    assert tool_headers["authorization"] == "Bearer test-key"


def test_callme_redaction_and_caps():
    cleaned = callme_client.clean_outgoing(
        "password=hunter2 token abcdefghijklmnopqrstuvwxyz0123456789 "
        + "x" * 2000, 500)
    assert "hunter2" not in cleaned
    assert len(cleaned) <= 500


def test_callme_not_configured_chat_and_status(client, monkeypatch):
    monkeypatch.setattr(callme_service, "CLIENT_FACTORY", None)
    monkeypatch.setenv("AGENTRING_API_KEY", "")
    status = client.get("/api/callme/status").json()
    assert status["configured"] is False
    assert status["enabled"] is False  # auto-triggers default OFF
    assert "agentring" in status["attribution"]
    assert "key" not in str(status).lower().replace("api key", "")
    r = _chat(client, "enakku call pannu")
    assert "setup-agentring.bat" in r["reply"]
    assert "Calling you now" not in r["reply"]


def test_callme_guards_quiet_hours_and_cap(client, monkeypatch):
    settings = {"enabled": True, "quiet_start": "22:00",
                "quiet_end": "07:00", "max_calls_per_day": 5,
                "armed_completion_call": False}
    night = datetime(2026, 12, 24, 23, 30).astimezone()
    noon = datetime(2026, 12, 24, 12, 0).astimezone()
    assert callme_service.in_quiet_hours(settings, now=night)
    assert not callme_service.in_quiet_hours(settings, now=noon)
    # Disabled by default: trigger refused even at noon.
    from app.db import SessionLocal

    with SessionLocal() as db:
        allowed, why = callme_service.trigger_guard(db, now=noon)
    assert allowed is False and why in ("disabled", "not_configured")


def test_callme_message_and_call_with_fake_client(client, monkeypatch):
    sent = []

    class FakeClient:
        def initialize(self):
            return {}

        def send_message(self, text, reply_to=None):
            sent.append(("message", text))
            return "sent"

        def call(self, reason, context=None, urgent=None,
                 caller_name=None, voice=None):
            sent.append(("call", reason))
            return "transcript: Sir said hello"

    monkeypatch.setattr(callme_service, "CLIENT_FACTORY",
                        lambda: FakeClient())
    try:
        r = client.post("/api/callme/test-message",
                        json={"confirm": True}).json()
        assert r["ok"] is True
        assert client.post("/api/callme/test-message",
                           json={}).status_code == 400
        r = _chat(client, "call me")
        assert "Calling you now, Sir" in r["reply"]
        r = _chat(client, "message me dinner ready")
        assert "Message sent, Sir" in r["reply"]
        # Background call thread stores transcript.
        import time

        for _ in range(50):
            status = client.get("/api/callme/status").json()
            if status["last_call"] and \
                    status["last_call"]["state"] == "done":
                break
            time.sleep(0.1)
        assert status["last_call"]["state"] == "done"
        assert "Sir said hello" in status["last_call"]["transcript"]
        assert ("call", "Sir asked ULTRON to call him.") in sent
        # Settings round-trip.
        r = client.put("/api/callme/settings",
                       json={"enabled": True, "quiet_start": "23:00",
                             "max_calls_per_day": 3}).json()
        assert r["enabled"] is True and r["max_calls_per_day"] == 3
        client.put("/api/callme/settings", json={"enabled": False})
    finally:
        monkeypatch.setattr(callme_service, "CLIENT_FACTORY", None)
