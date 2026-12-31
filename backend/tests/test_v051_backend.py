"""ULTRON v0.5.1 backend fixes: robust app launch, brain state /
auto-start / one-click download+start, Gemini text+vision proof,
wake variants, and the Tamil/Tanglish/English deterministic matrix.

No real apps, network, microphone or API keys: Windows launching,
Gemini HTTP and the brain manager are all mocked/stubbed.
"""
import json
import os
import socket
import sys
import tempfile
import uuid
from pathlib import Path

if "app.main" not in sys.modules:
    _TMP = Path(tempfile.mkdtemp(prefix="ultron-v051-test-"))
    os.environ.setdefault("ULTRON_DB_URL",
                          f"sqlite:///{(_TMP / 'test.db').as_posix()}")
    os.environ.setdefault("ULTRON_WORKSPACE", str(_TMP))
    os.environ.setdefault("ULTRON_BRAIN_DIR", str(_TMP / "brain_data"))
    for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
               "ANTHROPIC_API_KEY", "OLLAMA_BASE_URL"):
        os.environ.setdefault(_k, "")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.brain import local, providers  # noqa: E402
from app.brain.local import BrainError, BrainManager  # noqa: E402
from app.core import actions, wake  # noqa: E402
from app.main import (app, autostart_brain_background,  # noqa: E402
                      maybe_autostart_brain)
from app.operator import core as operator_core  # noqa: E402

FAKE_KEY = "fake-gemini-key-not-real-12345"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _set_chat_local(client, operator_provider="", vision_model=""):
    return client.put("/api/settings", json={
        "provider": "ultron-brain", "model": "qwen2.5-vl-3b",
        "operator_provider": operator_provider,
        "vision_model": vision_model}).json()


class StubBrain:
    """Brain manager stub: not downloaded / stopped / starting."""

    def __init__(self, installed=False, running=None, starting=False):
        self._installed = installed
        self._running = running
        self._starting = starting
        self.base_url = "http://127.0.0.1:8081"
        self.started = []
        self.stopped = False

    def running_model(self):
        return self._running

    def is_starting(self):
        return self._starting

    def is_running(self):
        return bool(self._running) and not self._starting

    def any_model_installed(self):
        return self._installed

    def model_installed(self, entry):
        return self._installed

    def find_binary(self):
        return Path("/fake/llama-server") if self._installed else None

    def start(self, model_id):
        self.started.append(model_id)
        self._running = model_id
        return self.status()

    def stop(self):
        self.stopped = True
        self._running = None
        return self.status()

    def status(self):
        state = ("running" if self.is_running() else
                 "starting" if self._starting else
                 "stopped" if self._installed else "not_downloaded")
        return {"state": state, "error": "", "port": 8081,
                "downloaded": self._installed,
                "installed_models": ["qwen2.5-vl-3b"] if self._installed else [],
                "running": self.is_running(), "starting": self._starting,
                "base_url": self.base_url,
                "engine": {"installed": self._installed, "tag": "",
                           "binary": "", "path": ""},
                "running_model": self._running, "download": None,
                "models": [], "disk_free_bytes": 0, "data_dir": "/fake",
                "log_path": "logs/brain.log", "log_tail": "",
                "pending_start_model": None}


def _explode_llm(*args, **kwargs):
    raise AssertionError("deterministic command must not reach the LLM")


# ------------------------------------------------------------ Windows launch
def test_windows_candidate_paths_all_apps(monkeypatch):
    monkeypatch.setenv("ProgramFiles", "/pf")
    monkeypatch.setenv("ProgramFiles(x86)", "/pf86")
    monkeypatch.setenv("LOCALAPPDATA", "/local")
    monkeypatch.setenv("SystemRoot", "/win")
    chrome = operator_core._windows_candidate_paths("chrome")
    assert len(chrome) == 3 and all(p.endswith("chrome.exe") for p in chrome)
    assert any(p.startswith("/pf/") for p in chrome)
    assert any(p.startswith("/pf86/") for p in chrome)
    assert any(p.startswith("/local/") for p in chrome)
    edge = operator_core._windows_candidate_paths("edge")
    assert len(edge) == 3 and all(p.endswith("msedge.exe") for p in edge)
    vscode = operator_core._windows_candidate_paths("vscode")
    assert len(vscode) == 3 and all(p.endswith("Code.exe") for p in vscode)
    for app_name, exe in (("notepad", "notepad.exe"),
                          ("calculator", "calc.exe"),
                          ("paint", "mspaint.exe"),
                          ("explorer", "explorer.exe")):
        paths = operator_core._windows_candidate_paths(app_name)
        assert paths and all(p.endswith(exe) for p in paths)


