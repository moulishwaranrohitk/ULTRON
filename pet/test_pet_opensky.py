"""Standalone pet v0.6.0 tests: Opensky (Skydive Mode) bridge,
Ctrl+Alt+Space global hotkey, due-reminder announce-once.

No Tk window, no Windows, no backend: HTTP openers and the Win32
user32 layer are faked (ctypes structures are real, so the hotkey
message loop runs exactly as on Windows), and UI handlers run on a
bare UltronPet with recording stubs. Runs under unittest or pytest:

    python -m unittest discover -s pet -p test_pet_opensky.py
"""
import ctypes
import importlib.util
import io
import json
import tempfile
import time
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

PET_DIR = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "ultron_pet", PET_DIR / "ultron_pet.py")
pet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pet)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


def make_opener(routes, calls=None):
    """routes: path -> dict/list payload, or an Exception to raise.
    Missing path -> HTTP 404, like an older backend."""
    def opener(req, timeout=None):
        path = req.full_url.replace(pet.API_BASE, "")
        body = req.data.decode("utf-8") if req.data else None
        if calls is not None:
            calls.append((req.get_method(), path,
                          json.loads(body) if body else None))
        if path not in routes:
            raise urllib.error.HTTPError(
                req.full_url, 404, "not found", None, None)
        payload = routes[path]
        if isinstance(payload, Exception):
            raise payload
        return FakeResponse(json.dumps(payload).encode("utf-8"))
    return opener


class FakeRoot:
    def __init__(self):
        self.jobs = []
        self.lifted = False

    def after(self, ms, fn, *args):
        self.jobs.append((ms, fn, args))
        return f"job{len(self.jobs)}"

    def after_cancel(self, job):
        pass

    def lift(self):
        self.lifted = True

    def winfo_x(self):
        return 900

    def winfo_y(self):
        return 500

    def winfo_screenwidth(self):
        return 1600

    def winfo_screenheight(self):
        return 900


def make_pet():
    """Bare UltronPet (no Tk) with animator/roamer + recording stubs."""
    obj = object.__new__(pet.UltronPet)
    obj.root = FakeRoot()
    obj.config = {"voice_replies": True, "wake_listening": False,
                  "roam": True, "hotkey": True,
                  "announced_reminder_ids": []}
    obj.snapshot = {"health_ok": True, "brain_state": "running",
                    "brain": {}, "operator_active": False,
                    "opensky": None, "active_engine": None,
                    "reminders_due": []}
    obj.state = "idle"
    obj.thinking = False
    obj.speaking_until = 0.0
    obj.mini = False
    obj.img_w = 150
    obj._press = None
    obj._dragged = False
    obj._bubble_shown = False
    obj._bubble_kind = None
    obj._entry_shown = False
    obj._menu_open = False
    obj._menu_idx = {}
    obj._quitting = False
    obj._switching_engine = False
    obj._last_wake_at = None
    obj._wake_state = "off"
    obj._wake_detail = ""
    obj._wake_error = ""
    obj._wake_wanted = False
    obj._wake_test_mode = False
    obj._animator = pet.PetAnimator(now=time.monotonic())
    obj._roamer = pet.PetRoamer(now=time.monotonic())
    obj._frame = pet.PetFrame()
    obj._sprites = {}
    obj._sprites_mini = {}
    obj._photo = None
    obj._photo_mini = None
    obj.bubbles = []
    obj.spoken = []
    obj.entries = []
    obj.opened_app = []
    obj._show_bubble = lambda text, seconds=None, kind="info": \
        obj.bubbles.append(text)
    obj._speak = lambda text: obj.spoken.append(text)
    obj._refresh_menu_labels = lambda: None
    obj._toggle_entry = lambda show=None: obj.entries.append(show)
    obj._open_hud = lambda: obj.opened_app.append(True)
    obj.canvas = types.SimpleNamespace(cget=lambda key: "200")
    return obj


