"""Desktop pet logic tests: headless, no Tk window, mocked HTTP."""
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PET_PATH = Path(__file__).resolve().parent.parent.parent / "pet" / "ultron_pet.py"
_spec = importlib.util.spec_from_file_location("ultron_pet", PET_PATH)
pet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pet)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


def fake_opener(routes, calls=None):
    def opener(req, timeout=None):
        path = req.full_url.replace(pet.API_BASE, "")
        if calls is not None:
            calls.append((req.get_method(), path,
                          json.loads(req.data) if req.data else None))
        if path not in routes:
            raise OSError(f"no route {path}")
        return FakeResponse(json.dumps(routes[path]).encode())
    return opener


def test_state_mapping():
    assert pet.map_state(False) == "offline"
    assert pet.map_state(False, thinking=True) == "thinking"
    assert pet.map_state(True, "running") == "idle"
    assert pet.map_state(True, "stopped") == "brain_stopped"
    assert pet.map_state(True, "not_downloaded") == "brain_stopped"
    assert pet.map_state(True, "starting") == "idle"
    assert pet.map_state(True, "running", operator_active=True) == "working"
    assert pet.map_state(True, "running", speaking=True) == "speaking"
    assert set(pet.STATE_STYLE) == {"offline", "brain_stopped", "idle",
                                    "thinking", "speaking", "working"}


def test_click_vs_drag_and_bubble_time():
    assert pet.is_click(0, 0) and pet.is_click(4, 4)
    assert not pet.is_click(30, 0) and not pet.is_click(0, -20)
    assert 6 <= pet.bubble_seconds("hi") <= 25
    assert pet.bubble_seconds("x" * 5000) == 25


def test_snapshot_and_chat_with_mock_http():
    calls = []
    opener = fake_opener({
        "/api/health": {"status": "ok", "version": "0.6.0"},
        "/api/brain/status": {"state": "running", "models": []},
        "/api/operator/status": {"active_run_id": 7},
        "/api/chat": {"reply": "Opening Google Chrome for you."},
    }, calls)
    snap = pet.fetch_snapshot(opener=opener)
    assert snap["health_ok"] and snap["brain_state"] == "running"
    assert snap["operator_active"] is True and snap["version"] == "0.6.0"
    reply = pet.send_chat("open chrome", opener=opener)
    assert "Opening Google Chrome" in reply
    assert calls[-1] == ("POST", "/api/chat", {"message": "open chrome"})


def test_snapshot_offline_never_raises():
    def dead(req, timeout=None):
        raise OSError("connection refused")
    snap = pet.fetch_snapshot(opener=dead)
    assert snap["health_ok"] is False
    try:
        pet.send_chat("open chrome", opener=dead)
        raise AssertionError("expected ConnectionError")
    except ConnectionError as e:
        assert "Backend offline" in str(e)


def test_brain_toggle_start_stop_and_not_downloaded():
    calls = []
    opener = fake_opener({"/api/brain/start": {"state": "starting"},
                          "/api/brain/stop": {"state": "stopped"}}, calls)
    snap = {"brain": {"state": "stopped", "models": [
        {"id": "qwen2.5-vl-3b", "name": "Qwen2.5-VL 3B",
         "installed": True, "recommended": True}]}}
    assert "Brain starting" in pet.brain_toggle(snap, opener=opener)
    assert calls[-1][1] == "/api/brain/start"
    assert calls[-1][2] == {"model_id": "qwen2.5-vl-3b"}

    snap = {"brain": {"state": "running", "models": []}}
    assert "Brain stopping" in pet.brain_toggle(snap, opener=opener)
    assert calls[-1][1] == "/api/brain/stop"

    snap = {"brain": {"state": "not_downloaded", "models": [
        {"id": "qwen2.5-vl-3b", "installed": False, "recommended": True}]}}
    assert "No brain model downloaded" in pet.brain_toggle(snap, opener=opener)


def test_asset_transparent_corners_opaque_centre():
    from PIL import Image
    assert pet.ASSET_PATH.exists()
    assert pet.ASSET_PATH.stat().st_size < 1_500_000
    img = Image.open(pet.ASSET_PATH)
    assert img.mode == "RGBA"
    corners = [img.getpixel(p)[3] for p in
               [(0, 0), (img.width - 1, 0), (0, img.height - 1),
                (img.width - 1, img.height - 1)]]
    assert all(c <= 16 for c in corners), corners
    assert img.getpixel((img.width // 2, img.height // 3))[3] >= 200
    assert pet.self_check() == []


def test_flatten_on_key_makes_transparent_exact_key():
    from PIL import Image
    img = Image.new("RGBA", (4, 1))
    img.putdata([(0, 0, 0, 0), (200, 30, 30, 255),
                 (30, 30, 30, 30), (90, 90, 90, 200)])
    flat = pet.flatten_on_key(img)
    assert flat.mode == "RGB"
    assert flat.getpixel((0, 0)) == (255, 0, 255)   # transparent -> key
    assert flat.getpixel((2, 0)) == (255, 0, 255)   # faint -> key
    assert flat.getpixel((1, 0)) == (200, 30, 30)   # opaque preserved
    assert flat.getpixel((3, 0)) != (255, 0, 255)   # mostly opaque kept


def test_single_instance_pid_file(tmp_path):
    pid_file = tmp_path / "pet.pid"
    assert pet.acquire_single_instance(pid_file) is True
    assert int(pid_file.read_text()) == os.getpid()
    # a live other pid blocks a second pet
    pid_file.write_text(str(os.getppid()))
    if pet.pid_alive(os.getppid()):
        assert pet.acquire_single_instance(pid_file) is False
    # stale pid is replaced
    pid_file.write_text("99999999")
    assert pet.acquire_single_instance(pid_file) is True
    pet.release_single_instance(pid_file)
    assert not pid_file.exists()