def test_windows_candidate_paths_userprofile_fallback(monkeypatch):
    monkeypatch.setenv("ProgramFiles", "/pf")
    monkeypatch.setenv("ProgramFiles(x86)", "/pf86")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("USERPROFILE", "/Users/sir")
    chrome = operator_core._windows_candidate_paths("chrome")
    assert any("AppData" in p and "Local" in p for p in chrome)


def test_resolve_app_argv_windows_pf86(monkeypatch):
    monkeypatch.setattr(operator_core.platform, "system", lambda: "Windows")
    monkeypatch.setenv("ProgramFiles", "/pf")
    monkeypatch.setenv("ProgramFiles(x86)", "/pf86")
    monkeypatch.setenv("LOCALAPPDATA", "/local")
    monkeypatch.setattr(operator_core.os.path, "isfile",
                        lambda p: p.startswith("/pf86/"))
    monkeypatch.setattr(operator_core, "_windows_app_paths_registry",
                        lambda app: None)
    assert operator_core.resolve_app_argv("chrome") == [
        "/pf86/Google/Chrome/Application/chrome.exe"]


class FakeProc:
    def __init__(self, codes):
        self._codes = list(codes)
        self.pid = 4242
        self.returncode = None

    def poll(self):
        if self._codes:
            self.returncode = self._codes.pop(0)
        return self.returncode