class TestEngineLogic(unittest.TestCase):
    def test_normalize_engine_and_status(self):
        self.assertEqual(pet.normalize_engine("opensky"), "opensky")
        self.assertEqual(pet.normalize_engine("Skydive"), "opensky")
        self.assertEqual(pet.normalize_engine("ULTRON"), "ultron")
        self.assertEqual(pet.normalize_engine(None), "ultron")
        self.assertIsNone(pet.normalize_engine("bogus", default=None))
        status = pet.normalize_opensky_status(
            {"installed": 1, "running": 0, "version": "1.2",
             "active_engine": "opensky", "extra": "kept"})
        self.assertTrue(status["installed"])
        self.assertFalse(status["running"])
        self.assertEqual(status["active_engine"], "opensky")
        self.assertEqual(status["extra"], "kept")
        self.assertIsNone(pet.normalize_opensky_status(None))
        self.assertIsNone(pet.normalize_opensky_status("junk"))
        # missing active_engine defaults to ULTRON, never crashes
        self.assertEqual(
            pet.normalize_opensky_status({})["active_engine"], "ultron")

    def test_indicator_suffix_and_menu_items(self):
        self.assertEqual(pet.engine_indicator_suffix(None), "")
        self.assertEqual(pet.engine_indicator_suffix({}),
                         " · ULTRON")
        self.assertEqual(
            pet.engine_indicator_suffix(
                {"active_engine": "opensky"}), " · Skydive Mode")
        self.assertEqual(
            pet.engine_indicator_suffix(
                {"active_engine": "ultron"}), " · ULTRON")
        # Back to ULTRON only usable in Skydive Mode
        sky, sky_state, back, back_state = pet.opensky_menu_items(
            {"active_engine": "opensky"})
        self.assertIn("Skydive Mode (Opensky)", sky)
        self.assertEqual(sky_state, "disabled")
        self.assertEqual((back, back_state), ("Back to ULTRON",
                                              "normal"))
        sky, sky_state, back, back_state = pet.opensky_menu_items(
            {"active_engine": "ultron"})
        self.assertEqual((sky, sky_state),
                         ("Skydive Mode (Opensky)", "normal"))
        self.assertEqual(back_state, "disabled")
        # unknown engine: Skydive clickable (guidance), Back disabled
        _, sky_state, _, back_state = pet.opensky_menu_items(None)
        self.assertEqual((sky_state, back_state),
                         ("normal", "disabled"))

    def test_switch_outcomes(self):
        out = pet.opensky_switch_outcome(
            "opensky", {"installed": True,
                        "active_engine": "opensky",
                        "reply": "backend words ignored for bubble"})
        self.assertEqual(
            out["bubble"],
            "Switching to Skydive Mode, Sir. "
            "Press Ctrl+Space and speak.")
        self.assertEqual(out["reaction"], "wake")
        self.assertFalse(out["open_app"])
        self.assertEqual(out["active_engine"], "opensky")

        out = pet.opensky_switch_outcome(
            "opensky", {"installed": False, "active_engine": "ultron"})
        self.assertEqual(
            out["bubble"],
            "Opensky innum install pannala, Sir. "
            "HUD-la Install Opensky press pannunga.")
        self.assertTrue(out["open_app"])  # HUD install, never download
        self.assertEqual(out["active_engine"], "ultron")

        out = pet.opensky_switch_outcome(
            "ultron", {"installed": True, "active_engine": "ultron",
                       "reply": "Back to ULTRON, Sir."})
        self.assertEqual(out["bubble"], "Back to ULTRON, Sir.")
        self.assertEqual(out["reaction"], "celebrate")
        self.assertFalse(out["open_app"])
        # reply missing -> sensible default, junk result tolerated
        out = pet.opensky_switch_outcome("ultron", None)
        self.assertIn("Back to ULTRON, Sir", out["bubble"])


