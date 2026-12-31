"""ULTRON v0.5.1 provider readiness: OpenAI / Anthropic Claude /
OpenRouter generalised from the Gemini proof.

Mocked HTTP only — no real network or API keys. Covers catalogs and
stale-model fallback, text+vision proof per provider, structured
error mapping (invalid key / billing / model / quota / offline),
providers_status + last-test persistence, key secrecy, and a mixed
Chat=Anthropic + Operator=OpenAI combination end to end.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

if "app.main" not in sys.modules:
    _TMP = Path(tempfile.mkdtemp(prefix="ultron-provider-test-"))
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
from app.main import app  # noqa: E402
from app.operator import core as operator_core  # noqa: E402

FAKE_KEYS = {
    "openai": "fake-openai-key-not-real-11111",
    "anthropic": "fake-anthropic-key-not-real-22222",
    "openrouter": "fake-openrouter-key-not-real-33333",
    "gemini": "fake-gemini-key-not-real-44444",
}
ENV = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
       "openrouter": "OPENROUTER_API_KEY", "gemini": "GEMINI_API_KEY"}
DEFAULTS = {"openai": "gpt-6-luna", "anthropic": "claude-haiku-5-5",
            "openrouter": "openai/gpt-6-luna",
            "gemini": "gemini-3.5-flash-lite"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _is_vision(payload):
    return "image_url" in json.dumps(payload) or \
        '"type": "image"' in json.dumps(payload)


def _factory(calls, responder=None):
    """Mock transport: records calls, answers OK/Red (or a planner
    'done' JSON when the prompt asks for one) per provider shape."""
    def handler(request):
        payload = json.loads(request.content) if request.content else {}
        calls.append({"url": str(request.url),
                      "headers": dict(request.headers), "json": payload})
        if responder is not None:
            return responder(request, payload)
        vision = _is_vision(payload)
        if vision and "done" in json.dumps(payload).lower() and \
                "operator" in json.dumps(payload).lower():
            content = ('{"thought":"done","action":"done","done":true,'
                       '"summary":"Saw the screen."}')
        else:
            content = "Red" if vision else "OK"
        if "api.anthropic.com" in str(request.url):
            return httpx.Response(200, json={
                "content": [{"type": "thinking", "thinking": ""},
                            {"type": "text", "text": content}]})
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content}}]})

    return lambda timeout: httpx.Client(
        transport=httpx.MockTransport(handler), timeout=timeout)


def _error_factory(calls, status, body):
    def responder(request, payload):
        return httpx.Response(status, json=body)
    return _factory(calls, responder)


# ------------------------------------------------------------ catalogs
def test_catalog_defaults_are_fast_vision_models():
    for provider, default in DEFAULTS.items():
        definition = providers.provider_def(provider)
        assert definition["default_model"] == default
        assert definition["models"][0] == default
        assert providers.default_vision_model(provider) == default
        assert definition["vision_models"][0] == default
    assert providers.provider_def("openai")["models"] == [
        "gpt-6-luna", "gpt-6.1-terra", "gpt-6.1-sol"]
    assert providers.provider_def("anthropic")["models"] == [
        "claude-haiku-5-5", "claude-sonnet-5-6"]
    assert providers.provider_def("openrouter")["models"] == [
        "openai/gpt-6-luna", "anthropic/claude-haiku-5.5",
        "google/gemini-3.5-flash-lite", "anthropic/claude-sonnet-5.6"]


@pytest.mark.parametrize("provider,stale,expected", [
    ("openai", "claude-haiku-5-5", "gpt-6-luna"),
    ("openai", "gemini-3.5-flash-lite", "gpt-6-luna"),
    ("openai", "claude-3-5-sonnet-latest", "gpt-6-luna"),   # legacy
    ("anthropic", "gpt-6-luna", "claude-haiku-5-5"),
    ("anthropic", "gpt-4o-mini", "claude-haiku-5-5"),       # legacy
    ("anthropic", "openai/gpt-6-luna", "claude-haiku-5-5"),
    ("openrouter", "gpt-6-luna", "openai/gpt-6-luna"),      # bare ID
    ("openrouter", "claude-haiku-5-5", "openai/gpt-6-luna"),
    ("openrouter", "qwen2.5-vl-3b", "openai/gpt-6-luna"),
    ("gemini", "gpt-6-luna", "gemini-3.5-flash-lite"),
])
def test_stale_cross_provider_vision_model_falls_back(provider, stale,
                                                     expected):
    assert providers.effective_vision_model(provider, stale) == expected
    assert providers.effective_chat_model(provider, stale) == \
        providers.provider_def(provider)["default_model"]


@pytest.mark.parametrize("provider,custom", [
    ("openai", "gpt-9-custom"), ("anthropic", "claude-custom-x"),
    ("openrouter", "some-vendor/custom-model"),
    ("openai", "gpt-4o-mini"),          # legacy own-provider: kept
    ("anthropic", "claude-3-5-sonnet-latest"),
])
def test_custom_and_legacy_own_model_kept(provider, custom):
    assert providers.effective_vision_model(provider, custom) == custom


# ------------------------------------------------------------ proof test
@pytest.mark.parametrize("provider", ["openai", "anthropic", "openrouter"])
def test_cloud_proof_text_and_vision(provider, monkeypatch, caplog):
    monkeypatch.setenv(ENV[provider], FAKE_KEYS[provider])
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _factory(calls))
    result = providers.test_provider(provider, "")
    assert result["ok"] is True
    assert result["text_ok"] is True and result["vision_ok"] is True
    assert result["provider"] == provider
    assert result["model"] == DEFAULTS[provider]
    assert result["key_saved"] is True and result["tested_at"]
    assert result["hint"] == ""
    assert len(calls) == 2                      # BOTH calls attempted
    assert all(c["json"]["model"] == DEFAULTS[provider] for c in calls)
    assert not _is_vision(calls[0]["json"]) and _is_vision(calls[1]["json"])
    # Current models reject sampling params; never send temperature.
    assert all("temperature" not in c["json"] for c in calls)
    if provider == "openai":
        assert calls[1]["json"]["max_completion_tokens"] == 4096
        assert "max_tokens" not in calls[1]["json"]
        assert calls[0]["headers"]["authorization"] == \
            f"Bearer {FAKE_KEYS[provider]}"
    if provider == "anthropic":
        assert calls[0]["url"] == "https://api.anthropic.com/v1/messages"
        assert calls[0]["headers"]["x-api-key"] == FAKE_KEYS[provider]
        blocks = calls[1]["json"]["messages"][0]["content"]
        assert blocks[0]["type"] == "image"
        assert blocks[0]["source"]["media_type"] == "image/jpeg"
    if provider == "openrouter":
        assert calls[0]["url"].startswith("https://openrouter.ai/")
    # Key is sent to the provider only — never in result or logs.
    assert FAKE_KEYS[provider] not in json.dumps(result)
    assert FAKE_KEYS[provider] not in caplog.text


@pytest.mark.parametrize("provider", ["openai", "anthropic", "openrouter"])
def test_cloud_proof_no_key_makes_no_calls(provider, monkeypatch):
    monkeypatch.setenv(ENV[provider], "")

    def exploding_factory(timeout):
        raise AssertionError("no key -> no network call")

    monkeypatch.setattr(providers, "CLIENT_FACTORY", exploding_factory)
    result = providers.test_provider(provider, "")
    assert result["ok"] is False and result["key_saved"] is False
    assert result["text_ok"] is False and result["vision_ok"] is False
    assert ENV[provider] in result["hint"] and "Sir" in result["hint"]


# ------------------------------------------------------------ error mapping
# (provider, status, error body, hint needle)
ERROR_CASES = [
    ("openai", 401, {"error": {"message": "Incorrect API key provided",
                               "type": "invalid_request_error",
                               "code": "invalid_api_key"}},
     "key sari illa"),
    ("openai", 429, {"error": {"message": "You exceeded your current quota",
                               "type": "insufficient_quota",
                               "code": "insufficient_quota"}},
     "credits/billing"),
    ("openai", 404, {"error": {"message": "model does not exist",
                               "type": "invalid_request_error",
                               "code": "model_not_found"}},
     "'gpt-6-luna'"),
    ("openai", 429, {"error": {"message": "Rate limit reached",
                               "type": "rate_limit_error",
                               "code": "rate_limit_exceeded"}},
     "rate limit"),
    ("anthropic", 401, {"type": "error", "error": {
        "type": "authentication_error", "message": "invalid x-api-key"}},
     "key sari illa"),
    ("anthropic", 400, {"type": "error", "error": {
        "type": "invalid_request_error",
        "message": "Your credit balance is too low to access the "
                   "Anthropic API"}},
     "credits/billing"),
    ("anthropic", 404, {"type": "error", "error": {
        "type": "not_found_error", "message": "model: claude-nope"}},
     "'claude-haiku-5-5'"),
    ("anthropic", 429, {"type": "error", "error": {
        "type": "rate_limit_error", "message": "rate limited"}},
     "rate limit"),
    ("anthropic", 529, {"type": "error", "error": {
        "type": "overloaded_error", "message": "overloaded"}},
     "side-la problem"),
    ("openrouter", 401, {"error": {"message": "User not found", "code": 401}},
     "key sari illa"),
    ("openrouter", 402, {"error": {"message": "Insufficient credits",
                                   "code": 402}},
     "credits/billing"),
    ("openrouter", 404, {"error": {
        "message": "No endpoints found for model", "code": 404}},
     "'openai/gpt-6-luna'"),
    ("openrouter", 429, {"error": {"message": "Rate limit exceeded",
                                   "code": 429,
                                   "metadata": {"error_type":
                                                "rate_limit_exceeded"}}},
     "rate limit"),
]


@pytest.mark.parametrize("provider,status,body,needle", ERROR_CASES)
def test_cloud_error_mapping(provider, status, body, needle, monkeypatch):
    monkeypatch.setenv(ENV[provider], FAKE_KEYS[provider])
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY",
                        _error_factory(calls, status, body))
    result = providers.test_provider(provider, "some-custom-model")
    assert result["ok"] is False
    assert result["text_ok"] is False and result["vision_ok"] is False
    assert result["key_saved"] is True
    assert needle in result["hint"] and "Sir" in result["hint"]
    assert FAKE_KEYS[provider] not in json.dumps(result)
    assert len(calls) == 2


def test_billing_hint_notes_subscription_is_not_api_credit(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEYS["openai"])
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _error_factory(
        calls, 429, {"error": {"message": "quota", "code":
                               "insufficient_quota",
                               "type": "insufficient_quota"}}))
    hint = providers.test_provider("openai", "")["hint"]
    assert "ChatGPT" in hint and "API billing vera" in hint


def test_offline_error_mapping(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEYS["openai"])

    def handler(request):
        raise httpx.ConnectError("connection failed", request=request)

    monkeypatch.setattr(
        providers, "CLIENT_FACTORY",
        lambda timeout: httpx.Client(
            transport=httpx.MockTransport(handler), timeout=timeout))
    result = providers.test_provider("openai", "")
    assert result["ok"] is False
    assert "Internet reach aagala" in result["hint"]
    assert FAKE_KEYS["openai"] not in json.dumps(result)


def test_structured_error_code_and_key_scrubbing(monkeypatch):
    """ProviderError carries status + machine code, and a provider
    echoing the key back in its error message cannot leak it."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEYS["openai"])
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _error_factory(
        calls, 429, {"error": {
            "message": f"quota for key {FAKE_KEYS['openai']}",
            "type": "insufficient_quota", "code": "insufficient_quota"}}))
    with pytest.raises(providers.ProviderError) as excinfo:
        providers.chat_llm("openai", "", [{"role": "user", "content": "hi"}])
    error = excinfo.value
    assert error.status_code == 429
    assert error.error_code == "insufficient_quota"
    assert error.kind == "http"
    assert FAKE_KEYS["openai"] not in str(error)