def _mock_windows_launch(monkeypatch, proc=None, popen_error=None):
    captured = {}
    monkeypatch.setattr(operator_core.platform, "system", lambda: "Windows")
    monkeypatch.setattr(
        operator_core, "resolve_app_argv",
        lambda app: [r"C:\Program Files\Google\Chrome\Application\chrome.exe"])

    def fake_popen(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        if popen_error:
            raise popen_error
        return proc

    monkeypatch.setattr(operator_core.subprocess, "Popen", fake_popen)
    return captured


def test_launch_app_chrome_handoff_exit_zero_is_success(monkeypatch):
    captured = _mock_windows_launch(monkeypatch, proc=FakeProc([0]))
    result = operator_core.launch_app("chrome")
    assert result["ok"] and result["method"] == "popen"
    assert result["exit_code"] == 0
    kwargs = captured["kwargs"]
    assert kwargs["creationflags"] & operator_core._DETACHED_PROCESS
    assert kwargs["creationflags"] & operator_core._CREATE_NEW_PROCESS_GROUP
    assert kwargs["close_fds"] is True
    assert kwargs["cwd"]  # safe cwd, never the backend's folder by accident


def test_launch_app_still_running_is_success(monkeypatch):
    _mock_windows_launch(monkeypatch, proc=FakeProc([None, None, None]))
    result = operator_core.launch_app("chrome", verify_timeout=0.01)
    assert result["ok"] and result["exit_code"] is None


def test_launch_app_quick_failure_falls_back_to_startfile(monkeypatch):
    _mock_windows_launch(monkeypatch, proc=FakeProc([3]))
    started = []
    monkeypatch.setattr(os, "startfile", lambda p: started.append(p),
                        raising=False)
    result = operator_core.launch_app("chrome")
    assert result["ok"] and result["method"] == "startfile"
    assert started and started[0].endswith("chrome.exe")


def test_launch_app_all_fallbacks_fail_is_honest(monkeypatch):
    _mock_windows_launch(monkeypatch, proc=FakeProc([3]))

    def bad_startfile(path):
        raise OSError("shell refused")

    monkeypatch.setattr(os, "startfile", bad_startfile, raising=False)
    with pytest.raises(operator_core.OperatorUnavailable,
                       match="would not start it"):
        operator_core.launch_app("chrome")


def test_launch_app_popen_error_without_shell(monkeypatch):
    _mock_windows_launch(monkeypatch, popen_error=OSError("WinError 193"))
    if hasattr(os, "startfile"):
        monkeypatch.delattr(os, "startfile")
    with pytest.raises(operator_core.OperatorUnavailable,
                       match="direct launch failed"):
        operator_core.launch_app("chrome")


def test_launch_app_not_found_and_explorer_exit_one(monkeypatch):
    monkeypatch.setattr(operator_core, "resolve_app_argv", lambda app: None)
    with pytest.raises(operator_core.OperatorUnavailable, match="not found"):
        operator_core.launch_app("chrome")
    _mock_windows_launch(monkeypatch, proc=FakeProc([1]))
    assert operator_core.launch_app("explorer")["ok"]


def test_launch_url_fallbacks(monkeypatch):
    monkeypatch.setattr(operator_core.webbrowser, "open", lambda url: False)
    opened = []
    monkeypatch.setattr(os, "startfile", lambda u: opened.append(u),
                        raising=False)
    result = operator_core.launch_url("https://www.youtube.com")
    assert result["method"] == "startfile" and opened

    # startfile fails -> Explorer shell.
    def bad_startfile(url):
        raise OSError("no association")

    monkeypatch.setattr(os, "startfile", bad_startfile, raising=False)
    monkeypatch.setattr(operator_core.platform, "system", lambda: "Windows")
    monkeypatch.setattr(operator_core, "resolve_app_argv",
                        lambda app: [r"C:\Windows\explorer.exe"])
    monkeypatch.setattr(operator_core.subprocess, "Popen",
                        lambda argv, **kw: FakeProc([1]))
    result = operator_core.launch_url("https://www.youtube.com")
    assert result["method"] == "explorer"

    with pytest.raises(operator_core.OperatorUnavailable):
        operator_core.launch_url("file:///etc/passwd")


def test_action_error_localized_failure_replies(monkeypatch):
    def not_found(app):
        raise operator_core.OperatorUnavailable(
            f"App '{app}' was not found on this computer.")

    monkeypatch.setattr(operator_core, "launch_app", not_found)
    with pytest.raises(actions.ActionError) as exc:
        actions.launch_app("chrome")
    assert exc.value.code == "not_found"
    en = actions.launch_failure_reply(exc.value, "en")
    tanglish = actions.launch_failure_reply(exc.value, "tanglish")
    tamil = actions.launch_failure_reply(exc.value, "ta")
    assert "couldn't find Google Chrome" in en and "Sir" in en
    assert "kandupudikka mudiyala" in tanglish and "Sir" in tanglish
    assert "கண்டுபிடிக்க முடியவில்லை" in tamil and "Sir" in tamil
    assert "Opening" not in en + tanglish


def test_chat_open_failure_is_honest_and_audited(client, monkeypatch):
    _set_chat_local(client)
    monkeypatch.setattr(local, "manager", StubBrain(installed=False))

    def fail(key):
        raise actions.ActionError(
            "App 'chrome' was not found on this computer.",
            code="not_found", display="Google Chrome",
            detail="App 'chrome' was not found on this computer.")

    monkeypatch.setattr(actions, "launch_app", fail)
    r = client.post("/api/chat", json={"message": "chrome open pannu"}).json()
    assert r["mode"] == "assistant-action"
    assert "kandupudikka mudiyala" in r["reply"] and "Sir" in r["reply"]
    assert "Google Chrome open pandren, Sir." not in r["reply"]
    audit = client.get("/api/audit").json()
    assert any(a["action"] == "chat.open_app_failed" for a in audit)
    activity = client.get("/api/operator/actions").json()
    assert any(a["action"] == "open_app" and a["status"] == "error"
               for a in activity)


# ------------------------------------------------------------ wake variants
@pytest.mark.parametrize("text,kind,command", [
    ("hey ultra", "hey", ""),
    ("Hey Ultra, open chrome", "hey", "open chrome"),
    ("hey ultron wake up", "hey", ""),
    ("hey ultron wake up open chrome", "hey", "open chrome"),
    ("hey ultra wake up", "hey", ""),
    ("hey ultron", "hey", ""),
    ("daddy is home", "home", ""),
])
def test_wake_variants(text, kind, command):
    hit = wake.match_wake(text)
    assert hit["kind"] == kind and hit["command"] == command


@pytest.mark.parametrize("text", [
    "hey ultraman", "say hey ultra", "I said hey ultron wake up yesterday",
])
def test_wake_variants_no_false_positives(text):
    assert wake.match_wake(text) is None


def test_chat_wake_variants_execute(client, monkeypatch):
    _set_chat_local(client)
    monkeypatch.setattr(local, "manager", StubBrain(installed=False))
    launched = []
    monkeypatch.setattr(actions, "launch_app",
                        lambda key: launched.append(key) or "Google Chrome")
    r = client.post("/api/chat",
                    json={"message": "hey ultra open chrome"}).json()
    assert launched == ["chrome"]
    assert "At your service, Sir" in r["reply"]
    r = client.post("/api/chat",
                    json={"message": "hey ultron wake up"}).json()
    assert "At your service, Sir" in r["reply"]


# ------------------------------------------------- language / deterministic
def test_deterministic_matrix_brain_not_downloaded(client, monkeypatch):
    _set_chat_local(client)
    monkeypatch.setattr(local, "manager", StubBrain(installed=False))
    monkeypatch.setattr(providers, "chat_llm", _explode_llm)
    monkeypatch.setattr(actions, "launch_app", lambda key: "Google Chrome")
    cases = [
        ("open chrome", "Opening Google Chrome, Sir."),
        ("chrome open pannu", "Google Chrome open pandren, Sir."),
        ("குரோம் திற", "Google Chrome திறக்கிறேன், Sir."),
        ("hello", "Hello, Sir"),
        ("vanakkam", "Vanakkam, Sir"),
        ("eppadi irukeenga", "Vanakkam, Sir"),
        ("வணக்கம்", "வணக்கம், Sir"),
    ]
    for message, expected in cases:
        r = client.post("/api/chat", json={"message": message}).json()
        assert r["mode"] == "assistant-action", (message, r)
        assert expected in r["reply"], (message, r)
    marker = uuid.uuid4().hex[:8]
    r = client.post("/api/chat", json={
        "message": f"remember my favourite colour is cyan-{marker}"}).json()
    assert "Saved to memory, Sir" in r["reply"]
    r = client.post("/api/chat",
                    json={"message": "what do you remember"}).json()
    assert marker in r["reply"]
    marker2 = uuid.uuid4().hex[:8]
    r = client.post("/api/chat", json={
        "message": f"nyabagam vechuko en favourite colour magenta-{marker2}"}).json()
    assert "Nyabagam vechutten, Sir" in r["reply"]
    r = client.post("/api/chat",
                    json={"message": "enna nyabagam iruku"}).json()
    assert marker2 in r["reply"] and "Sir" in r["reply"]
    marker3 = uuid.uuid4().hex[:8]
    r = client.post("/api/chat", json={
        "message": f"நினைவில் வை என் பிடித்த நிறம் பச்சை-{marker3}"}).json()
    assert "நினைவில்" in r["reply"] and "Sir" in r["reply"]
    r = client.post("/api/chat",
                    json={"message": "என்ன நினைவில் இருக்கு"}).json()
    assert marker3 in r["reply"]


def test_deterministic_open_any_provider_brain_stopped(client, monkeypatch):
    monkeypatch.setattr(local, "manager", StubBrain(installed=True))
    monkeypatch.setattr(providers, "chat_llm", _explode_llm)
    launched = []
    monkeypatch.setattr(actions, "launch_app",
                        lambda key: launched.append(key) or "Google Chrome")
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    try:
        client.put("/api/settings", json={
            "provider": "gemini", "model": "gemini-3.5-flash-lite",
            "operator_provider": "gemini", "vision_model": ""})
        r = client.post("/api/chat", json={"message": "open chrome"}).json()
        assert launched == ["chrome"] and r["mode"] == "assistant-action"
        _set_chat_local(client)  # brain stopped, chat local
        r = client.post("/api/chat",
                        json={"message": "chrome open pannu"}).json()
        assert launched == ["chrome", "chrome"]
        assert "open pandren, Sir" in r["reply"]
    finally:
        _set_chat_local(client)


def test_brain_not_downloaded_guidance_and_no_cloud_switch(client, monkeypatch):
    _set_chat_local(client, operator_provider="gemini")
    monkeypatch.setattr(local, "manager", StubBrain(installed=False))
    monkeypatch.setattr(providers, "chat_llm", _explode_llm)
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    try:
        r = client.post("/api/chat", json={
            "message": "explain quantum physics"}).json()
        assert r["mode"] == "local-demo"
        assert "Download + Start" in r["reply"]
        assert "local-demo" in r["reply"] and "Sir" in r["reply"]
        assert "NOT switched Chat to the cloud" in r["reply"]
        hint = r["action_hint"]
        assert hint["type"] == "brain_not_downloaded"
        assert hint["endpoint"] == "/api/brain/download-and-start"
        assert hint["gemini_available"] is True
        assert "download_and_start_brain" in hint["choices"]
        assert "switch_chat_to_gemini" in hint["choices"]
        # Chat provider was not silently moved to Gemini.
        assert client.get("/api/settings").json()["provider"] == "ultron-brain"

        r = client.post("/api/chat", json={
            "message": "quantum physics enna nu sollu"}).json()
        assert "download aagala" in r["reply"] and "Sir" in r["reply"]
        assert r["action_hint"]["type"] == "brain_not_downloaded"

        r = client.post("/api/chat", json={
            "message": "குவாண்டம் இயற்பியல் என்றால் என்ன"}).json()
        assert "download ஆகவில்லை" in r["reply"] and "Sir" in r["reply"]

        # v0.6.0: time is a deterministic instant command, answered
        # for real even with the brain not downloaded.
        r = client.post("/api/chat",
                        json={"message": "what time is it"}).json()
        assert r["mode"] == "assistant-action" and "time" in r["reply"].lower()
    finally:
        _set_chat_local(client)


def test_brain_stopped_and_starting_guidance(client, monkeypatch):
    _set_chat_local(client)
    monkeypatch.setattr(providers, "chat_llm", _explode_llm)
    monkeypatch.setattr(local, "manager", StubBrain(installed=True))
    r = client.post("/api/chat", json={
        "message": "explain quantum physics"}).json()
    assert "Brain page -> 'Start'" in r["reply"]
    assert r["action_hint"]["type"] == "brain_stopped"
    assert r["action_hint"]["endpoint"] == "/api/brain/start"

    monkeypatch.setattr(local, "manager",
                        StubBrain(installed=True, starting=True))
    r = client.post("/api/chat", json={
        "message": "explain quantum physics"}).json()
    assert "still loading" in r["reply"]
    assert r["action_hint"]["type"] == "brain_starting"


# ------------------------------------------------------------ brain manager
def _install_fake_model(mgr, entry):
    mgr.models_dir.mkdir(parents=True, exist_ok=True)
    for f in entry["files"]:
        with open(mgr.models_dir / f["filename"], "wb") as fh:
            fh.truncate(f["size"])


def _install_fake_binary(mgr):
    bindir = mgr.engine_dir / "btest"
    bindir.mkdir(parents=True, exist_ok=True)
    binary = bindir / "llama-server"
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    return binary


def test_brain_log_path_and_status_tail(tmp_path):
    mgr = BrainManager(root=tmp_path / "brain_data", port=18091)
    assert mgr.log_path == tmp_path / "logs" / "brain.log"
    mgr.log_path.parent.mkdir(parents=True)
    mgr.log_path.write_text("line one\nengine ready-ish\n")
    status = mgr.status()
    assert status["log_tail"].endswith("engine ready-ish")
    assert status["log_path"].endswith("logs/brain.log")
    assert status["pending_start_model"] is None
    assert "error" in status and "state" in status


def test_brain_port_conflict_clear_error_and_status(tmp_path):
    mgr = BrainManager(root=tmp_path / "brain_data", port=18092)
    _install_fake_model(mgr, local.catalog_entry("qwen2.5-1.5b"))
    _install_fake_binary(mgr)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 18092))
        sock.listen(1)
        with pytest.raises(BrainError, match="Port 18092 is already used"):
            mgr.start("qwen2.5-1.5b")
    status = mgr.status()
    assert "Port 18092" in status["error"]
    assert "brain.log" in status["error"]
    assert mgr.stop()["error"] == ""