class TestOpenskyClient(unittest.TestCase):
    def test_switch_engine_payload_exact(self):
        calls = []
        opener = make_opener(
            {"/api/opensky/switch": {"active_engine": "opensky",
                                     "installed": True,
                                     "reply": "ok"}}, calls)
        result = pet.switch_engine("opensky", opener=opener)
        self.assertEqual(result["active_engine"], "opensky")
        self.assertEqual(calls, [("POST", "/api/opensky/switch",
                                  {"engine": "opensky"})])
        pet.switch_engine("ultron", opener=opener)
        self.assertEqual(calls[-1][2], {"engine": "ultron"})
        with self.assertRaises(ValueError):
            pet.switch_engine("jarvis", opener=opener)

    def test_status_and_reminders_fail_silently(self):
        opener = make_opener({})  # everything 404: older backend
        self.assertIsNone(pet.fetch_opensky_status(opener=opener))
        self.assertEqual(pet.fetch_due_reminders(opener=opener), [])
        offline = make_opener(
            {"/api/opensky/status": urllib.error.URLError("down"),
             "/api/reminders/due": urllib.error.URLError("down")})
        self.assertIsNone(pet.fetch_opensky_status(opener=offline))
        self.assertEqual(pet.fetch_due_reminders(opener=offline), [])

    def test_snapshot_polls_opensky_and_reminders(self):
        calls = []
        opener = make_opener({
            "/api/health": {"status": "ok", "version": "0.6.0"},
            "/api/brain/status": {"state": "running"},
            "/api/operator/status": {"active_run_id": None},
            "/api/opensky/status": {"installed": True,
                                    "running": True,
                                    "version": "x",
                                    "active_engine": "opensky"},
            "/api/reminders/due": {"reminders": [
                {"id": "r1", "text": "drink water"}]},
        }, calls)
        snap = pet.fetch_snapshot(opener=opener)
        self.assertTrue(snap["health_ok"])
        self.assertEqual(snap["active_engine"], "opensky")
        self.assertTrue(snap["opensky"]["installed"])
        self.assertEqual(snap["reminders_due"],
                         [{"id": "r1", "text": "drink water",
                           "due_at": None}])
        paths = [c[1] for c in calls]
        self.assertIn("/api/opensky/status", paths)
        self.assertIn("/api/reminders/due", paths)

    def test_snapshot_old_backend_and_offline(self):
        opener = make_opener({
            "/api/health": {"status": "ok"},
            "/api/brain/status": {"state": "running"},
            "/api/operator/status": {},
            # opensky + reminders 404 (pre-v0.6.0 backend)
        })
        snap = pet.fetch_snapshot(opener=opener)
        self.assertTrue(snap["health_ok"])
        self.assertIsNone(snap["opensky"])
        self.assertIsNone(snap["active_engine"])
        self.assertEqual(snap["reminders_due"], [])
        snap = pet.fetch_snapshot(
            opener=make_opener(
                {"/api/health": urllib.error.URLError("down")}))
        self.assertFalse(snap["health_ok"])
        self.assertIsNone(snap["opensky"])
        self.assertEqual(snap["reminders_due"], [])

    def test_chat_switch_phrases_pass_through_unchanged(self):
        # The command box sends text to /api/chat verbatim; the
        # backend handles switch phrases deterministically. The pet
        # must not rewrite, strip, or intercept them.
        for phrase in ("switch to opensky", "switch to ultron",
                       "skydive mode on pannu",
                       "back to ultron", "Opensky open pannu"):
            calls = []
            opener = make_opener(
                {"/api/chat": {"reply": "Done, Sir."}}, calls)
            self.assertEqual(pet.send_chat(phrase, opener=opener),
                             "Done, Sir.")
            self.assertEqual(calls, [("POST", "/api/chat",
                                      {"message": phrase})])


