"""ULTRON Brain tests: catalog, download manager, runtime, provider wiring.

No real network: HTTP is mocked with httpx.MockTransport. The start/stop
test runs a tiny fake llama-server script as a real subprocess.
"""
import hashlib
import io
import json
import os
import socket
import sys
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ultron-brain-test-"))
os.environ.setdefault("ULTRON_DB_URL", f"sqlite:///{(_TMP / 'test.db').as_posix()}")
os.environ.setdefault("ULTRON_BRAIN_DIR", str(_TMP / "brain_data"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402

from app.brain import local, providers  # noqa: E402
from app.brain.local import BrainError, BrainManager  # noqa: E402


def _manager(tmp_path, transport=None, port=18081):
    return BrainManager(root=tmp_path / "brain_data", port=port,
                        transport=transport)


def _install_fake_model(mgr, entry):
    mgr.models_dir.mkdir(parents=True, exist_ok=True)
    for f in entry["files"]:
        path = mgr.models_dir / f["filename"]
        with open(path, "wb") as fh:
            fh.truncate(f["size"])  # sparse; size is what installed-check uses


def _install_fake_binary(mgr, name="llama-server"):
    bindir = mgr.engine_dir / "btest"
    bindir.mkdir(parents=True, exist_ok=True)
    binary = bindir / name
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    return binary


# ---------------------------------------------------------------- catalog
def test_catalog_integrity_and_official_urls():
    ids = [e["id"] for e in local.CATALOG]
    assert len(ids) == len(set(ids)) == 4
    default = local.catalog_entry(local.DEFAULT_MODEL_ID)
    assert default["kind"] == "vision" and default["recommended"]
    assert any(f["role"] == "mmproj" for f in default["files"])
    for entry in local.CATALOG:
        assert entry["ram_gb"] >= 4 and entry["ram_note"]
        assert local.catalog_total_size(entry) > 1_000_000_000
        for f in entry["files"]:
            assert f["url"].startswith("https://huggingface.co/")
            assert f["url"].endswith("/" + f["filename"])
            assert Path(f["filename"]).name == f["filename"]
            assert len(f["sha256"]) == 64 and f["size"] > 0
    # Verified sizes (HF API, 2026-12-24): VL total = model + mmproj.
    assert local.catalog_total_size(default) == 1929901056 + 844757728


def test_engine_asset_suffix_mapping():
    assert local.engine_asset_suffix("Windows", "AMD64") == "win-cpu-x64"
    assert local.engine_asset_suffix("Windows", "ARM64") == "win-cpu-arm64"
    assert local.engine_asset_suffix("Linux", "x86_64") == "ubuntu-x64"
    assert local.engine_asset_suffix("Linux", "aarch64") == "ubuntu-arm64"
    assert local.engine_asset_suffix("Darwin", "arm64") == "macos-arm64"
    assert local.engine_asset_suffix("Plan9", "x86_64") is None
    assert local.engine_asset_name("b13683", "win-cpu-x64") == \
        "llama-b13683-bin-win-cpu-x64.zip"
    assert local.engine_asset_name("b13683", "ubuntu-x64") == \
        "llama-b13683-bin-ubuntu-x64.tar.gz"


def test_resolve_engine_asset_from_api_and_pinned_fallback(tmp_path):
    suffix = local.engine_asset_suffix()
    asset = local.engine_asset_name("b99999", suffix)

    def ok_handler(request):
        return httpx.Response(200, json=[{"tag_name": "b99999", "assets": [
            {"name": asset, "size": 123,
             "browser_download_url": local.GITHUB_DOWNLOAD_PREFIX + f"b99999/{asset}"},
            {"name": "llama-b99999-bin-win-cuda-x64.zip", "size": 1,
             "browser_download_url": local.GITHUB_DOWNLOAD_PREFIX + "b99999/x.zip"},
        ]}])

    mgr = _manager(tmp_path, httpx.MockTransport(ok_handler))
    tag, name, url, size = mgr.resolve_engine_asset()
    assert (tag, name, size) == ("b99999", asset, 123)
    assert url.startswith(local.GITHUB_DOWNLOAD_PREFIX)

    def forbidden(request):
        return httpx.Response(403, json={"message": "rate limited"})

    mgr = _manager(tmp_path, httpx.MockTransport(forbidden))
    tag, name, url, size = mgr.resolve_engine_asset()
    assert tag == local.PINNED_ENGINE_TAG
    assert name == local.engine_asset_name(local.PINNED_ENGINE_TAG, suffix)
    assert url == local.GITHUB_DOWNLOAD_PREFIX + f"{tag}/{name}"


# ---------------------------------------------------------------- downloads
def test_download_file_resume_and_checksum(tmp_path):
    payload = b"ultron-brain-model-bytes" * 1000
    sha = hashlib.sha256(payload).hexdigest()
    seen_ranges = []

    def handler(request):
        seen_ranges.append(request.headers.get("range"))
        if request.headers.get("range"):
            start = int(request.headers["range"].split("=")[1].rstrip("-"))
            return httpx.Response(206, content=payload[start:])
        return httpx.Response(200, content=payload)

    mgr = _manager(tmp_path, httpx.MockTransport(handler))
    dest = tmp_path / "models" / "m.gguf"
    dest.parent.mkdir(parents=True)
    part = dest.with_name(dest.name + ".part")
    part.write_bytes(payload[:5000])  # earlier interrupted download
    progress = []
    mgr._download_file("https://huggingface.co/x/resolve/main/m.gguf",
                       dest, len(payload), sha, progress=progress.append)
    assert dest.read_bytes() == payload
    assert not part.exists()
    assert seen_ranges == ["bytes=5000-"]
    assert progress[0] == 5000 and progress[-1] == len(payload)


def test_download_file_rejects_bad_url_and_bad_checksum(tmp_path):
    mgr = _manager(tmp_path, httpx.MockTransport(
        lambda r: httpx.Response(200, content=b"evil")))
    with pytest.raises(BrainError, match="non-official"):
        mgr._download_file("https://example.com/m.gguf",
                           tmp_path / "m.gguf", 4, "")
    dest = tmp_path / "m.gguf"
    with pytest.raises(BrainError, match="checksum mismatch"):
        mgr._download_file("https://huggingface.co/x/resolve/main/m.gguf",
                           dest, 4, "0" * 64)
    assert not dest.exists()
    assert not dest.with_name(dest.name + ".part").exists()  # not trusted


def test_download_cancel_keeps_partial(tmp_path):
    payload = b"x" * (1024 * 1024)
    mgr = _manager(tmp_path, httpx.MockTransport(
        lambda r: httpx.Response(200, content=payload)))
    mgr._cancel.set()
    dest = tmp_path / "m.gguf"
    with pytest.raises(local._DownloadCancelled):
        mgr._download_file("https://huggingface.co/x/resolve/main/m.gguf",
                           dest, len(payload), "")
    assert dest.with_name(dest.name + ".part").exists()


def test_extract_archive_traversal_refused(tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape.txt", "nope")
    with pytest.raises(BrainError, match="unsafe path"):
        local.extract_archive(evil, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()

    good = tmp_path / "good.tar.gz"
    with tarfile.open(good, "w:gz") as tf:
        data = b"#!/bin/sh\n"
        info = tarfile.TarInfo("llama-b1/llama-server")
        info.size = len(data)
        info.mode = 0o755
        tf.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("llama-b1/libllama.so")
        link.type = tarfile.SYMTYPE
        link.linkname = "llama-server"
        tf.addfile(link)
    local.extract_archive(good, tmp_path / "out2")
    assert (tmp_path / "out2" / "llama-b1" / "llama-server").is_file()
    assert (tmp_path / "out2" / "llama-b1" / "libllama.so").is_symlink()


def test_full_download_worker_engine_plus_model(tmp_path, monkeypatch):
    model_bytes = b"tiny-gguf" * 500
    entry = {
        "id": "tiny-test", "name": "Tiny", "kind": "text",
        "recommended": False, "description": "test", "ram_gb": 4,
        "ram_note": "4 GB", "context": 2048,
        "files": [{"role": "model", "filename": "tiny.gguf",
                   "url": "https://huggingface.co/x/resolve/main/tiny.gguf",
                   "size": len(model_bytes),
                   "sha256": hashlib.sha256(model_bytes).hexdigest()}],
    }
    monkeypatch.setattr(local, "CATALOG", [entry])
    suffix = local.engine_asset_suffix()
    asset = local.engine_asset_name(local.PINNED_ENGINE_TAG, suffix)
    buf = io.BytesIO()
    if asset.endswith(".zip"):
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("llama-server.exe", b"MZ-fake")
    else:
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            data = b"#!/bin/sh\n"
            info = tarfile.TarInfo(f"{local.PINNED_ENGINE_TAG}/llama-server")
            info.size = len(data)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(data))
    archive_bytes = buf.getvalue()
    # The pinned fallback carries the real archive's byte size; align it
    # with the tiny mock archive so size verification behaves as in prod.
    monkeypatch.setitem(local.PINNED_ENGINE_SIZES, suffix, len(archive_bytes))

    def handler(request):
        url = str(request.url)
        if "api.github.com" in url:
            return httpx.Response(403, json={})  # force pinned fallback
        if asset in url:
            return httpx.Response(200, content=archive_bytes)
        if url.endswith("tiny.gguf"):
            return httpx.Response(200, content=model_bytes)
        return httpx.Response(404)

    # CI tmpfs can be smaller than the 300MB working-room margin;
    # this test is about the download worker, not disk accounting
    # (covered by test_start_download_disk_space_and_unknown_model).
    monkeypatch.setattr(local.shutil, "disk_usage",
                        lambda p: type("U", (), {"free": 10**12})())
    mgr = _manager(tmp_path, httpx.MockTransport(handler))
    mgr.start_download("tiny-test")
    deadline = time.time() + 30
    while time.time() < deadline and mgr.status()["state"] == "downloading":
        time.sleep(0.1)
    status = mgr.status()
    assert status["state"] == "ready", status
    assert status["engine"]["installed"] and status["engine"]["tag"]
    assert status["models"][0]["installed"]
    assert (mgr.models_dir / "tiny.gguf").read_bytes() == model_bytes


def test_start_download_disk_space_and_unknown_model(tmp_path, monkeypatch):
    mgr = _manager(tmp_path)
    with pytest.raises(BrainError, match="Unknown brain model"):
        mgr.start_download("nope")
    monkeypatch.setattr(local.shutil, "disk_usage",
                        lambda p: type("U", (), {"free": 1000})())
    with pytest.raises(BrainError, match="Not enough free disk space"):
        mgr.start_download(local.DEFAULT_MODEL_ID)


# ---------------------------------------------------------------- status/delete
def test_status_transitions_and_delete_safety(tmp_path):
    mgr = _manager(tmp_path)
    assert mgr.status()["state"] == "not_downloaded"
    entry = local.catalog_entry("qwen2.5-1.5b")
    _install_fake_model(mgr, entry)
    keep = mgr.models_dir / "keep-me.txt"
    keep.write_text("mine")
    status = mgr.status()
    assert status["state"] == "ready"
    model = next(m for m in status["models"] if m["id"] == entry["id"])
    assert model["installed"] and model["size_bytes"] == entry["files"][0]["size"]
    result = mgr.delete_model(entry["id"])
    assert result["files_removed"] == 1
    assert keep.read_text() == "mine"  # only catalog files are touched
    assert mgr.status()["state"] == "not_downloaded"
    with pytest.raises(BrainError, match="Unknown brain model"):
        mgr.delete_model("../../etc/passwd")


# ---------------------------------------------------------------- runtime
def test_build_command_vision_and_unified_binary(tmp_path):
    mgr = _manager(tmp_path, port=18082)
    _install_fake_binary(mgr, "llama-server")
    cmd = mgr.build_command("qwen2.5-vl-3b")
    assert cmd[0].endswith("llama-server")
    assert "--mmproj" in cmd and "mmproj-Qwen2.5-VL-3B" in cmd[cmd.index("--mmproj") + 1]
    assert cmd[cmd.index("--host") + 1] == "127.0.0.1"
    assert cmd[cmd.index("--port") + 1] == "18082"
    assert cmd[cmd.index("--alias") + 1] == "qwen2.5-vl-3b"
    assert "-c" in cmd and "--jinja" in cmd
    assert cmd[cmd.index("--cors-origins") + 1] == \
        "http://127.0.0.1:5173,http://localhost:5173"
    text_cmd = mgr.build_command("qwen2.5-1.5b")
    assert "--mmproj" not in text_cmd

    mgr2 = _manager(tmp_path / "two", port=18083)
    _install_fake_binary(mgr2, "llama")  # unified binary needs `serve`
    cmd2 = mgr2.build_command("qwen2.5-1.5b")
    assert cmd2[0].endswith("llama") and cmd2[1] == "serve"


def test_start_validation_and_port_busy(tmp_path):
    mgr = _manager(tmp_path, port=18084)
    with pytest.raises(BrainError, match="not downloaded yet"):
        mgr.start("qwen2.5-1.5b")
    entry = local.catalog_entry("qwen2.5-1.5b")
    _install_fake_model(mgr, entry)
    with pytest.raises(BrainError, match="engine is not downloaded"):
        mgr.start("qwen2.5-1.5b")
    _install_fake_binary(mgr)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 18084))
        sock.listen(1)
        with pytest.raises(BrainError, match="Port 18084 is already used"):
            mgr.start("qwen2.5-1.5b")
    assert mgr.stop()["state"] in ("ready", "stopped")  # stop is idempotent


FAKE_SERVER = '''#!/usr/bin/env python3
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = b'{"status":"ok"}'
        self.send_response(200); self.send_header("Content-Type","application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(data)
        reply = "I see an image." if "image_url" in text else "Hello from fake brain."
        body = json.dumps({"choices":[{"message":{"content":reply}}]}).encode()
        self.send_response(200); self.send_header("Content-Type","application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
HTTPServer(("127.0.0.1", port), H).serve_forever()
'''


@pytest.mark.skipif(sys.platform == "win32", reason="fake server is a shell script")
def test_start_stop_real_subprocess_and_provider_calls(tmp_path, monkeypatch):
    mgr = _manager(tmp_path, port=18085)
    entry = local.catalog_entry("qwen2.5-vl-3b")
    _install_fake_model(mgr, entry)
    binary = _install_fake_binary(mgr)
    binary.write_text(FAKE_SERVER)
    binary.chmod(0o755)
    monkeypatch.setattr(local, "manager", mgr)
    try:
        status = mgr.start("qwen2.5-vl-3b")
        assert status["state"] in ("starting", "running")
        deadline = time.time() + 20
        while time.time() < deadline and not mgr.is_running():
            time.sleep(0.2)
        assert mgr.is_running(), mgr.status()
        assert mgr.status()["state"] == "running"
        assert providers.is_configured("ultron-brain") is True
        reply = providers.chat_llm("ultron-brain", "qwen2.5-vl-3b",
                                   [{"role": "user", "content": "hi"}])
        assert reply == "Hello from fake brain."
        seen = providers.vision_chat("ultron-brain", "qwen2.5-vl-3b",
                                     "what do you see?", "QUJD", "jpeg")
        assert seen == "I see an image."
        assert providers.test_provider("ultron-brain", "qwen2.5-vl-3b")["ok"]
    finally:
        mgr.stop()
    assert not mgr.is_running()
    assert mgr.status()["state"] == "stopped"


# ---------------------------------------------------------------- provider shaping
class _StubManager:
    def __init__(self, running=None, installed=False):
        self._running = running
        self._installed = installed
        self.base_url = "http://127.0.0.1:8081"

    def running_model(self):
        return self._running

    def any_model_installed(self):
        return self._installed


def test_provider_brain_chat_payload(monkeypatch):
    monkeypatch.setattr(local, "manager", _StubManager("qwen2.5-vl-3b", True))
    captured = {}
    monkeypatch.setattr(providers, "_brain_post",
                        lambda payload, timeout: captured.update(payload) or "ok-reply")
    out = providers.chat_llm("ultron-brain", "qwen2.5-vl-3b",
                             [{"role": "user", "content": "hello"}])
    assert out == "ok-reply"
    assert captured["model"] == "qwen2.5-vl-3b" and captured["stream"] is False
    assert captured["messages"][0]["role"] == "system"
    assert captured["messages"][1] == {"role": "user", "content": "hello"}


def test_provider_brain_vision_payload_and_text_only_guard(monkeypatch):
    monkeypatch.setattr(local, "manager", _StubManager("qwen2.5-vl-3b", True))
    captured = {}
    monkeypatch.setattr(providers, "_brain_post",
                        lambda payload, timeout: captured.update(payload) or "plan")
    out = providers.vision_chat("ultron-brain", "qwen2.5-vl-3b",
                                "look at screen", "QUJD", "png")
    assert out == "plan"
    content = captured["messages"][1]["content"]
    assert content[0] == {"type": "text", "text": "look at screen"}
    assert content[1]["image_url"]["url"] == "data:image/png;base64,QUJD"
    assert captured["temperature"] == 0

    monkeypatch.setattr(local, "manager", _StubManager("qwen2.5-1.5b", True))
    with pytest.raises(providers.ProviderError, match="text only"):
        providers.vision_chat("ultron-brain", "qwen2.5-1.5b", "look", "QUJD")
    # Even when Settings' vision model defaults to the VL model, the clear
    # text-only message wins over a confusing model-mismatch error.
    with pytest.raises(providers.ProviderError, match="text only"):
        providers.vision_chat("ultron-brain", "qwen2.5-vl-3b", "look", "QUJD")


def test_provider_brain_clear_errors(monkeypatch):
    monkeypatch.setattr(local, "manager", _StubManager(None, False))
    assert providers.is_configured("ultron-brain") is False
    with pytest.raises(providers.ProviderError, match="not downloaded yet"):
        providers.chat_llm("ultron-brain", "qwen2.5-vl-3b",
                           [{"role": "user", "content": "hi"}])
    monkeypatch.setattr(local, "manager", _StubManager(None, True))
    assert providers.is_configured("ultron-brain") is True
    with pytest.raises(providers.ProviderError, match="not started"):
        providers.chat_llm("ultron-brain", "qwen2.5-vl-3b",
                           [{"role": "user", "content": "hi"}])
    monkeypatch.setattr(local, "manager", _StubManager("qwen2.5-1.5b", True))
    with pytest.raises(providers.ProviderError, match="Settings selects"):
        providers.chat_llm("ultron-brain", "qwen2.5-vl-3b",
                           [{"role": "user", "content": "hi"}])
    result = providers.test_provider("ultron-brain", "qwen2.5-1.5b")
    assert result["ok"] and "text only" in result["message"]


def test_brain_is_first_provider_with_vision_default():
    first = providers.list_providers()[0]
    assert first["id"] == "ultron-brain"
    assert first["default_model"] == "qwen2.5-vl-3b"
    assert first["default_vision_model"] == "qwen2.5-vl-3b"
    assert providers.default_vision_model("ultron-brain") == "qwen2.5-vl-3b"
    # Existing providers still present and unchanged in shape.
    ids = {p["id"] for p in providers.list_providers()}
    assert {"openai", "openrouter", "gemini", "anthropic", "ollama"} <= ids


# ---------------------------------------------------------------- API routes
def test_brain_api_routes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    mgr = _manager(tmp_path, port=18086)
    monkeypatch.setattr(local, "manager", mgr)
    with TestClient(app) as client:
        status = client.get("/api/brain/status").json()
        assert status["state"] == "not_downloaded"
        assert len(status["models"]) == 4
        assert status["models"][0]["recommended"] is True
        assert client.post("/api/brain/download",
                           json={"model_id": "nope"}).status_code == 400
        r = client.post("/api/brain/use", json={"model_id": "qwen2.5-vl-3b"})
        assert r.status_code == 400 and "not downloaded" in r.json()["detail"]
        r = client.post("/api/brain/start", json={"model_id": "qwen2.5-vl-3b"})
        assert r.status_code == 400 and "not downloaded" in r.json()["detail"]
        assert client.post("/api/brain/download/cancel",
                           json={}).status_code == 400
        assert client.delete("/api/brain/models/nope").status_code == 400
        # Installed model can be selected for Chat + Operator.
        _install_fake_model(mgr, local.catalog_entry("qwen2.5-vl-3b"))
        r = client.post("/api/brain/use", json={"model_id": "qwen2.5-vl-3b"})
        assert r.status_code == 200
        settings = r.json()["settings"]
        assert settings["provider"] == "ultron-brain"
        assert settings["model"] == "qwen2.5-vl-3b"
        assert settings["vision_model"] == "qwen2.5-vl-3b"
        r = client.delete("/api/brain/models/qwen2.5-vl-3b")
        assert r.status_code == 200 and r.json()["files_removed"] == 2
        assert client.get("/api/status").json()["brain"]["state"] == \
            "not_downloaded"


def test_http_client_survives_bracketed_no_proxy(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1]")
    monkeypatch.setenv("no_proxy", "localhost,[::1]")
    client = local._http_client(5)  # must not raise InvalidURL
    client.close()
    # Original env restored untouched.
    assert os.environ["NO_PROXY"] == "localhost,127.0.0.1,[::1]"