def test_brain_download_and_start_paths(tmp_path, monkeypatch):
    mgr = BrainManager(root=tmp_path / "brain_data", port=18093)
    entry = local.catalog_entry("qwen2.5-1.5b")
    _install_fake_model(mgr, entry)
    _install_fake_binary(mgr)
    started = []
    monkeypatch.setattr(mgr, "start",
                        lambda mid: started.append(mid) or mgr.status())
    mgr.download_and_start("qwen2.5-1.5b")  # already installed
    assert started == ["qwen2.5-1.5b"]

    # Download running for same model arms pending start; other model errors.
    mgr._download = {"model_id": "qwen2.5-1.5b"}
    status = mgr.download_and_start("qwen2.5-1.5b")
    assert status["pending_start_model"] == "qwen2.5-1.5b"
    with pytest.raises(BrainError, match="Already downloading"):
        mgr.download_and_start("qwen2.5-3b")
    mgr.cancel_download()
    assert mgr._pending_start_model is None
    mgr._download = None

    # Worker completion fires the pending start.
    mgr._pending_start_model = "qwen2.5-1.5b"
    mgr._download_worker(entry)  # everything already on disk: no network
    assert started == ["qwen2.5-1.5b", "qwen2.5-1.5b"]
    assert mgr._pending_start_model is None