class TestSwitchUi(unittest.TestCase):
    def test_done_installed_bubble_reaction_engine(self):
        obj = make_pet()
        outcome = obj._switch_engine_done(
            "opensky", {"installed": True,
                        "active_engine": "opensky", "reply": "x"})
        self.assertEqual(outcome["active_engine"], "opensky")
        self.assertEqual(
            obj.bubbles[-1],
            "Switching to Skydive Mode, Sir. "
            "Press Ctrl+Space and speak.")
        self.assertEqual(obj.spoken[-1], obj.bubbles[-1])
        self.assertEqual(obj._animator.reaction, "wake")
        self.assertEqual(obj.snapshot["active_engine"], "opensky")
        self.assertEqual(obj.snapshot["opensky"]["active_engine"],
                         "opensky")
        self.assertEqual(obj.opened_app, [])
        self.assertFalse(obj._switching_engine)

    def test_done_not_installed_guidance_opens_app_no_download(self):
        obj = make_pet()
        obj._switch_engine_done(
            "opensky", {"installed": False,
                        "active_engine": "ultron"})
        self.assertEqual(
            obj.bubbles[-1],
            "Opensky innum install pannala, Sir. "
            "HUD-la Install Opensky press pannunga.")
        self.assertEqual(obj.opened_app, [True])  # HUD install button
        self.assertEqual(obj.snapshot["active_engine"], "ultron")

    def test_done_back_to_ultron_celebrates(self):
        obj = make_pet()
        obj.snapshot["opensky"] = {"installed": True,
                                   "active_engine": "opensky"}
        obj._switch_engine_done(
            "ultron", {"installed": True, "active_engine": "ultron",
                       "reply": "Back to ULTRON, Sir."})
        self.assertEqual(obj.bubbles[-1], "Back to ULTRON, Sir.")
        self.assertEqual(obj._animator.reaction, "celebrate")
        self.assertEqual(obj.snapshot["active_engine"], "ultron")
        self.assertEqual(obj.opened_app, [])

    def test_failed_404_guidance_and_offline(self):
        obj = make_pet()
        with mock.patch.object(pet, "pet_log", lambda *a, **k: True):
            obj._switch_engine_failed("opensky", "http-404")
            self.assertIn("Install Opensky", obj.bubbles[-1])
            self.assertEqual(obj.opened_app, [True])
            self.assertEqual(obj._animator.reaction, "error")
            obj._switch_engine_failed("opensky", "connection refused")
            self.assertIn("backend", obj.bubbles[-1])
            self.assertFalse(obj._switching_engine)

    def test_menu_click_offline_never_calls_api(self):
        obj = make_pet()
        obj.snapshot["health_ok"] = False
        with mock.patch.object(pet, "switch_engine") as switch:
            obj._on_switch_engine("opensky")
        switch.assert_not_called()
        self.assertIn("Backend offline, Sir", obj.bubbles[-1])
        self.assertFalse(obj._switching_engine)

    def test_menu_labels_refresh_engine_and_hotkey(self):
        obj = make_pet()
        labels = {}
        obj.menu = types.SimpleNamespace(
            entryconfigure=lambda idx, **kw: labels.update({idx: kw}))
        obj._menu_idx = {"skydive": 4, "back_ultron": 5, "hotkey": 3}
        obj._refresh_menu_labels = \
            pet.UltronPet._refresh_menu_labels
        obj.snapshot["opensky"] = {"installed": True,
                                   "active_engine": "opensky"}
        with mock.patch.object(pet.platform, "system",
                               return_value="Windows"):
            obj._refresh_menu_labels(obj)
            self.assertEqual(labels[4]["state"], "disabled")
            self.assertEqual(labels[5],
                             {"label": "Back to ULTRON",
                              "state": "normal"})
            self.assertEqual(labels[3]["label"],
                             "Hotkey Ctrl+Alt+Space: On")
            obj.snapshot["opensky"]["active_engine"] = "ultron"
            obj.config["hotkey"] = False
            obj._refresh_menu_labels(obj)
            self.assertEqual(labels[4],
                             {"label": "Skydive Mode (Opensky)",
                              "state": "normal"})
            self.assertEqual(labels[5]["state"], "disabled")
            self.assertEqual(labels[3]["label"],
                             "Hotkey Ctrl+Alt+Space: Off")

    def test_draw_label_shows_engine_state_colour_kept(self):
        obj = make_pet()
        texts, ovals = [], []

        class Canvas:
            def cget(self, key):
                return "220"

            def delete(self, *a):
                pass

            def create_oval(self, *a, **kw):
                ovals.append(kw)

            def create_image(self, *a, **kw):
                pass

            def create_text(self, *a, **kw):
                texts.append(kw.get("text", ""))

        obj.canvas = Canvas()
        obj.snapshot["opensky"] = {"installed": True,
                                   "active_engine": "opensky"}
        obj._draw()
        self.assertTrue(any("Ready · Skydive Mode" in t
                            for t in texts), texts)
        # ring/dot still use the idle state colour, not an engine one
        self.assertTrue(any(kw.get("outline") == "#ef4444"
                            or kw.get("fill") == "#ef4444"
                            for kw in ovals), ovals)
        obj.snapshot["opensky"]["active_engine"] = "ultron"
        texts.clear()
        obj._draw()
        self.assertTrue(any("Ready · ULTRON" in t for t in texts),
                        texts)
        obj.snapshot["opensky"] = None
        texts.clear()
        obj._draw()
        self.assertTrue(any(t == "Ready" for t in texts), texts)


