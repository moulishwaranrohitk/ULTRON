"""ULTRON v0.6.0 Opensky Bridge tests: release parse, checksum
pass/fail, detection, confirm gates, install gate, switch API.
No network, no real installer: httpx MockTransport + fake launchers.
"""
import hashlib
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ultron-opensky-test-"))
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

from app.api import opensky_routes  # noqa: E402
from app.main import app  # noqa: E402
from app.opensky import manager as mgr_mod  # noqa: E402
from app.opensky.manager import (OpenskyError, OpenskyManager,  # noqa: E402
                                 detect_installed, is_running,
                                 parse_checksums, parse_release,
                                 validate_release_url)

INSTALLER = b"fake-opensky-installer-bytes"
SHA = hashlib.sha256(INSTALLER).hexdigest()
ASSET = "Opensky-0.9.13-win-x64-Setup.exe"
ASSET_URL = ("https://github.com/saadkamal/opensky/releases/download/"
             f"v0.9.13/{ASSET}")
SUMS_URL = ("https://github.com/saadkamal/opensky/releases/download/"
            "v0.9.13/SHA256SUMS")


def _payload(digest=True):
    asset = {"name": ASSET, "size": len(INSTALLER),
             "browser_download_url": ASSET_URL}
    if digest:
        asset["digest"] = f"sha256:{SHA}"
    return {"tag_name": "v0.9.13",
            "published_at": "2026-12-24T00:00:00Z",
            "assets": [asset,
                       {"name": "SHA256SUMS", "size": 90,
                        "browser_download_url": SUMS_URL},
                       {"name": "Opensky-0.9.13-win-x64.zip",
                        "size": 230803980,
                        "browser_download_url": ASSET_URL + ".zip"}]}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- parse
def test_parse_release_picks_setup_exe_and_digest():
    release = parse_release(_payload())
    assert release["version"] == "0.9.13"
    assert release["asset_name"] == ASSET
    assert release["sha256"] == SHA
    assert release["checksums_url"] == SUMS_URL
    assert release["published_at"] == "2026-12-24T00:00:00Z"


def test_parse_release_rejects_foreign_url_and_missing_asset():
    payload = _payload()
    payload["assets"][0]["browser_download_url"] = \
        "https://evil.example.com/Opensky-Setup.exe"
    with pytest.raises(OpenskyError):
        parse_release(payload)
    with pytest.raises(OpenskyError):
        parse_release({"tag_name": "v1", "assets": []})
    assert validate_release_url(ASSET_URL)
    assert not validate_release_url(
        "https://github.com/other/repo/releases/download/v1/x.exe")
    assert not validate_release_url(
        "http://github.com/saadkamal/opensky/releases/download/v1/x.exe")


def test_parse_checksums_fallback():
    text = f"{'a' * 64}  other.zip\n{SHA} *{ASSET}\n"
    assert parse_checksums(text, ASSET) == SHA
    assert parse_checksums(text, "missing.exe") is None


def test_check_release_fills_sha_from_sha256sums(tmp_path):
    def handler(request):
        if "api.github.com" in str(request.url):
            return httpx.Response(200, json=_payload(digest=False))
        return httpx.Response(200, text=f"{SHA}  {ASSET}\n")

    manager = OpenskyManager(
        download_dir=tmp_path,
        client_factory=lambda timeout: httpx.Client(
            transport=httpx.MockTransport(handler),
            follow_redirects=True))
    release = manager.check_release()
    assert release["sha256"] == SHA


# ---------------------------------------------------------------- detection
def test_detect_installed_windows_paths():
    env = {"LOCALAPPDATA": r"C:\Users\Sir\AppData\Local",
           "ProgramFiles": r"C:\Program Files",
           "ProgramFiles(x86)": r"C:\Program Files (x86)",
           "APPDATA": r"C:\Users\Sir\AppData\Roaming"}
    per_user = mgr_mod.candidate_exe_paths(env)[0]
    assert per_user.endswith(r"Programs\Opensky\Opensky.exe") \
        or per_user.endswith("Programs/Opensky/Opensky.exe")
    found = detect_installed(env=env,
                             exists=lambda p: p == per_user,
                             which=lambda name: None)
    assert found == {"installed": True, "exe_path": per_user,
                     "shortcut_path": None}
    shortcut = mgr_mod.start_menu_shortcuts(env)[0]
    found = detect_installed(env=env,
                             exists=lambda p: p == shortcut,
                             which=lambda name: None)
    assert found["installed"] and found["shortcut_path"] == shortcut
    found = detect_installed(env=env, exists=lambda p: False,
                             which=lambda name: None)
    assert found["installed"] is False


def test_is_running_injectable():
    assert is_running(runner=lambda argv: (0, "Opensky.exe 1234"),
                      system="windows")
    assert not is_running(
        runner=lambda argv: (0, "INFO: No tasks are running"),
        system="windows")
    assert is_running(runner=lambda argv: (0, "4242"), system="linux")
    assert not is_running(runner=lambda argv: (1, ""), system="linux")


# ---------------------------------------------------------------- download
def _manager(tmp_path, body=INSTALLER, launcher=None):
    def handler(request):
        if "api.github.com" in str(request.url):
            return httpx.Response(200, json=_payload())
        return httpx.Response(200, content=body)

    return OpenskyManager(
        download_dir=tmp_path,
        client_factory=lambda timeout: httpx.Client(
            transport=httpx.MockTransport(handler),
            follow_redirects=True),
        launcher=launcher)