def test_brain_start_while_starting_is_idempotent(tmp_path):
    mgr = BrainManager(root=tmp_path / "brain_data", port=18094)
    mgr._process = FakeProc([None, None])
    mgr._running_model = "qwen2.5-vl-3b"
    mgr._starting = True
    status = mgr.start("qwen2.5-vl-3b")
    assert status["state"] == "starting"
    mgr._process = None
    mgr._starting = False


def test_brain_health_thread_stop_race_and_timeout(tmp_path, monkeypatch):
    mgr = BrainManager(root=tmp_path / "brain_data", port=18095)
    proc = FakeProc([None])
    mgr._process = None  # stopped before health thread ran
    mgr._wait_healthy(proc, timeout=0)
    assert mgr._last_error == ""  # a stop is not an error

    # Load timeout warns but stays 'starting'; later exit is reported.
    proc2 = FakeProc([None, None, 5])
    mgr._process = proc2
    mgr._starting = True
    seen = {}

    def fake_sleep(_seconds):
        seen["starting"] = mgr._starting
        seen["error"] = mgr._last_error

    monkeypatch.setattr(local.time, "sleep", fake_sleep)
    mgr._wait_healthy(proc2, timeout=0)
    assert seen["starting"] is True
    assert "taking very long" in seen["error"]
    assert mgr._starting is False
    assert "exit code 5" in mgr._last_error
    mgr._process = None