class TestReminders(unittest.TestCase):
    def test_parse_payload_variants(self):
        due = pet.parse_due_reminders(
            [{"id": 1, "message": "call amma", "due_at": "t"}])
        self.assertEqual(due, [{"id": "1", "text": "call amma",
                                "due_at": "t"}])
        for payload in ({"reminders": [{"id": "a", "text": "x"}]},
                        {"due": [{"id": "a", "title": "x"}]},
                        {"items": [{"reminder_id": "a", "body": "x"}]},
                        {"id": "a", "text": "x"}):
            parsed = pet.parse_due_reminders(payload)
            self.assertEqual([(p["id"], p["text"]) for p in parsed],
                             [("a", "x")], payload)
        # bare strings + junk tolerated, empty text skipped
        parsed = pet.parse_due_reminders(
            ["stretch", {"id": "b", "text": "  "}, 42, None])
        self.assertEqual([p["text"] for p in parsed], ["stretch"])
        self.assertEqual(pet.parse_due_reminders(None), [])
        self.assertEqual(pet.parse_due_reminders({"nope": 1}), [])
        # id-less reminders get a stable synthetic id for dedupe
        first = pet.parse_due_reminders([{"text": "water"}])[0]
        again = pet.parse_due_reminders([{"text": "water"}])[0]
        self.assertEqual(first["id"], again["id"])
        self.assertTrue(first["id"].startswith("auto-"))

    def test_dedupe_filter_and_cap(self):
        due = pet.parse_due_reminders(
            {"reminders": [{"id": "1", "text": "a"},
                           {"id": "2", "text": "b"},
                           {"id": "2", "text": "b again"}]})
        new, ids = pet.filter_new_reminders(due, ["1"])
        self.assertEqual([r["id"] for r in new], ["2"])
        self.assertEqual(ids, ["1", "2"])
        new, ids = pet.filter_new_reminders(due, ids)
        self.assertEqual(new, [])
        many = [{"id": str(i), "text": "x"} for i in range(300)]
        _, ids = pet.filter_new_reminders(many, [])
        self.assertEqual(len(ids), pet.MAX_ANNOUNCED_REMINDERS)
        self.assertEqual(ids[-1], "299")

    def test_bubble_text(self):
        self.assertEqual(
            pet.reminder_bubble([{"text": "drink water"}]),
            "Reminder, Sir: drink water")
        self.assertEqual(
            pet.reminder_bubble([{"text": "a"}, {"text": "b"}]),
            "Reminders, Sir: a; b")
        self.assertEqual(pet.reminder_bubble([]), "")

    def test_announce_once_persists_speaks_reacts(self):
        obj = make_pet()
        saved = []
        snap = dict(obj.snapshot)
        snap["reminders_due"] = pet.parse_due_reminders(
            {"reminders": [{"id": "r1", "text": "drink water"}]})
        with mock.patch.object(
                pet, "save_config",
                lambda config, path=None: saved.append(
                    list(config["announced_reminder_ids"])) or True), \
                mock.patch.object(pet, "pet_log",
                                  lambda *a, **k: True):
            obj._apply_snapshot(snap)
            self.assertEqual(obj.bubbles[-1],
                             "Reminder, Sir: drink water")
            self.assertEqual(obj.spoken[-1],
                             "Reminder, Sir: drink water")
            self.assertEqual(obj._animator.reaction, "wake")
            self.assertEqual(saved, [["r1"]])
            # same due reminder on the next poll: never re-announced
            obj._apply_snapshot(snap)
            self.assertEqual(len(obj.bubbles), 1)
            self.assertEqual(len(saved), 1)
            # a second, different reminder still announces
            snap2 = dict(obj.snapshot)
            snap2["reminders_due"] = pet.parse_due_reminders(
                [{"id": "r1", "text": "drink water"},
                 {"id": "r2", "text": "stand up"}])
            obj._apply_snapshot(snap2)
            self.assertEqual(obj.bubbles[-1],
                             "Reminder, Sir: stand up")
            self.assertEqual(saved[-1], ["r1", "r2"])

    def test_announce_multiple_combined_and_quitting_silent(self):
        obj = make_pet()
        with mock.patch.object(pet, "save_config",
                               lambda *a, **k: True), \
                mock.patch.object(pet, "pet_log",
                                  lambda *a, **k: True):
            new = obj._announce_due_reminders(
                pet.parse_due_reminders(
                    [{"id": "1", "text": "a"},
                     {"id": "2", "text": "b"}]))
            self.assertEqual(len(new), 2)
            self.assertEqual(obj.bubbles[-1], "Reminders, Sir: a; b")
            obj._quitting = True
            self.assertEqual(obj._announce_due_reminders(
                pet.parse_due_reminders(
                    [{"id": "3", "text": "c"}])), [])
            self.assertEqual(len(obj.bubbles), 1)

    def test_config_hotkey_and_announced_ids_persist(self):
        self.assertTrue(pet.DEFAULT_CONFIG["hotkey"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pet-config.json"
            # pre-v0.6.0 config: hotkey defaults on, no announced ids
            path.write_text(json.dumps({"roam": False}))
            config = pet.load_config(path)
            self.assertTrue(config["hotkey"])
            self.assertEqual(config["announced_reminder_ids"], [])
            config["hotkey"] = False
            config["announced_reminder_ids"] = ["r1", 2, "r1", ""]
            self.assertTrue(pet.save_config(config, path))
            loaded = pet.load_config(path)
            self.assertFalse(loaded["hotkey"])
            self.assertEqual(loaded["announced_reminder_ids"],
                             ["r1", "2"])  # sanitised + deduped
            self.assertFalse(loaded["roam"])  # other toggles survive
            path.write_text(json.dumps(
                {"hotkey": "yes", "announced_reminder_ids": "junk"}))
            loaded = pet.load_config(path)
            self.assertTrue(loaded["hotkey"])  # malformed -> default
            self.assertEqual(loaded["announced_reminder_ids"], [])


class FakeUser32:
    """Fake Win32 user32: scripted GetMessageW results. Messages are
    written through the real ctypes MSG pointer, like Windows does."""

    def __init__(self, register_result=1, messages=()):
        self.register_result = register_result
        self.messages = list(messages)  # (message, wParam) or int code
        self.registered = []
        self.unregistered = []
        self.posted = []

    def RegisterHotKey(self, hwnd, hotkey_id, modifiers, vk):
        self.registered.append((hwnd, hotkey_id, modifiers, vk))
        return self.register_result

    def UnregisterHotKey(self, hwnd, hotkey_id):
        self.unregistered.append((hwnd, hotkey_id))
        return 1

    def GetMessageW(self, msg_ref, hwnd, lo, hi):
        if not self.messages:
            return 0  # WM_QUIT
        item = self.messages.pop(0)
        if isinstance(item, int):
            return item
        message, wparam = item
        msg = ctypes.cast(msg_ref, ctypes.POINTER(pet._WinMSG)).contents
        msg.message = message
        msg.wParam = wparam
        return 1

    def PostThreadMessageW(self, thread_id, message, wparam, lparam):
        self.posted.append((thread_id, message, wparam, lparam))
        return 1


class TestHotkey(unittest.TestCase):
    def test_parse_default_avoids_opensky_ctrl_space(self):
        mods, vk, label = pet.parse_hotkey()
        self.assertEqual(label, "Ctrl+Alt+Space")
        self.assertEqual(vk, 0x20)  # VK_SPACE
        self.assertEqual(mods, pet.MOD_CONTROL | pet.MOD_ALT)
        # Opensky push-to-talk is Ctrl+Space: Alt MUST be present.
        self.assertTrue(mods & pet.MOD_ALT)
        self.assertEqual(pet.parse_hotkey("ctrl+shift+k"),
                         (pet.MOD_CONTROL | pet.MOD_SHIFT, ord("K"),
                          "Ctrl+Shift+K"))
        self.assertEqual(pet.parse_hotkey("Alt+F9")[1], 0x78)
        for bad in ("", "Space", "Ctrl+Banana", "Ctrl+Alt",
                    "Hyper+Space"):
            with self.assertRaises(ValueError, msg=bad):
                pet.parse_hotkey(bad)

    def test_menu_label_states(self):
        self.assertEqual(
            pet.hotkey_menu_label(True, "active", system="Windows"),
            "Hotkey Ctrl+Alt+Space: On")
        self.assertEqual(
            pet.hotkey_menu_label(False, "off", system="Windows"),
            "Hotkey Ctrl+Alt+Space: Off")
        self.assertIn("Windows only",
                      pet.hotkey_menu_label(True, "unsupported",
                                            system="Linux"))
        self.assertIn("in use",
                      pet.hotkey_menu_label(True, "taken",
                                            system="Windows"))

    def test_non_windows_noop_with_status(self):
        statuses = []
        hotkey = pet.GlobalHotkey(
            lambda: None, system="Linux",
            on_status=lambda s, d: statuses.append(s),
            logger=lambda *a, **k: True)
        self.assertFalse(hotkey.start())
        self.assertEqual(hotkey.status, "unsupported")
        self.assertEqual(statuses, ["unsupported"])
        self.assertTrue(hotkey.stop())  # safe no-op

    def test_message_loop_callback_and_unregister(self):
        pressed, statuses = [], []
        user32 = FakeUser32(messages=[
            (pet.WM_HOTKEY, pet.HOTKEY_ID),   # our hotkey
            (pet.WM_HOTKEY, 999),             # someone else's id
            (0x0100, 0),                      # unrelated message
            (pet.WM_HOTKEY, pet.HOTKEY_ID),
            0,                                # WM_QUIT
        ])
        hotkey = pet.GlobalHotkey(
            lambda: pressed.append(True), system="Windows",
            user32=user32,
            on_status=lambda s, d: statuses.append(s),
            logger=lambda *a, **k: True)
        hotkey._run(user32)  # synchronous loop, as the thread runs it
        self.assertEqual(len(pressed), 2)
        self.assertEqual(statuses, ["active"])
        self.assertEqual(hotkey.status, "off")
        # registered Ctrl+Alt+Space with MOD_NOREPEAT, then cleaned up
        self.assertEqual(
            user32.registered,
            [(None, pet.HOTKEY_ID,
              pet.MOD_CONTROL | pet.MOD_ALT | pet.MOD_NOREPEAT, 0x20)])
        self.assertEqual(user32.unregistered, [(None, pet.HOTKEY_ID)])

    def test_register_failure_is_taken_not_crash(self):
        statuses = []
        user32 = FakeUser32(register_result=0)
        hotkey = pet.GlobalHotkey(
            lambda: None, system="Windows", user32=user32,
            on_status=lambda s, d: statuses.append((s, d)),
            logger=lambda *a, **k: True)
        hotkey._run(user32)
        self.assertEqual(hotkey.status, "taken")
        self.assertEqual(statuses[0][0], "taken")
        self.assertEqual(user32.unregistered, [])  # nothing to undo

    def test_callback_exception_does_not_kill_loop(self):
        user32 = FakeUser32(messages=[
            (pet.WM_HOTKEY, pet.HOTKEY_ID),
            (pet.WM_HOTKEY, pet.HOTKEY_ID), 0])

        def boom():
            raise RuntimeError("ui hiccup")

        hotkey = pet.GlobalHotkey(boom, system="Windows",
                                  user32=user32,
                                  logger=lambda *a, **k: True)
        hotkey._run(user32)  # must not raise
        self.assertEqual(user32.unregistered, [(None, pet.HOTKEY_ID)])

    def test_stop_posts_wm_quit_and_joins(self):
        user32 = FakeUser32()
        hotkey = pet.GlobalHotkey(lambda: None, system="Windows",
                                  user32=user32,
                                  logger=lambda *a, **k: True)
        joined = []
        hotkey._thread = types.SimpleNamespace(
            is_alive=lambda: False,
            join=lambda timeout=None: joined.append(timeout))
        hotkey._thread_id = 4242
        hotkey.status = "active"
        self.assertTrue(hotkey.stop())
        self.assertEqual(user32.posted,
                         [(4242, pet.WM_QUIT, 0, 0)])
        self.assertEqual(len(joined), 1)
        self.assertEqual(hotkey.status, "off")
        self.assertTrue(hotkey.stop())  # idempotent

    def test_start_stop_real_thread_with_fake_user32(self):
        # Full lifecycle: start() spawns the thread, the fake loop
        # sees WM_QUIT immediately, stop() joins cleanly.
        user32 = FakeUser32(messages=[0])
        hotkey = pet.GlobalHotkey(lambda: None, system="Windows",
                                  user32=user32,
                                  logger=lambda *a, **k: True)
        self.assertTrue(hotkey.start())
        self.assertTrue(hotkey.stop(timeout=5))
        self.assertEqual(len(user32.registered), 1)
        self.assertEqual(len(user32.unregistered), 1)

    def test_toggle_hotkey_persists_and_announces(self):
        obj = make_pet()
        calls = []
        obj._hotkey = types.SimpleNamespace(
            status="active",
            start=lambda: calls.append("start") or True,
            stop=lambda: calls.append("stop") or True)
        saved = []
        with mock.patch.object(
                pet, "save_config",
                lambda config, path=None: saved.append(
                    dict(config)) or True), \
                mock.patch.object(pet.platform, "system",
                                  return_value="Windows"):
            obj._toggle_hotkey()  # on -> off
            self.assertFalse(obj.config["hotkey"])
            self.assertFalse(saved[-1]["hotkey"])
            self.assertEqual(calls, ["stop"])
            self.assertIn("Hotkey Ctrl+Alt+Space off", obj.bubbles[-1])
            obj._toggle_hotkey()  # off -> on
            self.assertTrue(obj.config["hotkey"])
            self.assertTrue(saved[-1]["hotkey"])
            self.assertEqual(calls, ["stop", "start"])
            self.assertIn("Hotkey Ctrl+Alt+Space on", obj.bubbles[-1])
            self.assertIn("clash illa", obj.bubbles[-1])

    def test_hotkey_pressed_toggles_entry_and_status_bubbles(self):
        obj = make_pet()
        obj._hotkey_pressed()
        self.assertEqual(obj.entries, [None])  # toggle command box
        self.assertTrue(obj.root.lifted)
        obj._quitting = True
        obj._hotkey_pressed()
        self.assertEqual(len(obj.entries), 1)  # ignored while quitting
        obj._quitting = False
        obj._hotkey_status("taken", "in use")
        self.assertIn("Ctrl+Alt+Space", obj.bubbles[-1])
        self.assertIn("Click me", obj.bubbles[-1])
        obj._hotkey_status("active", "")
        self.assertEqual(len(obj.bubbles), 1)  # success stays quiet


if __name__ == "__main__":
    unittest.main()
