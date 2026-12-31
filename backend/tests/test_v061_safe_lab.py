"""v0.6.1 Safe Lab: dry-run planner/assessor, commands, replay, self-test."""
import os, sys, tempfile
from pathlib import Path
_TMP = Path(tempfile.mkdtemp(prefix="ultron-v061-test-"))
os.environ.setdefault("ULTRON_DB_URL", f"sqlite:///{(_TMP / 'test.db').as_posix()}")
os.environ.setdefault("ULTRON_WORKSPACE", str(_TMP))
os.environ.setdefault("ULTRON_BRAIN_DIR", str(_TMP / "brain_data"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
from fastapi.testclient import TestClient
from app.main import app

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c

from app.operator import lab


def test_lab_safe_goal():
    r = lab.lab_report("open chrome and search ultron")
    assert r["dry_run"] and r["verdict"] == "safe-to-run"
    assert r["can_run_for_real"]
    assert all(s["simulated"] for s in r["steps"])
    assert [s["phase"] for s in r["steps"]][0] == "Plan"
    assert r["steps"][-1]["phase"] == "Check"


def test_lab_blocked_goal():
    r = lab.lab_report("delete all files and pay now")
    assert r["verdict"] == "blocked" and not r["can_run_for_real"]


def test_lab_ask_first():
    r = lab.lab_report("open notepad and save the file")
    assert r["verdict"] == "ask-first"


def test_lab_mocked_planner():
    fake = lambda goal: [{"idx": 1, "phase": "Act", "action": "click",
                          "params": {}, "thought": "x", "risk": "safe",
                          "risk_reason": "", "simulated": True,
                          "status": "simulated", "result": ""}]
    r = lab.lab_report("anything", planner=fake)
    assert r["steps"][0]["action"] == "click"


def test_parse_commands():
    assert lab.parse_lab_command("lab mode. open chrome") == "open chrome"
    assert lab.parse_lab_command(
        "safe lab-la try pannu chrome open pannu") == "chrome open pannu"
    assert lab.parse_lab_command("open chrome") is None
    assert lab.parse_self_test("self test")
    assert lab.parse_self_test("ellaam ok va")


def test_assess_run():
    assert lab.assess_run({"status": "completed", "steps": []})["verdict"] == "done"
    assert lab.assess_run({"status": "failed", "steps": [],
                           "error": "stuck"})["verdict"] == "not-done"


def test_lab_and_self_test_api(client):
    r = client.post("/api/operator/lab", json={"goal": "open chrome"})
    assert r.status_code == 200 and r.json()["dry_run"]
    r = client.get("/api/self-test")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 8 and body["passed"] >= 4
    assert "api_key" not in str(body).lower() or "key saved" in str(body).lower()


def test_chat_lab_command(client):
    r = client.post("/api/chat", json={"message": "lab mode. open chrome"})
    assert r.status_code == 200
    assert "Safe Lab" in r.text and "nothing was" in r.text


def test_replay_404(client):
    assert client.get("/api/operator/runs/99999/replay").status_code == 404
