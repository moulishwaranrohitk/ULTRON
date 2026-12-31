"""Standalone pet wake tests: protocol, supervision, logging, quit.

No Tk window, no Windows, no microphone: subprocess/HTTP/runner are
faked, and the pet lifecycle methods run on a bare UltronPet object
with stubbed bubble/menu/root. Runs under unittest or pytest:

    python -m unittest discover -s pet -p test_pet_wake.py
"""
import datetime
import importlib.util
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

PET_DIR = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "ultron_pet", PET_DIR / "ultron_pet.py")
pet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pet)


class TestProtocol(unittest.TestCase):
    def test_parse_all_line_types(self):
        self.assertEqual(pet.parse_wake_line("READY")["type"], "ready")
        ready = pet.parse_wake_line("READY:en-IN|MS English")
        self.assertEqual((ready["type"], ready["detail"]),
                         ("ready", "en-IN|MS English"))
        wake = pet.parse_wake_line("WAKE:hey:hey ultra:0.42")
        self.assertEqual((wake["type"], wake["kind"], wake["detail"]),
                         ("wake", "hey", "hey ultra:0.42"))
        self.assertEqual(pet.parse_wake_line("WAKE:home")["kind"], "home")
        err = pet.parse_wake_line("ERROR:MIC_UNAVAILABLE:no mic")
        self.assertEqual((err["type"], err["code"], err["detail"]),
                         ("error", "MIC_UNAVAILABLE", "no mic"))
        # legacy ERROR without a code still parses
        legacy = pet.parse_wake_line("ERROR:something broke")
        self.assertEqual((legacy["type"], legacy["code"]),
                         ("error", None))
        self.assertEqual(pet.parse_wake_line("LOW:hey ultra:0.20")["type"],
                         "low")
        self.assertEqual(pet.parse_wake_line("TIMEOUT")["type"], "timeout")
        self.assertEqual(pet.parse_wake_line("INFO:x")["type"], "info")
        self.assertEqual(pet.parse_wake_line("random stderr-ish")["type"],
                         "unknown")
        self.assertIsNone(pet.parse_wake_line("  "))
        self.assertIsNone(pet.parse_wake_line(None))

    def test_fatal_codes(self):
        for code in ("NO_ENGLISH_RECOGNIZER", "MIC_UNAVAILABLE",
                     "NO_RECOGNIZER"):
            self.assertTrue(pet.is_fatal_wake_error(code), code)
        self.assertFalse(pet.is_fatal_wake_error("UNEXPECTED"))
        self.assertFalse(pet.is_fatal_wake_error(None))

    def test_variants_mirror_backend(self):
        self.assertEqual(pet.match_wake("hey ultra"), ("hey", ""))
        self.assertEqual(pet.match_wake("Hey Ultron wake up"),
                         ("hey", ""))
        self.assertEqual(pet.match_wake("hey ultra wake up open chrome"),
                         ("hey", "open chrome"))
        self.assertEqual(pet.match_wake("daddy is home"), ("home", ""))
        self.assertEqual(pet.match_wake("daddy's home"), ("home", ""))
        self.assertEqual(pet.match_wake("daddys home"), ("home", ""))
        self.assertIsNone(pet.match_wake("hey ultraman"))
        self.assertIsNone(pet.match_wake("I said hey ultra yesterday"))

    def test_guidance_and_status_label(self):
        text = pet.wake_guidance("NO_ENGLISH_RECOGNIZER", "found: hi-IN")
        self.assertIn("Privacy", text)
        self.assertIn("Time & language > Speech", text)
        self.assertIn("close to the mic", text)
        self.assertIn("Wake test", text)
        self.assertEqual(pet.wake_status_label("off"), "Wake: Off")
        self.assertIn("Listening (en-IN)",
                      pet.wake_status_label("listening", "en-IN|Name"))
        self.assertIn("Testing", pet.wake_status_label("testing"))
        self.assertIn("Error — no mic",
                      pet.wake_status_label("error", error="no mic"))