def test_openrouter_embedded_error_in_200(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEYS["openrouter"])
    calls = []

    def responder(request, payload):
        return httpx.Response(200, json={"error": {
            "message": "Insufficient credits", "code": 402,
            "metadata": {"error_type": "insufficient_credits"}}})

    monkeypatch.setattr(providers, "CLIENT_FACTORY",
                        _factory(calls, responder))
    result = providers.test_provider("openrouter", "")
    assert result["ok"] is False
    assert "credits/billing" in result["hint"]
    assert FAKE_KEYS["openrouter"] not in json.dumps(result)


# ------------------------------------------------------------ status/persist
class _StubBrain:
    def __init__(self, installed=True):
        self._installed = installed

    def any_model_installed(self):
        return self._installed


def test_providers_status_shape_and_selection(monkeypatch):
    monkeypatch.setattr(local, "manager", _StubBrain(installed=True))
    for provider, env in ENV.items():
        monkeypatch.setenv(env, FAKE_KEYS[provider])
    settings = {"provider": "anthropic", "model": "claude-sonnet-5-6",
                "operator_provider": "openai", "vision_model": "",
                "provider_last_tests": {
                    "openai": {"ok": True, "provider": "openai",
                               "model": "gpt-6-luna", "message": "ok",
                               "hint": "", "text_ok": True,
                               "vision_ok": True, "key_saved": True,
                               "tested_at": "2026-12-24T00:00:00+00:00"}},
                "gemini_last_test": None}
    status = providers.providers_status(settings)
    assert list(status) == ["ultron-brain", "gemini", "openai",
                            "anthropic", "openrouter", "nvidia"]
    for entry in status.values():
        assert set(entry) == {"key_saved", "selected_chat",
                              "selected_operator", "model",
                              "operator_model", "last_test"}
    assert status["ultron-brain"]["key_saved"] is True   # downloaded
    assert status["anthropic"]["selected_chat"] is True
    assert status["anthropic"]["selected_operator"] is False
    assert status["anthropic"]["model"] == "claude-sonnet-5-6"
    assert status["anthropic"]["operator_model"] == "claude-haiku-5-5"
    assert status["openai"]["selected_operator"] is True
    assert status["openai"]["model"] == "gpt-6-luna"
    assert status["openai"]["operator_model"] == "gpt-6-luna"
    assert status["openai"]["last_test"]["ok"] is True
    assert status["gemini"]["model"] == "gemini-3.5-flash-lite"
    assert status["gemini"]["last_test"] is None
    assert status["openrouter"]["key_saved"] is True
    for key in FAKE_KEYS.values():
        assert key not in json.dumps(status)

    monkeypatch.setattr(local, "manager", _StubBrain(installed=False))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    status = providers.providers_status(settings)
    assert status["ultron-brain"]["key_saved"] is False  # not downloaded
    assert status["openai"]["key_saved"] is False