def test_brain_download_and_start_api(client, monkeypatch):
    _set_chat_local(client)
    stub = StubBrain(installed=False)
    calls = []

    def fake_download_and_start(model_id):
        calls.append(model_id)
        return {**stub.status(), "state": "downloading",
                "pending_start_model": model_id}

    stub.download_and_start = fake_download_and_start
    monkeypatch.setattr(local, "manager", stub)
    r = client.post("/api/brain/download-and-start",
                    json={"model_id": "qwen2.5-vl-3b"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pending_start_model"] == "qwen2.5-vl-3b"
    assert body["settings"]["provider"] == "ultron-brain"
    r = client.post("/api/brain/download",
                    json={"model_id": "qwen2.5-vl-3b", "start_after": True})
    assert r.status_code == 200
    assert calls == ["qwen2.5-vl-3b", "qwen2.5-vl-3b"]
    status = client.get("/api/brain/status").json()
    assert status["autostart"] is True
    assert "log_tail" in status and "error" in status


# ------------------------------------------------------------ auto-start
def test_brain_autostart_setting_default_and_toggle(client):
    client.put("/api/settings", json={"brain_autostart": True})
    assert client.get("/api/settings").json()["brain_autostart"] is True
    saved = client.put("/api/settings",
                       json={"brain_autostart": False}).json()
    assert saved["brain_autostart"] is False
    client.put("/api/settings", json={"brain_autostart": True})


def test_maybe_autostart_brain(client, monkeypatch):
    _set_chat_local(client, operator_provider="gemini")
    client.put("/api/settings", json={"brain_autostart": True})
    monkeypatch.delenv("ULTRON_BRAIN_AUTOSTART", raising=False)
    stub = StubBrain(installed=True)
    monkeypatch.setattr(local, "manager", stub)
    try:
        status = maybe_autostart_brain()
        assert stub.started == ["qwen2.5-vl-3b"]
        assert status["state"] == "running"
        # Provider selection untouched by auto-start.
        settings = client.get("/api/settings").json()
        assert settings["provider"] == "ultron-brain"
        assert settings["operator_provider"] == "gemini"

        client.put("/api/settings", json={"brain_autostart": False})
        stub2 = StubBrain(installed=True)
        monkeypatch.setattr(local, "manager", stub2)
        assert maybe_autostart_brain() is None
        assert stub2.started == []

        client.put("/api/settings", json={"brain_autostart": True})
        monkeypatch.setenv("ULTRON_BRAIN_AUTOSTART", "0")
        assert maybe_autostart_brain() is None
        assert stub2.started == []
    finally:
        client.put("/api/settings", json={"brain_autostart": True})
        _set_chat_local(client)


def test_lifespan_autostarts_downloaded_brain(client, monkeypatch):
    _set_chat_local(client)
    client.put("/api/settings", json={"brain_autostart": True})
    monkeypatch.delenv("ULTRON_BRAIN_AUTOSTART", raising=False)
    stub = StubBrain(installed=True)
    monkeypatch.setattr(local, "manager", stub)
    with TestClient(app) as inner:
        # Health answers immediately; auto-start runs in background.
        assert inner.get("/api/health").status_code == 200
        deadline = __import__("time").time() + 5
        while not stub.started and __import__("time").time() < deadline:
            __import__("time").sleep(0.05)
        assert stub.started == ["qwen2.5-vl-3b"]


def test_autostart_background_failure_logged_not_blocking(client, monkeypatch,
                                                           capsys):
    _set_chat_local(client)
    client.put("/api/settings", json={"brain_autostart": True})
    monkeypatch.delenv("ULTRON_BRAIN_AUTOSTART", raising=False)
    stub = StubBrain(installed=True)

    def boom(model_id):
        raise BrainError("Port 8081 is already used by another program")

    stub.start = boom
    monkeypatch.setattr(local, "manager", stub)
    thread = autostart_brain_background()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert "auto-start failed" in capsys.readouterr().out
    # Backend itself is unaffected.
    assert client.get("/api/health").status_code == 200


# ------------------------------------------------------------ Gemini proof
@pytest.mark.parametrize("status,kind,needle", [
    (400, "http", "key sari illa"),
    (403, "http", "setup-gemini.bat"),
    (404, "http", "gemini-3.5-flash-lite"),
    (429, "http", "quota"),
    (500, "http", "Google side"),
    (None, "network", "Internet reach aagala"),
    (None, "config", "setup-gemini.bat"),
])
def test_gemini_error_mapping(status, kind, needle):
    detail = "API key not valid" if status == 400 else "boom"
    error = providers.ProviderError(
        f"Google Gemini returned HTTP {status}: {detail}",
        status_code=status, kind=kind)
    hint = providers.gemini_error_hint(error, "gemini-9-ultra")
    assert needle in hint and "Sir" in hint
    assert FAKE_KEY not in hint


def _gemini_factory(calls, text_status=200, vision_status=200):
    def handler(request):
        payload = json.loads(request.content)
        calls.append(payload)
        is_vision = "image_url" in json.dumps(payload)
        status = vision_status if is_vision else text_status
        if status != 200:
            return httpx.Response(status, json={
                "error": {"message": "mocked failure"}})
        content = "Red" if is_vision else "OK"
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content}}]})

    return lambda timeout: httpx.Client(
        transport=httpx.MockTransport(handler), timeout=timeout)


