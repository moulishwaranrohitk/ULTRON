"""API tests. Uses a temp DB + temp workspace; no network, no API keys."""
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ultron-test-"))
_WORKSPACE = _TMP / "workspace"
_WORKSPACE.mkdir(parents=True)
(_WORKSPACE / "README.md").write_text("# Test workspace\nULTRON test project readme.\n")
(_WORKSPACE / "notes.txt").write_text("hello ultron notes\n")

os.environ["ULTRON_DB_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["ULTRON_WORKSPACE"] = str(_WORKSPACE)
os.environ["ULTRON_BRAIN_DIR"] = str(_TMP / "brain_data")  # isolate from real downloads
for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
           "ANTHROPIC_API_KEY", "OLLAMA_BASE_URL"):
    os.environ[_k] = ""

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["version"] and r.json()["time"]


def test_status_no_key_mode(client):
    body = client.get("/api/status").json()
    assert body["backend"] == "ok" and body["database"] == "ok"
    assert body["provider_configured"] is False
    assert body["mode"] == "local-demo"
    assert body["agents"] == 7
    assert body["workspace_root"] == str(_WORKSPACE)


def test_providers_unconfigured(client):
    providers = client.get("/api/providers").json()
    assert {p["id"] for p in providers} == {"ultron-brain", "openai", "openrouter", "gemini", "anthropic", "nvidia", "ollama"}
    assert all(p["configured"] is False and p["models"] and p["default_model"] for p in providers)


def test_chat_demo_time_help_remember_recall(client):
    r = client.post("/api/chat", json={"message": "what time is it"}).json()
    assert r["mode"] == "assistant-action" and "time" in r["reply"].lower()  # v0.6.0 instant command
    conv = r["conversation_id"]

    r = client.post("/api/chat", json={"message": "help", "conversation_id": conv}).json()
    assert "local-demo" in r["reply"]

    r = client.post("/api/chat",
                    json={"message": "remember my favourite colour is blue",
                          "conversation_id": conv}).json()
    assert "blue" in r["reply"]

    r = client.post("/api/chat",
                    json={"message": "what do you remember", "conversation_id": conv}).json()
    assert "blue" in r["reply"]


def test_chat_stream(client):
    r = client.post("/api/chat/stream", json={"message": "hello"})
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    assert '"delta"' in r.text and '"done": true' in r.text


def test_conversations(client):
    convs = client.get("/api/conversations").json()
    assert convs and convs[0]["message_count"] >= 1
    detail = client.get(f"/api/conversations/{convs[0]['id']}").json()
    assert detail["messages"]
    assert client.delete(f"/api/conversations/{convs[0]['id']}").status_code == 200
    assert client.get(f"/api/conversations/{convs[0]['id']}").status_code == 404


def test_memory_crud(client):
    m = client.post("/api/memories", json={"key": "city", "value": "Chennai"}).json()
    assert m["id"] and m["key"] == "city"
    m2 = client.put(f"/api/memories/{m['id']}", json={"key": "city", "value": "Madurai"}).json()
    assert m2["value"] == "Madurai"
    assert any(x["id"] == m["id"] for x in client.get("/api/memories").json())
    assert client.delete(f"/api/memories/{m['id']}").status_code == 200
    assert client.delete(f"/api/memories/{m['id']}").status_code == 404


def test_settings_get_put_and_test_provider(client):
    s = client.get("/api/settings").json()
    assert s["provider"] and s["model"] and s["workspace_root"]
    s = client.put("/api/settings", json={"provider": "ollama", "model": "llama3.1"}).json()
    assert s["provider"] == "ollama" and s["model"] == "llama3.1"
    result = client.post("/api/settings/test-provider").json()
    assert result["ok"] is False and "Not configured" in result["message"]
    assert client.put("/api/settings", json={"provider": "nope"}).status_code == 400
    client.put("/api/settings", json={"provider": "openai", "model": "gpt-4o-mini"})


def test_project_crud_and_outside_rejection(client):
    p = client.post("/api/projects", json={"name": "Demo", "path": "demo-proj",
                                           "description": "test"})
    assert p.status_code == 200, p.text
    pid = p.json()["id"]
    (_WORKSPACE / "demo-proj" / "README.md").write_text("# Demo\nThis demo project tests ULTRON.\n")
    files = client.get(f"/api/projects/{pid}/files").json()["files"]
    assert any(f["path"] == "README.md" for f in files)
    ask = client.post(f"/api/projects/{pid}/ask",
                      json={"question": "what does this demo project test?"}).json()
    assert ask["mode"] == "local-demo" and "README.md" in ask["files_used"]
    assert client.post("/api/projects",
                       json={"name": "Escape", "path": "../outside"}).status_code == 400
    assert client.post("/api/projects",
                       json={"name": "Escape2", "path": "/tmp"}).status_code == 400
    assert client.get(f"/api/projects/{pid}").json()["name"] == "Demo"
    assert client.delete(f"/api/projects/{pid}").status_code == 200