class TestLogAndPolicy(unittest.TestCase):
    def test_wake_log_writes_timestamped_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "wake.log"
            now = datetime.datetime(2026, 12, 24, 15, 30,
                                    tzinfo=datetime.timezone.utc)
            self.assertTrue(pet.wake_log("pet-spawn", "pid=7\nsecond",
                                         path=path, now=now))
            self.assertTrue(pet.wake_log("pet-ready", "en-IN",
                                         path=path, now=now))
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[0].startswith("2026-12-24T15:30:00"))
            self.assertIn("pet-spawn pid=7 second", lines[0])
            self.assertIn("pet-ready en-IN", lines[1])

    def test_wake_log_rotates_and_never_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wake.log"
            path.write_text("x" * 200, encoding="utf-8")
            self.assertTrue(pet.wake_log("pet-spawn", path=path,
                                         max_bytes=100))
            self.assertTrue((Path(tmp) / "wake.log.1").exists())
            self.assertIn("pet-spawn", path.read_text(encoding="utf-8"))

    def test_restart_backoff_and_exhaustion(self):
        policy = pet.WakeRestartPolicy(max_restarts=5)
        delays = [policy.note_exit(now=1000.0 + i) for i in range(6)]
        self.assertEqual(delays, [1.0, 2.0, 4.0, 8.0, 16.0, None])

    def test_stable_listener_earns_fresh_budget(self):
        policy = pet.WakeRestartPolicy(max_restarts=2, stable_seconds=60)
        self.assertEqual(policy.note_exit(now=0.0), 1.0)
        self.assertEqual(policy.note_exit(now=1.0), 2.0)
        self.assertIsNone(policy.note_exit(now=2.0))
        policy.note_ready(now=100.0)
        # stayed up 61s before dying: budget resets
        self.assertEqual(policy.note_exit(now=161.0), 1.0)
        # died 5s after READY: no reset, crash loop still bounded
        policy.note_ready(now=200.0)
        self.assertEqual(policy.note_exit(now=205.0), 2.0)
        policy.note_ready(now=300.0)
        self.assertIsNone(policy.note_exit(now=305.0))


class FakeProc:
    def __init__(self, pid=4242, lines=(), returncode=None):
        self.pid = pid
        self.stdout = list(lines)
        self.stderr = []
        self._returncode = returncode
        self.terminated = False

    def poll(self):
        return self._returncode

    def wait(self, timeout=None):
        return self._returncode if self._returncode is not None else 0

    def terminate(self):
        self.terminated = True
        self._returncode = 0

    def kill(self):
        self._returncode = -9


class FakeRoot:
    def __init__(self):
        self.jobs = []
        self.cancelled = []

    def after(self, ms, fn, *args):
        self.jobs.append((ms, fn, args))
        return f"job{len(self.jobs)}"

    def after_cancel(self, job):
        self.cancelled.append(job)


def make_pet():
    """Bare UltronPet (no Tk) with recording stubs."""
    obj = object.__new__(pet.UltronPet)
    obj.root = FakeRoot()
    obj.config = {"voice_replies": True, "wake_listening": False}
    obj.snapshot = {"health_ok": False, "brain_state": None, "brain": {}}
    obj._wake_proc = None
    obj._wake_wanted = False
    obj._wake_state = "off"
    obj._wake_detail = ""
    obj._wake_error = ""
    obj._wake_error_code = None
    obj._wake_error_announced = False
    obj._wake_test_mode = False
    obj._wake_test_pending = False
    obj._wake_announce = False
    obj._wake_generation = 1
    obj._wake_restart_job = None
    obj._wake_policy = pet.WakeRestartPolicy()
    obj._wake_last_stderr = ""
    obj._menu_idx = {}
    obj._quitting = False
    obj.bubbles = []
    obj.handled = []
    obj.spoken = []
    obj._show_bubble = lambda text, seconds=None: obj.bubbles.append(text)
    obj._refresh_menu_labels = lambda: None
    obj._speak = lambda text: obj.spoken.append(text)
    obj._handle_wake = lambda kind, typed=False, prefix="": \
        obj.handled.append((kind, prefix))
    return obj