def test_gemini_proof_text_and_vision(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _gemini_factory(calls))
    result = providers.test_gemini("models/gemini-3.5-flash-lite")
    assert result["ok"] is True
    assert result["text_ok"] is True and result["vision_ok"] is True
    assert result["model"] == "gemini-3.5-flash-lite"  # models/ stripped
    assert result["key_saved"] is True and result["tested_at"]
    assert len(calls) == 2  # BOTH calls really attempted
    assert all(c["model"] == "gemini-3.5-flash-lite" for c in calls)
    vision_payload = json.dumps(calls[1])
    assert "data:image/jpeg;base64," in vision_payload
    assert FAKE_KEY not in json.dumps(result)


def test_gemini_proof_partial_failure_and_404(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY",
                        _gemini_factory(calls, text_status=429))
    result = providers.test_gemini()
    assert result["ok"] is False
    assert result["text_ok"] is False and result["vision_ok"] is True
    assert "quota" in result["hint"]
    assert len(calls) == 2

    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY",
                        _gemini_factory(calls, text_status=404,
                                        vision_status=404))
    result = providers.test_gemini("gemini-9-ultra")
    assert result["ok"] is False
    assert "gemini-3.5-flash-lite" in result["hint"]
    assert "exact-a" in result["hint"]