def test_status_settings_diagnostics_and_persistence(client, monkeypatch):
    original = client.get("/api/settings").json()
    for provider, env in ENV.items():
        monkeypatch.setenv(env, FAKE_KEYS[provider])
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _factory(calls))
    try:
        saved = client.put("/api/settings", json={
            "provider": "anthropic", "model": "claude-haiku-5-5",
            "operator_provider": "openai", "vision_model": ""}).json()
        assert saved["providers_status"]["anthropic"]["selected_chat"]
        assert saved["providers_status"]["openai"]["selected_operator"]

        # Test Operator provider (OpenAI) and Chat provider (Anthropic)
        # without moving either selection.
        r = client.post("/api/settings/test-provider",
                        json={"provider": "openai"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True and body["vision_ok"] is True
        assert body["model"] == "gpt-6-luna" and body["key_saved"] is True
        r = client.post("/api/settings/test-provider",
                        json={"provider": "anthropic"})
        assert r.json()["ok"] is True
        assert r.json()["model"] == "claude-haiku-5-5"

        for payload in (client.get("/api/status").json(),
                        client.get("/api/settings").json(),
                        client.get("/api/diagnostics").json(),
                        client.get("/api/operator/status").json()):
            status = payload["providers_status"]
            assert status["openai"]["last_test"]["ok"] is True
            assert status["openai"]["last_test"]["vision_ok"] is True
            assert status["anthropic"]["last_test"]["ok"] is True
            assert status["anthropic"]["selected_chat"] is True
            assert status["openai"]["selected_operator"] is True
            for key in FAKE_KEYS.values():
                assert key not in json.dumps(payload)
        audit = client.get("/api/audit").json()
        for key in FAKE_KEYS.values():
            assert key not in json.dumps(audit)
        settings = client.get("/api/settings").json()
        assert settings["provider_last_tests"]["openai"]["ok"] is True
        assert settings["provider"] == "anthropic"
        assert settings["operator_provider"] == "openai"
    finally:
        client.put("/api/settings", json={
            "provider": original.get("provider") or "ultron-brain",
            "model": original.get("model") or "qwen2.5-vl-3b",
            "operator_provider": original.get("operator_provider") or "",
            "vision_model": original.get("vision_model") or ""})


# ------------------------------------------------------------ mixed combo
def test_chat_anthropic_operator_openai_combo(client, monkeypatch):
    """Any Chat/Operator combination: Chat really calls Anthropic,
    the Operator loop really calls OpenAI vision."""
    original = client.get("/api/settings").json()
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEYS["anthropic"])
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEYS["openai"])
    calls = []
    monkeypatch.setattr(providers, "CLIENT_FACTORY", _factory(calls))
    operator_core.set_driver(operator_core.MockDriver())
    operator_core.clear_emergency_stop()
    try:
        client.put("/api/settings", json={
            "provider": "anthropic", "model": "claude-haiku-5-5",
            "operator_provider": "openai", "vision_model": ""})

        chat = client.post("/api/chat", json={
            "message": "Explain photosynthesis in one short sentence."})
        assert chat.status_code == 200, chat.text
        assert chat.json()["provider"] == "anthropic"
        assert chat.json()["model"] == "claude-haiku-5-5"
        assert len(calls) == 1
        assert "api.anthropic.com" in calls[0]["url"]
        assert calls[0]["json"]["model"] == "claude-haiku-5-5"
        assert "temperature" not in calls[0]["json"]

        run = client.post("/api/operator/runs", json={
            "goal": "operator check the screen and finish",
            "mode": "auto", "demo": False})
        assert run.status_code == 201, run.text
        run_id = run.json()["id"]
        deadline = time.time() + 15
        body = None
        while time.time() < deadline:
            body = client.get(f"/api/operator/runs/{run_id}").json()
            if body["status"] in ("completed", "failed", "stopped"):
                break
            time.sleep(0.1)
        assert body["status"] == "completed", body
        assert body["provider"] == "openai"
        assert body["model"] == "gpt-6-luna"
        assert body["demo"] is False
        vision_calls = [c for c in calls if _is_vision(c["json"])]
        assert vision_calls and \
            "api.openai.com" in vision_calls[-1]["url"]
        assert vision_calls[-1]["json"]["model"] == "gpt-6-luna"
        # Chat selection never moved.
        assert client.get("/api/settings").json()["provider"] == "anthropic"
        for key in FAKE_KEYS.values():
            assert key not in chat.text and key not in json.dumps(body)
    finally:
        operator_core.clear_emergency_stop()
        operator_core.set_driver(None)
        client.put("/api/settings", json={
            "provider": original.get("provider") or "ultron-brain",
            "model": original.get("model") or "qwen2.5-vl-3b",
            "operator_provider": original.get("operator_provider") or "",
            "vision_model": original.get("vision_model") or ""})


def test_unknown_and_ollama_unconfigured_shapes(monkeypatch):
    result = providers.test_provider("nope", "x")
    assert result["ok"] is False and result["key_saved"] is False
    assert result["text_ok"] is False and result["vision_ok"] is False
    monkeypatch.setenv("OLLAMA_BASE_URL", "")
    result = providers.test_provider("ollama", "")
    assert result["ok"] is False and result["key_saved"] is False
    assert "Not configured" in result["message"]
    assert "OLLAMA_BASE_URL" in result["hint"]