def test_files_and_traversal(client):
    body = client.get("/api/files", params={"path": "."}).json()
    assert any(e["name"] == "README.md" for e in body["entries"])
    read = client.get("/api/files/read", params={"path": "notes.txt"}).json()
    assert "hello ultron" in read["content"] and read["truncated"] is False
    hits = client.get("/api/files/search", params={"q": "ultron"}).json()["results"]
    assert hits
    assert client.get("/api/files", params={"path": "../"}).status_code == 403
    assert client.get("/api/files/read",
                      params={"path": "../../etc/passwd"}).status_code == 403
    assert client.get("/api/files/read", params={"path": "/etc/passwd"}).status_code == 403


def test_agents_list_and_run(client):
    agents = client.get("/api/agents").json()
    assert [a["id"] for a in agents] == ["research", "coding", "browser", "file",
                                         "computer", "automation", "general"]
    computer = next(a for a in agents if a["id"] == "computer")
    assert "limited" in computer["status"] and "no mouse/keyboard" in computer["status"]
    task = client.post("/api/agents/file/run", json={"input": "list files", "path": "."}).json()
    assert task["status"] == "Completed" and "README.md" in task["result"]
    assert client.post("/api/agents/nope/run", json={"input": "x"}).status_code == 404


def test_task_lifecycle_completes(client):
    task = client.post("/api/tasks", json={"title": "check status", "agent": "general"}).json()
    assert task["status"] == "Completed"
    assert task["progress"] == 100
    assert len(task["steps"]) == 3
    assert task["steps"][-1]["name"] == "Verify result"
    assert task["steps"][-1]["status"] == "completed"
    assert client.get(f"/api/tasks/{task['id']}").json()["id"] == task["id"]
    assert any(t["id"] == task["id"] for t in client.get("/api/tasks").json())


def test_destructive_task_waits_then_reject_and_cancel(client):
    task = client.post("/api/tasks", json={"title": "delete the file notes.txt"}).json()
    assert task["status"] == "Waiting for approval"
    assert (_WORKSPACE / "notes.txt").exists()  # not executed
    rejected = client.post(f"/api/tasks/{task['id']}/reject").json()
    assert rejected["status"] == "Cancelled"
    assert (_WORKSPACE / "notes.txt").exists()

    task2 = client.post("/api/tasks", json={"title": "buy a laptop"}).json()
    assert task2["status"] == "Waiting for approval"
    cancelled = client.post(f"/api/tasks/{task2['id']}/cancel").json()
    assert cancelled["status"] == "Cancelled"

    task3 = client.post("/api/tasks", json={"title": "purchase a domain"}).json()
    approved = client.post(f"/api/tasks/{task3['id']}/approve").json()
    assert approved["status"] == "Completed"
    assert "no concrete safe action" in approved["result"].lower() or \
        "could not parse" in approved["result"].lower()


def test_automation_crud_and_run(client):
    a = client.post("/api/automations",
                    json={"name": "Morning note", "schedule_minutes": 60,
                          "action_type": "memory_note", "payload": "good morning"}).json()
    assert a["enabled"] is True and a["next_run_at"] and a["run_count"] == 0
    ran = client.post(f"/api/automations/{a['id']}/run").json()
    assert ran["run_count"] == 1 and ran["last_run_at"]
    assert any(m["key"] == "automation:Morning note" for m in client.get("/api/memories").json())
    updated = client.put(f"/api/automations/{a['id']}", json={"enabled": False}).json()
    assert updated["enabled"] is False
    assert client.post("/api/automations",
                       json={"name": "Bad", "schedule_minutes": 0,
                             "action_type": "task"}).status_code == 422
    assert client.delete(f"/api/automations/{a['id']}").status_code == 200


def test_research_and_browser_invalid_url(client):
    r = client.post("/api/research", json={"url": "not-a-url"}).json()
    assert r["error"] and r["sources"] == []
    r = client.post("/api/research", json={}).json()
    assert r["error"]
    assert client.post("/api/browser/fetch",
                       json={"url": "ftp://example.com"}).status_code == 400
    assert client.post("/api/browser/fetch", json={"url": "hello"}).status_code == 400


def test_computer_status_and_audit_and_ws(client):
    body = client.get("/api/computer/status").json()
    assert body["mouse_keyboard"] is False
    assert isinstance(body["screenshot_supported"], bool)
    assert client.get("/api/computer/screenshot").status_code in (200, 501)
    audit = client.get("/api/audit").json()
    assert audit and audit[0]["action"]
    with client.websocket_connect("/ws/tasks") as ws:
        assert ws.receive_json()["type"] == "hello"
        ws.send_text('{"type": "ping"}')
        assert ws.receive_json()["type"] == "pong"