def test_gemini_proof_no_key_makes_no_calls(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")

    def exploding_factory(timeout):
        raise AssertionError("no key -> no network call")

    monkeypatch.setattr(providers, "CLIENT_FACTORY", exploding_factory)
    result = providers.test_gemini()
    assert result["ok"] is False and result["key_saved"] is False
    assert result["text_ok"] is False and result["vision_ok"] is False
    assert "setup-gemini.bat" in result["hint"]


def test_effective_vision_model_stale_and_custom():
    assert providers.effective_vision_model("gemini", "qwen2.5-vl-3b") == \
        "gemini-3.5-flash-lite"
    assert providers.effective_vision_model("gemini", "") == \
        "gemini-3.5-flash-lite"
    assert providers.effective_vision_model(
        "gemini", "models/gemini-3.6-flash") == "gemini-3.6-flash"
    assert providers.effective_vision_model(
        "gemini", "my-custom-model") == "my-custom-model"
    assert providers.effective_vision_model(
        "ultron-brain", "gemini-3.5-flash-lite") == "qwen2.5-vl-3b"


def test_gemini_api_persists_last_test(client, monkeypatch):
    _set_chat_local(client, operator_provider="gemini")
    monkeypatch.setattr(local, "manager", StubBrain(installed=True))
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _gemini_factory(calls))
    try:
        r = client.post("/api/settings/test-gemini", json={})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True and body["text_ok"] is True
        assert body["vision_ok"] is True
        assert body["model"] == "gemini-3.5-flash-lite"
        assert FAKE_KEY not in r.text

        status = client.get("/api/status").json()
        gemini = status["gemini"]
        assert gemini["key_saved"] is True
        assert gemini["operator_provider"] == "gemini"
        assert gemini["operator_model"] == "gemini-3.5-flash-lite"
        assert gemini["last_test"]["ok"] is True
        assert gemini["last_test"]["vision_ok"] is True
        assert status["brain"]["autostart"] is True
        assert FAKE_KEY not in json.dumps(status)

        op = client.get("/api/operator/status").json()
        assert op["gemini_key_saved"] is True
        assert op["gemini"]["is_operator"] is True
        assert op["gemini_last_test"]["ok"] is True
        assert FAKE_KEY not in json.dumps(op)

        # Existing test-provider route gets the same proof + persistence.
        r = client.post("/api/settings/test-provider",
                        json={"provider": "gemini"})
        assert r.json()["ok"] is True
        assert r.json()["vision_ok"] is True
        assert client.get("/api/settings").json()["gemini_last_test"]["ok"]
    finally:
        _set_chat_local(client)


def test_screenshot_state_status_then_select_gemini_and_test(client, monkeypatch):
    """Moulish's screenshot state: brain downloaded but NOT started,
    Gemini key saved, Operator still Same-as-Chat. /api/status must
    expose the whole HUD checklist, then selecting Gemini + Test must
    work end-to-end (mocked) without moving Chat off local."""
    from app.db import SessionLocal
    from app.memory.store import set_setting

    _set_chat_local(client, operator_provider="")  # Same-as-Chat
    client.put("/api/settings", json={"brain_autostart": True})
    with SessionLocal() as db:
        set_setting(db, "gemini_last_test", "")
    monkeypatch.setattr(local, "manager",
                        StubBrain(installed=True, running=None))
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _gemini_factory(calls))
    try:
        status = client.get("/api/status").json()
        assert status["brain"]["downloaded"] is True
        assert status["brain"]["running"] is False
        assert status["brain"]["state"] in ("ready", "stopped")
        assert status["brain"]["autostart"] is True
        assert status["gemini"]["key_saved"] is True
        assert status["gemini"]["last_test"] is None
        assert status["operator_provider"] == ""
        assert status["operator_provider_effective"] == "ultron-brain"
        assert status["gemini"]["operator_provider"] == "ultron-brain"
        assert FAKE_KEY not in json.dumps(status)

        saved = client.put("/api/settings", json={
            "operator_provider": "gemini", "vision_model": ""}).json()
        assert saved["operator_provider"] == "gemini"
        assert saved["operator_provider_effective"] == "gemini"
        assert saved["provider"] == "ultron-brain"  # Chat stays local

        r = client.post("/api/settings/test-provider",
                        json={"provider": "gemini"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True
        assert body["text_ok"] is True and body["vision_ok"] is True
        assert body["model"] == "gemini-3.5-flash-lite"
        assert len(calls) == 2

        status = client.get("/api/status").json()
        assert status["operator_provider_effective"] == "gemini"
        assert status["operator_model"] == "gemini-3.5-flash-lite"
        assert status["gemini"]["key_saved"] is True
        assert status["gemini"]["is_operator"] is True
        assert status["gemini"]["last_test"]["ok"] is True
        assert status["gemini"]["last_test"]["vision_ok"] is True
        assert FAKE_KEY not in json.dumps(status)
    finally:
        _set_chat_local(client)