class TestPetLifecycle(unittest.TestCase):
    def setUp(self):
        self._patches = [
            mock.patch.object(pet, "wake_log", lambda *a, **k: True),
            mock.patch.object(pet, "save_config", lambda *a, **k: True),
        ]
        for patcher in self._patches:
            patcher.start()

    def tearDown(self):
        for patcher in self._patches:
            patcher.stop()

    def test_reader_schedules_events_and_exit(self):
        obj = make_pet()
        proc = FakeProc(lines=["READY:en-IN|X\n",
                               "WAKE:hey:hey ultra:0.42\n",
                               "garbage line\n"], returncode=0)
        obj._wake_reader(proc, generation=1)
        fns = [fn.__name__ if hasattr(fn, "__name__") else str(fn)
               for _, fn, _ in obj.root.jobs]
        # bound methods of the real class
        self.assertEqual(len(obj.root.jobs), 4)  # 3 events + exit
        events = [args[0]["type"] for _, _, args in obj.root.jobs[:3]]
        self.assertEqual(events, ["ready", "wake", "unknown"])
        self.assertEqual(obj.root.jobs[3][2][2], 0)  # returncode

    def test_ready_then_wake(self):
        obj = make_pet()
        proc = FakeProc()
        obj._wake_proc = proc
        obj._wake_announce = True
        obj._wake_event(pet.parse_wake_line("READY:en-IN|Name"), 1, proc)
        self.assertEqual(obj._wake_state, "listening")
        self.assertIn("Wake listening on", obj.bubbles[-1])
        obj._wake_event(pet.parse_wake_line("WAKE:home:daddy is home:0.9"),
                        1, proc)
        self.assertEqual(obj.handled, [("home", "")])
        # stale generation events are ignored
        obj._wake_event(pet.parse_wake_line("WAKE:hey"), 99, proc)
        self.assertEqual(len(obj.handled), 1)

    def test_crash_restarts_with_backoff_then_respawns(self):
        obj = make_pet()
        proc = FakeProc(returncode=1)
        obj._wake_proc = proc
        obj._wake_wanted = True
        obj._wake_state = "listening"
        obj._wake_exited(1, proc, 1)
        self.assertEqual(obj._wake_state, "restarting")
        self.assertIn("restarting (1/5)", obj.bubbles[-1])
        self.assertEqual(obj.root.jobs[-1][0], 1000)  # 1s backoff
        spawned = []
        obj._spawn_wake_listener = lambda test, announce: \
            spawned.append((test, announce))
        obj.root.jobs[-1][1]()  # respawn callback
        self.assertEqual(spawned, [(False, True)])

    def test_crash_loop_gives_up_with_error_bubble(self):
        obj = make_pet()
        proc = FakeProc(returncode=1)
        obj._wake_proc = proc
        obj._wake_wanted = True
        obj.config["wake_listening"] = True
        obj._wake_policy.attempts = pet.WAKE_MAX_RESTARTS
        obj._wake_exited(1, proc, 1)
        self.assertEqual(obj._wake_state, "error")
        self.assertFalse(obj._wake_wanted)
        self.assertFalse(obj.config["wake_listening"])
        self.assertIn("logs\\wake.log", obj.bubbles[-1])
        self.assertEqual(obj.root.jobs, [])  # no further restart

    def test_fatal_error_no_restart_guidance_shown(self):
        obj = make_pet()
        proc = FakeProc(returncode=1)
        obj._wake_proc = proc
        obj._wake_wanted = True
        obj._wake_event(
            pet.parse_wake_line(
                "ERROR:NO_ENGLISH_RECOGNIZER:found hi-IN"), 1, proc)
        self.assertIn("no English speech recogniser", obj.bubbles[-1])
        obj._wake_exited(1, proc, 1)
        self.assertEqual(obj._wake_state, "error")
        self.assertEqual(obj.root.jobs, [])

    def test_wake_test_while_listening_and_test_listener(self):
        obj = make_pet()
        proc = FakeProc()
        obj._wake_proc = proc
        obj._wake_state = "listening"
        obj._wake_detail = "en-IN|Name"
        obj._wake_test()
        self.assertTrue(obj._wake_test_pending)
        self.assertIn("Listening (en-IN)", obj.bubbles[-1])
        obj._wake_event(pet.parse_wake_line("WAKE:hey:hey ultron:0.8"),
                        1, proc)
        self.assertEqual(obj.handled,
                         [("hey", "Wake test worked, Sir. ")])

        obj2 = make_pet()
        proc2 = FakeProc(returncode=0)
        obj2._wake_proc = proc2
        obj2._wake_test_mode = True
        obj2._wake_state = "testing"
        obj2._wake_event(pet.parse_wake_line("WAKE:hey:hey ultra:0.5"),
                         1, proc2)
        self.assertEqual(obj2._wake_state, "off")
        self.assertIn("Wake test worked", obj2.bubbles[-1])
        self.assertFalse(obj2.config["wake_listening"])  # untouched

    def test_wake_test_timeout_shows_guidance(self):
        obj = make_pet()
        proc = FakeProc(returncode=2)
        obj._wake_proc = proc
        obj._wake_test_mode = True
        obj._wake_state = "testing"
        obj._wake_event(pet.parse_wake_line("TIMEOUT"), 1, proc)
        self.assertEqual(obj._wake_state, "error")
        self.assertIn("heard nothing", obj.bubbles[-1])
        self.assertIn("Microphone", obj.bubbles[-1])


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