def test_download_confirm_gate_and_verified_ready(tmp_path):
    manager = _manager(tmp_path)
    with pytest.raises(OpenskyError) as exc:
        manager.start_download(confirm=False)
    assert exc.value.code == "confirm_required"
    manager.start_download(confirm=True)
    manager._thread.join(timeout=10)
    status = manager.status()
    assert status["download"]["state"] == "ready"
    assert status["download"]["verified"] is True
    assert status["download"]["progress_bytes"] == len(INSTALLER)
    assert (tmp_path / ASSET).read_bytes() == INSTALLER
    assert status["license"] == "MIT"
    assert status["author"] == "Saad Kamal"


def test_download_checksum_mismatch_deletes_and_refuses(tmp_path):
    manager = _manager(tmp_path, body=b"tampered-bytes")
    manager.start_download(confirm=True)
    manager._thread.join(timeout=10)
    status = manager.status()
    assert status["download"]["state"] == "error"
    assert status["download"]["verified"] is False
    assert "checksum mismatch" in status["download"]["error"]
    assert not (tmp_path / ASSET).exists()
    assert not (tmp_path / (ASSET + ".part")).exists()
    with pytest.raises(OpenskyError):
        manager.install(confirm=True)


def test_install_gate_requires_verified_and_confirm(tmp_path):
    launched = []

    class FakeProc:
        pid = 99

        def poll(self):
            return None

    manager = _manager(
        tmp_path,
        launcher=lambda argv: launched.append(argv) or FakeProc())
    with pytest.raises(OpenskyError):
        manager.install(confirm=True)  # nothing downloaded yet
    manager.start_download(confirm=True)
    manager._thread.join(timeout=10)
    with pytest.raises(OpenskyError):
        manager.install(confirm=False)
    result = manager.install(confirm=True)
    assert result["ok"] and launched[0][0].endswith(ASSET)


def test_open_not_installed_and_running_focus(tmp_path):
    manager = OpenskyManager(
        download_dir=tmp_path,
        detector=lambda: {"installed": False, "exe_path": None,
                          "shortcut_path": None})
    with pytest.raises(OpenskyError) as exc:
        manager.open_opensky()
    assert exc.value.code == "not_installed"

    focused = []
    manager = OpenskyManager(
        download_dir=tmp_path,
        detector=lambda: {"installed": True,
                          "exe_path": "/x/Opensky.exe",
                          "shortcut_path": None},
        runner=lambda argv: (0, "Opensky.exe"),
        focuser=lambda title: focused.append(title) or True)
    result = manager.open_opensky()
    assert result["already_running"] is True
    assert focused == ["Opensky"]


# ---------------------------------------------------------------- API
def test_opensky_api_status_and_confirm_gates(client):
    status = client.get("/api/opensky/status").json()
    for key in ("installed", "running", "version", "exe_path",
                "active_engine", "download", "release", "repo_url",
                "license", "author"):
        assert key in status
    assert status["license"] == "MIT"
    assert status["download"]["state"] in (
        "idle", "downloading", "verifying", "ready", "error",
        "cancelled")
    assert client.post("/api/opensky/download",
                       json={}).status_code == 400
    assert client.post("/api/opensky/download",
                       json={"confirm": False}).status_code == 400
    assert client.post("/api/opensky/install",
                       json={}).status_code == 400
    assert client.post("/api/opensky/switch",
                       json={"engine": "banana"}).status_code == 400


def test_opensky_api_switch_sets_engine_and_never_kills(
        client, monkeypatch):
    calls = []
    monkeypatch.setattr(opensky_routes.manager, "open_opensky",
                        lambda: calls.append("open") or {"ok": True})
    monkeypatch.setattr(opensky_routes.manager, "focus_ultron",
                        lambda: calls.append("focus_ultron") or True)
    r = client.post("/api/opensky/switch",
                    json={"engine": "opensky"}).json()
    assert r["active_engine"] == "opensky"
    assert "Ctrl+Space" in r["reply"]
    assert client.get("/api/status").json()["active_engine"] == "opensky"
    assert client.get(
        "/api/operator/status").json()["active_engine"] == "opensky"
    r = client.post("/api/opensky/switch",
                    json={"engine": "ultron"}).json()
    assert r["active_engine"] == "ultron"
    assert "stays open" in r["reply"]
    assert calls == ["open", "focus_ultron"]  # no kill anywhere


def test_opensky_api_open_not_installed_honest_404(client, monkeypatch):
    def _raise():
        raise OpenskyError("Opensky is not installed yet, Sir.",
                           code="not_installed")

    monkeypatch.setattr(opensky_routes.manager, "open_opensky", _raise)
    r = client.post("/api/opensky/open")
    assert r.status_code == 404
    assert "not installed" in r.json()["detail"]
    # Switch to opensky also refuses and sets nothing.
    client.post("/api/opensky/switch", json={"engine": "ultron"})
    r = client.post("/api/opensky/switch", json={"engine": "opensky"})
    assert r.status_code == 404
    assert client.get("/api/status").json()["active_engine"] == "ultron"