class Completed:
    def __init__(self, returncode=0, stdout=""):
        self.returncode = returncode
        self.stdout = stdout


class TestStopBackend(unittest.TestCase):
    def _opener(self, routes, calls=None):
        def opener(req, timeout=None):
            path = req.full_url.replace(pet.API_BASE, "")
            if calls is not None:
                calls.append((req.get_method(), path))
            handler = routes.get(path)
            if handler is None:
                raise urllib.error.HTTPError(req.full_url, 404, "nf",
                                             None, None)
            if isinstance(handler, Exception):
                raise handler
            return FakeResponse(json.dumps(handler).encode())
        return opener

    def test_shutdown_endpoint_preferred(self):
        state = {"up": True}

        def opener(req, timeout=None):
            path = req.full_url.replace(pet.API_BASE, "")
            if path == "/api/health":
                if not state["up"]:
                    raise OSError("refused")
                return FakeResponse(b'{"status": "ok"}')
            if path == "/api/shutdown":
                state["up"] = False
                return FakeResponse(b'{"status": "shutting down"}')
            raise urllib.error.HTTPError(req.full_url, 404, "nf",
                                         None, None)

        with tempfile.TemporaryDirectory() as tmp:
            result = pet.stop_backend(
                pid_path=Path(tmp) / "backend.pid", opener=opener,
                runner=lambda *a, **k: Completed(),
                system="Windows", alive=lambda pid: False,
                sleep=lambda s: None)
        self.assertTrue(result["stopped"])
        self.assertEqual(result["method"], "shutdown-endpoint")

    def test_backend_pid_killed_as_tree(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append(argv)
            if argv[0] == "tasklist":
                return Completed(0, '"python.exe","4242","Console"')
            return Completed(0)

        opener = self._opener({})  # health 404 -> not ok
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "backend.pid"
            pid_file.write_text("4242")
            result = pet.stop_backend(
                pid_path=pid_file, opener=opener, runner=runner,
                system="Windows", alive=lambda pid: True,
                sleep=lambda s: None)
        self.assertTrue(result["stopped"])
        self.assertEqual(result["method"], "backend-pid")
        self.assertIn(["taskkill", "/PID", "4242", "/T", "/F"], calls)

    def test_stale_pid_reused_by_other_app_not_killed(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append(argv)
            return Completed(0, '"chrome.exe","4242","Console"')

        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "backend.pid"
            pid_file.write_text("4242")
            result = pet.stop_backend(
                pid_path=pid_file, opener=self._opener({}), runner=runner,
                system="Windows", alive=lambda pid: True,
                sleep=lambda s: None)
        self.assertFalse(result["stopped"])
        self.assertNotIn("taskkill", [c[0] for c in calls])

    def test_port_owner_only_when_ultron_answers_and_is_python(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append(argv)
            if argv[0] == "powershell":
                return Completed(0, "4242\n")
            if argv[0] == "tasklist":
                return Completed(0, '"python.exe","4242","Console"')
            return Completed(0)

        opener = self._opener({"/api/health": {"status": "ok"}})
        with tempfile.TemporaryDirectory() as tmp:
            result = pet.stop_backend(
                pid_path=Path(tmp) / "backend.pid", opener=opener,
                runner=runner, system="Windows",
                alive=lambda pid: True, sleep=lambda s: None)
        self.assertTrue(result["stopped"])
        self.assertEqual(result["method"], "port-owner")

    def test_stranger_on_port_never_killed_when_health_down(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append(argv)
            return Completed(0, "4242")

        with tempfile.TemporaryDirectory() as tmp:
            result = pet.stop_backend(
                pid_path=Path(tmp) / "backend.pid",
                opener=self._opener({}), runner=runner, system="Windows",
                alive=lambda pid: True, sleep=lambda s: None)
        self.assertTrue(result["stopped"])  # already offline
        self.assertEqual(result["method"], "already-offline")
        self.assertEqual(calls, [])  # port owner never even looked up

    def test_kill_process_tree_windows_and_posix(self):
        calls = []
        proc = FakeProc(pid=99)
        ok = pet.kill_process_tree(
            proc, system="Windows",
            runner=lambda argv, **k: calls.append(argv) or Completed(0))
        self.assertTrue(ok)
        self.assertEqual(calls, [["taskkill", "/PID", "99", "/T", "/F"]])
        proc2 = FakeProc(pid=100)
        self.assertTrue(pet.kill_process_tree(proc2, system="Linux"))
        self.assertTrue(proc2.terminated)
        # already dead / self are no-ops
        self.assertTrue(pet.kill_process_tree(FakeProc(returncode=0),
                                              system="Windows",
                                              runner=lambda *a, **k:
                                              Completed(1)))

    def test_listener_command(self):
        which = lambda name: "powershell.exe"  # noqa: E731
        argv = pet.wake_listener_command(which=which, test=True,
                                         parent_pid=123)
        self.assertEqual(argv[0], "powershell.exe")
        self.assertIn("-Test", argv)
        self.assertEqual(argv[-2:], ["-ParentPid", "123"])
        self.assertIsNone(pet.wake_listener_command(
            which=lambda name: None))


class TestListenerScript(unittest.TestCase):
    def test_ps1_contract_and_crlf(self):
        raw = (PET_DIR / "wake_listener.ps1").read_bytes()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))  # CRLF only
        text = raw.decode("ascii")
        for needle in ("InstalledRecognizers", "TwoLetterISOLanguageName",
                       "en-IN", "GrammarBuilder", "$builder.Culture",
                       "hey ultra", "hey ultron wake up",
                       "daddy is home", "daddys home",
                       "0.40", "READY:", "WAKE:", "ERROR:",
                       "NO_ENGLISH_RECOGNIZER", "MIC_UNAVAILABLE",
                       "wake.log", "listener-start", "listener-ready",
                       "listener-wake", "listener-error",
                       "listener-exit", "ParentPid", "TIMEOUT",
                       "SetInputToDefaultAudioDevice"):
            self.assertIn(needle, text, needle)
        # the old silent-failure settings must be gone
        self.assertNotIn("-ge 0.55", text)  # old floor, comments aside
        self.assertNotIn("New-Object System.Speech.Recognition."
                         "SpeechRecognitionEngine\r\n", text)


if __name__ == "__main__":
    unittest.main()
