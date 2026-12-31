"""Standalone pet animation tests: reactions, roaming, sprites, config.

No Tk window, no Windows, no microphone. The animator/roamer are pure
(callers pass monotonic time), sprite variants are checked as PIL
images, and pet integration runs on a bare UltronPet with stubs.
Runs under unittest or pytest:

    python -m unittest discover -s pet -p test_pet_anim.py
"""
import importlib.util
import json
import random
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PET_DIR = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "ultron_pet", PET_DIR / "ultron_pet.py")
pet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pet)

BOUNDS = (0, 0, 1200, 800)
WIN_W, WIN_H = 180, 280


class TestReactions(unittest.TestCase):
    def test_poke_jump_glow_and_occasional_sir_line(self):
        anim = pet.PetAnimator(now=100.0)
        self.assertIsNone(anim.trigger("poke", 100.0))
        frame = anim.tick(100.27)  # mid-jump
        self.assertEqual(frame.reaction, "poke")
        self.assertLess(frame.dy, -14)
        self.assertIn(frame.variant, ("poke", "glow"))
        self.assertGreater(frame.ring_scale, 1.05)
        self.assertIsNone(anim.trigger("poke", 101.0))
        line = anim.trigger("poke", 102.0)  # every 3rd poke answers
        self.assertIn("Sir", line)
        self.assertIsNone(anim.trigger("poke", 103.0))
        self.assertIsNone(anim.trigger("poke", 104.0))
        self.assertIn("Sir", anim.trigger("poke", 105.0))
        # reaction expires back to idle
        self.assertEqual(anim.tick(106.0).reaction, "idle")

    def test_hover_tilts_toward_cursor(self):
        anim = pet.PetAnimator(now=0.0)
        anim.set_hover(-0.9, 0.0, 0.0)
        frame = anim.tick(0.1)
        self.assertEqual((frame.reaction, frame.variant),
                         ("hover", "tilt_left_hard"))
        self.assertLess(frame.dx, 0)
        anim.set_hover(0.5, 0.0, 0.2)
        self.assertEqual(anim.tick(0.3).variant, "tilt_right")
        anim.set_hover(0.0, 0.0, 0.4)
        self.assertEqual(anim.tick(0.5).variant, "glow")
        anim.clear_hover()
        self.assertNotEqual(anim.tick(0.6).reaction, "hover")
        # hover values are clamped
        anim.set_hover(5.0, -5.0, 0.7)
        self.assertEqual(anim.hover, (1.0, -1.0))

    def test_drag_squash_then_landing_bounce(self):
        anim = pet.PetAnimator(now=100.0)
        anim.set_dragging(True, direction=-30, now=100.0)
        frame = anim.tick(100.1)
        self.assertEqual((frame.reaction, frame.variant),
                         ("dragging", "squash_left"))
        anim.set_dragging(True, direction=30, now=100.2)
        self.assertEqual(anim.tick(100.3).variant, "squash_right")
        anim.set_dragging(False, now=101.0)  # put down -> landing
        frame = anim.tick(101.1)
        self.assertEqual((frame.reaction, frame.variant),
                         ("landing", "squash"))
        frame = anim.tick(101.35)  # bounce back up
        self.assertEqual(frame.reaction, "landing")
        self.assertLess(frame.dy, -5)
        self.assertEqual(anim.tick(102.0).reaction, "idle")
        # releasing without a drag does not bounce
        anim.set_dragging(False, now=103.0)
        self.assertEqual(anim.tick(103.1).reaction, "idle")

    def test_thinking_faster_ring_and_bob(self):
        thinking = pet.PetAnimator(now=0.0)
        idle = pet.PetAnimator(now=0.0)
        ring_max = 0.0
        for i in range(1, 21):
            frame = thinking.tick(i * 0.1, base_state="thinking")
            idle.tick(i * 0.1, base_state="idle")
            ring_max = max(ring_max, frame.ring_scale)
            self.assertEqual(frame.reaction, "thinking")
        self.assertGreater(thinking.phase, idle.phase * 2)
        self.assertGreater(ring_max, 1.1)

    def test_speaking_bounces(self):
        anim = pet.PetAnimator(now=0.0)
        frames = [anim.tick(i * 0.05, base_state="speaking")
                  for i in range(1, 41)]
        self.assertTrue(all(f.reaction == "speaking" for f in frames))
        self.assertLess(min(f.dy for f in frames), -7)
        self.assertIn("stretch", [f.variant for f in frames])

    def test_wake_excited_jump_beats_poke(self):
        wake = pet.PetAnimator(now=0.0)
        wake.trigger("wake", 0.0)
        frame = wake.tick(0.225)  # first hop peak
        self.assertEqual(frame.reaction, "wake")
        self.assertLess(frame.dy, -22)  # higher than poke's -18
        self.assertIn(frame.variant, ("celebrate", "glow"))

    def test_celebrate_two_hops(self):
        anim = pet.PetAnimator(now=0.0)
        anim.trigger("celebrate", 0.0)
        self.assertLess(anim.tick(0.25).dy, -16)
        self.assertAlmostEqual(anim.tick(0.5).dy, 0.0, delta=1.5)
        self.assertLess(anim.tick(0.75).dy, -16)

    def test_error_shake_and_offline_droop(self):
        anim = pet.PetAnimator(now=0.0)
        anim.trigger("error", 0.0)
        early = anim.tick(0.04)
        later = anim.tick(0.225)
        self.assertEqual(early.variant, "droop")
        self.assertGreater(early.dx, 0)   # shake swings both ways
        self.assertLess(later.dx, 0)
        frame = anim.tick(2.0, base_state="offline")
        self.assertEqual((frame.reaction, frame.variant),
                         ("offline", "droop"))
        self.assertGreater(frame.dy, 0)   # drooped down, dim sprite

    def test_sleepy_after_long_idle_and_wake_on_cursor(self):
        anim = pet.PetAnimator(now=0.0)
        anim.note_cursor(100, 100, 100, 100, 0.0)  # parked near pet
        frame = anim.tick(pet.IDLE_SLEEP_SECONDS + 1)
        self.assertTrue(frame.sleepy)
        self.assertTrue(frame.zzz)
        self.assertEqual(frame.variant, "sleepy")
        self.assertIn("sleepy", frame.label_suffix)
        # parked cursor does not wake it; far cursor does not either
        self.assertFalse(anim.note_cursor(
            100, 100, 100, 100, pet.IDLE_SLEEP_SECONDS + 2))
        self.assertFalse(anim.note_cursor(
            900, 700, 100, 100, pet.IDLE_SLEEP_SECONDS + 3))
        self.assertTrue(anim.sleepy)
        # cursor moving near the pet wakes it
        self.assertTrue(anim.note_cursor(
            130, 110, 100, 100, pet.IDLE_SLEEP_SECONDS + 4))
        self.assertFalse(anim.sleepy)
        self.assertFalse(anim.tick(pet.IDLE_SLEEP_SECONDS + 5).zzz)

    def test_sleepy_wakes_on_command_and_entry_prevents_sleep(self):
        anim = pet.PetAnimator(now=0.0)
        self.assertTrue(anim.tick(500.0).sleepy)
        anim.note_activity(501.0)  # a command arrived
        self.assertFalse(anim.tick(501.1).sleepy)
        # command box open: never falls asleep mid-typing
        self.assertFalse(anim.tick(2000.0, prevent_sleep=True).sleepy)
        self.assertTrue(anim.tick(
            2000.0 + pet.IDLE_SLEEP_SECONDS + 1).sleepy)
        # busy states never sleep either
        self.assertFalse(anim.tick(5000.0, base_state="working").sleepy)

    def test_roaming_lean_and_idle_glance_and_brain_stopped(self):
        anim = pet.PetAnimator(now=100.0)
        anim.set_roaming(-1)
        frame = anim.tick(100.1)
        self.assertEqual((frame.reaction, frame.variant),
                         ("roaming", "roam_left"))
        anim.set_roaming(1)
        self.assertEqual(anim.tick(100.2).variant, "roam_right")
        # even offline, a roaming/hovered pet leans; droop is for still
        self.assertEqual(anim.tick(100.3, base_state="offline").variant,
                         "roam_right")
        anim.set_roaming(0)
        anim.set_hover(-0.5, 0.0, 100.4)
        self.assertEqual(anim.tick(100.5, base_state="offline").variant,
                         "tilt_left")
        anim.clear_hover()
        glance = pet.PetAnimator(now=13.8)
        self.assertEqual(glance.tick(13.8).variant, "tilt_left")
        dim = pet.PetAnimator(now=100.0)
        self.assertEqual(
            dim.tick(100.1, base_state="brain_stopped").variant, "dim")

    def test_unknown_and_cooldown_triggers_ignored(self):
        anim = pet.PetAnimator(now=0.0)
        self.assertIsNone(anim.trigger("dance", 0.0))
        anim.trigger("error", 0.0, cooldown=8.0)
        self.assertEqual(anim.tick(1.0).reaction, "idle")
        anim.trigger("error", 2.0, cooldown=8.0)  # inside cooldown
        self.assertEqual(anim.tick(2.1).reaction, "idle")
        anim.trigger("error", 9.0, cooldown=8.0)
        self.assertEqual(anim.tick(9.1).reaction, "error")


class TestRoamLogic(unittest.TestCase):
    def test_block_reasons(self):
        self.assertIsNone(pet.roam_block_reason())
        cases = [
            ({"enabled": False}, "disabled"),
            ({"entry_open": True}, "command-open"),
            ({"bubble_showing": True}, "bubble"),
            ({"dragging": True}, "dragging"),
            ({"operator_active": True}, "operator"),
            ({"seconds_since_wake": 3}, "just-woke"),
            ({"sleepy": True}, "sleepy"),
            ({"menu_open": True}, "menu"),
            ({"hovering": True}, "hovering"),
        ]
        for kwargs, reason in cases:
            self.assertEqual(pet.roam_block_reason(**kwargs), reason,
                             kwargs)
        # long enough after the wake phrase, roaming may resume
        self.assertIsNone(pet.roam_block_reason(
            seconds_since_wake=pet.WAKE_ROAM_PAUSE_SECONDS + 1))

    def test_clamp_position(self):
        self.assertEqual(
            pet.clamp_position(-50, 9999, WIN_W, WIN_H, BOUNDS),
            (8, 800 - WIN_H - 8))
        self.assertEqual(
            pet.clamp_position(500, 400, WIN_W, WIN_H, BOUNDS),
            (500, 400))
        # window bigger than bounds pins to the origin, never off-screen
        self.assertEqual(
            pet.clamp_position(50, 50, 2000, 900, BOUNDS), (8, 8))
        self.assertEqual(
            pet.clamp_position(100, 100, WIN_W, WIN_H, (1920, 0, 800, 600)),
            (1928, 100))

    def _simulate(self, roamer, x, y, seconds, **step_kwargs):
        positions, moving_flags, directions = [], [], set()
        t = 0.0
        while t < seconds:
            t += 0.1
            x, y, moving, direction = roamer.step(
                t, x, y, WIN_W, WIN_H, BOUNDS, **step_kwargs)
            positions.append((x, y))
            moving_flags.append(moving)
            if moving:
                directions.add(direction)
        return positions, moving_flags, directions

    def test_roam_stays_in_bounds_pauses_and_turns(self):
        roamer = pet.PetRoamer(now=0.0, rng=random.Random(7),
                               initial_pause=0.0)
        positions, moving, directions = self._simulate(
            roamer, 900, 500, 600)
        for x, y in positions:
            self.assertGreaterEqual(x, 8)
            self.assertLessEqual(x, 1200 - WIN_W - 8)
            self.assertGreaterEqual(y, 8)
            self.assertLessEqual(y, 800 - WIN_H - 8)
        self.assertIn(True, moving)    # it does wander
        self.assertIn(False, moving)   # and pauses between wanders
        self.assertEqual(directions, {-1, 1})  # turns around
        xs = [p[0] for p in positions]
        self.assertGreater(max(xs) - min(xs), 300)  # really travels
        # gentle speed: never more than speed*dt per tick
        steps = [abs(b[0] - a[0])
                 for a, b in zip(positions, positions[1:])]
        self.assertLessEqual(max(steps), roamer.speed * 0.1 + 0.01)

    def test_roam_turns_at_edges(self):
        right = pet.PetRoamer(now=0.0, rng=random.Random(1),
                              initial_pause=0.0)
        _, _, moving, direction = right.step(
            0.1, 1200 - WIN_W - 8, 500, WIN_W, WIN_H, BOUNDS)
        self.assertTrue(moving)
        self.assertEqual(direction, -1)
        left = pet.PetRoamer(now=0.0, rng=random.Random(1),
                             initial_pause=0.0)
        _, _, moving, direction = left.step(
            0.1, 8, 500, WIN_W, WIN_H, BOUNDS)
        self.assertTrue(moving)
        self.assertEqual(direction, 1)

    def test_roam_hard_block_cancels_and_pauses(self):
        roamer = pet.PetRoamer(now=0.0, rng=random.Random(3),
                               initial_pause=0.0)
        x, y, moving, _ = roamer.step(0.1, 600, 500, WIN_W, WIN_H,
                                      BOUNDS)
        self.assertTrue(moving)
        x2, _, moving, _ = roamer.step(0.2, x, y, WIN_W, WIN_H, BOUNDS,
                                       blocked=True)
        self.assertFalse(moving)
        self.assertEqual(x2, x)
        self.assertEqual(roamer.mode, "pause")
        self.assertGreaterEqual(roamer.until, 0.2 + 18)  # rests a while
        # still resting a few seconds later
        _, _, moving, _ = roamer.step(5.0, x, y, WIN_W, WIN_H, BOUNDS)
        self.assertFalse(moving)

    def test_roam_hover_soft_block_freezes_timer(self):
        roamer = pet.PetRoamer(now=0.0, rng=random.Random(3),
                               initial_pause=5.0)
        t = 0.0
        for _ in range(40):  # 4s of hovering, ticked like the real loop
            t += 0.1
            _, _, moving, _ = roamer.step(
                t, 600, 500, WIN_W, WIN_H, BOUNDS, soft_blocked=True)
            self.assertFalse(moving)
        # pause was frozen, not consumed: ~5s still to wait
        self.assertAlmostEqual(roamer.until - t, 5.0, delta=0.2)
        # once the cursor leaves, the original pause runs out
        _, _, moving, _ = roamer.step(t + 5.2, 600, 500, WIN_W, WIN_H,
                                      BOUNDS)
        self.assertTrue(moving)

    def test_roam_disabled_and_click_pause(self):
        roamer = pet.PetRoamer(now=0.0, rng=random.Random(3),
                               initial_pause=0.0)
        x, _, moving, _ = roamer.step(10.0, 600, 500, WIN_W, WIN_H,
                                      BOUNDS, enabled=False)
        self.assertEqual((x, moving), (600.0, False))
        roamer.pause_for(20, now=10.0)  # Sir clicked/dragged it
        _, _, moving, _ = roamer.step(25.0, 600, 500, WIN_W, WIN_H,
                                      BOUNDS)
        self.assertFalse(moving)

    def test_roam_never_yanks_from_second_monitor(self):
        roamer = pet.PetRoamer(now=0.0, rng=random.Random(3),
                               initial_pause=0.0)
        # centre far outside the primary work area: stay exactly put
        x, y, moving, _ = roamer.step(1.0, 2400, 500, WIN_W, WIN_H,
                                      BOUNDS)
        self.assertEqual((x, y, moving), (2400.0, 500.0, False))

    def test_roam_eases_partly_offscreen_pet_back_inside(self):
        roamer = pet.PetRoamer(now=0.0, rng=random.Random(3),
                               initial_pause=0.0)
        # centre inside, but right/bottom edges hanging off
        positions, _, _ = self._simulate(roamer, 1060, 600, 30)
        x, y = positions[-1]
        self.assertLessEqual(x, 1200 - WIN_W - 8)
        self.assertEqual(y, 800 - WIN_H - 8)

    def test_roam_tiny_work_area_stays_put(self):
        roamer = pet.PetRoamer(now=0.0, rng=random.Random(3),
                               initial_pause=0.0)
        x, _, moving, _ = roamer.step(1.0, 10, 10, WIN_W, WIN_H,
                                      (0, 0, 200, 300))
        self.assertEqual((x, moving), (10.0, False))


class TestConfig(unittest.TestCase):
    def test_roam_default_on_and_persistence(self):
        self.assertTrue(pet.DEFAULT_CONFIG["roam"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pet-config.json"
            # old config from before roam existed: defaults on
            path.write_text(json.dumps(
                {"voice_replies": False, "wake_listening": True}))
            config = pet.load_config(path)
            self.assertTrue(config["roam"])
            self.assertFalse(config["voice_replies"])
            self.assertTrue(config["wake_listening"])
            # turning roam off persists, other toggles survive
            config["roam"] = False
            self.assertTrue(pet.save_config(config, path))
            loaded = pet.load_config(path)
            self.assertFalse(loaded["roam"])
            self.assertFalse(loaded["voice_replies"])
            self.assertTrue(loaded["wake_listening"])
            # malformed values fall back to defaults, never crash
            path.write_text(json.dumps({"roam": "yes"}))
            self.assertTrue(pet.load_config(path)["roam"])
            path.write_text("not json")
            self.assertEqual(pet.load_config(path), pet.DEFAULT_CONFIG)


class TestSpriteVariants(unittest.TestCase):
    def _synthetic_base(self):
        from PIL import Image, ImageDraw
        base = Image.new("RGBA", (120, 160), (0, 0, 0, 0))
        draw = ImageDraw.Draw(base)
        draw.rounded_rectangle([30, 30, 90, 150], radius=18,
                               fill=(30, 30, 40, 255))
        draw.ellipse([38, 55, 58, 75], fill=(220, 30, 30, 255))  # left
        return base

    def _non_key_bbox(self, img):
        rgb = img.convert("RGB")
        pixels = rgb.load()
        xs, ys = [], []
        for yy in range(rgb.height):
            for xx in range(rgb.width):
                if pixels[xx, yy] != (255, 0, 255):
                    xs.append(xx)
                    ys.append(yy)
        return min(xs), min(ys), max(xs), max(ys)

    def _mean_brightness(self, img):
        vals = [sum(px) / 3 for px in img.convert("RGB").getdata()
                if px != (255, 0, 255)]
        return sum(vals) / len(vals)

    def test_variants_keyed_same_size_and_distinct(self):
        variants = pet.make_sprite_variants(self._synthetic_base())
        self.assertEqual(set(variants), set(pet.SPRITE_VARIANTS))
        self.assertEqual({v.size for v in variants.values()},
                         {(120, 160)})
        for name, img in variants.items():
            self.assertEqual(img.mode, "RGB", name)
            for corner in [(0, 0), (119, 0), (0, 159), (119, 159)]:
                self.assertEqual(img.getpixel(corner), (255, 0, 255),
                                 f"{name} {corner}")
        # tilt actually changes the picture
        self.assertNotEqual(variants["tilt_left"].tobytes(),
                            variants["normal"].tobytes())
        self.assertNotEqual(variants["tilt_left"].tobytes(),
                            variants["tilt_right"].tobytes())

    def test_flip_dim_glow_squash_stretch(self):
        variants = pet.make_sprite_variants(self._synthetic_base())

        def red_count(img, left_half):
            rgb = img.convert("RGB")
            half = rgb.width // 2
            box = (0, 0, half, rgb.height) if left_half else \
                (half, 0, rgb.width, rgb.height)
            return sum(1 for px in rgb.crop(box).getdata()
                       if px[0] > 180 and px[1] < 90 and px[2] < 90)

        self.assertGreater(red_count(variants["normal"], True),
                           red_count(variants["normal"], False))
        self.assertGreater(red_count(variants["flip"], False),
                           red_count(variants["flip"], True))
        self.assertGreater(red_count(variants["roam_left"], False),
                           red_count(variants["roam_left"], True))
        self.assertLess(self._mean_brightness(variants["dim"]),
                        self._mean_brightness(variants["normal"]))
        self.assertLess(self._mean_brightness(variants["sleepy"]),
                        self._mean_brightness(variants["normal"]))
        self.assertLess(self._mean_brightness(variants["droop"]),
                        self._mean_brightness(variants["normal"]))
        self.assertGreater(self._mean_brightness(variants["glow"]),
                           self._mean_brightness(variants["normal"]))
        normal_h = self._non_key_bbox(variants["normal"])
        squash_h = self._non_key_bbox(variants["squash"])
        stretch_h = self._non_key_bbox(variants["stretch"])
        self.assertLess(squash_h[3] - squash_h[1],
                        normal_h[3] - normal_h[1])
        self.assertGreater(stretch_h[3] - stretch_h[1],
                           normal_h[3] - normal_h[1])
        # feet stay planted through squash/stretch (1px fringe ok)
        self.assertAlmostEqual(squash_h[3], normal_h[3], delta=1)
        self.assertAlmostEqual(stretch_h[3], normal_h[3], delta=1)

    def test_real_asset_variants_and_padding(self):
        from PIL import Image
        img = Image.open(pet.ASSET_PATH).convert("RGBA")
        base = pet.padded_sprite_base(img, pet.UltronPet.PET_H)
        self.assertEqual(base.height, pet.UltronPet.PET_H)
        # headroom above the robot for jumps
        self.assertEqual(base.getpixel((base.width // 2, 2))[3], 0)
        variants = pet.make_sprite_variants(base)
        for name, variant in variants.items():
            self.assertEqual(variant.getpixel((0, 0)), (255, 0, 255),
                             name)
            self.assertNotEqual(
                variant.getpixel((variant.width // 2,
                                  variant.height // 3)),
                (255, 0, 255), name)


class FakeRoot:
    def __init__(self):
        self.jobs = []

    def after(self, ms, fn, *args):
        self.jobs.append((ms, fn, args))
        return f"job{len(self.jobs)}"

    def after_cancel(self, job):
        pass

    def winfo_x(self):
        return 900

    def winfo_y(self):
        return 500

    def winfo_screenwidth(self):
        return 1600

    def winfo_screenheight(self):
        return 900


def make_anim_pet():
    """Bare UltronPet (no Tk) with animator/roamer + recording stubs."""
    import time
    obj = object.__new__(pet.UltronPet)
    obj.root = FakeRoot()
    obj.config = {"voice_replies": True, "wake_listening": False,
                  "roam": True}
    obj.snapshot = {"health_ok": True, "brain_state": "running",
                    "brain": {}, "operator_active": False}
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
    obj._last_wake_at = None
    obj._animator = pet.PetAnimator(now=time.monotonic())
    obj._roamer = pet.PetRoamer(now=time.monotonic())
    obj.bubbles = []
    obj.spoken = []
    obj.entries = []
    obj._show_bubble = lambda text, seconds=None, kind="info": \
        obj.bubbles.append((text, kind))
    obj._speak = lambda text: obj.spoken.append(text)
    obj._refresh_menu_labels = lambda: None
    obj._toggle_entry = lambda show=None: obj.entries.append(show)
    obj.canvas = types.SimpleNamespace(cget=lambda key: "200")
    return obj


class TestPetIntegration(unittest.TestCase):
    def test_toggle_roam_persists_and_announces(self):
        obj = make_anim_pet()
        saved = []
        with mock.patch.object(
                pet, "save_config",
                lambda config, path=None: saved.append(dict(config))):
            obj._toggle_roam()
            self.assertFalse(obj.config["roam"])
            self.assertFalse(saved[-1]["roam"])
            self.assertIn("Roam off, Sir", obj.bubbles[-1][0])
            obj._toggle_roam()
            self.assertTrue(obj.config["roam"])
            self.assertTrue(saved[-1]["roam"])
            self.assertIn("Roam on, Sir", obj.bubbles[-1][0])

    def test_roam_menu_label(self):
        obj = make_anim_pet()
        labels = {}
        obj.menu = types.SimpleNamespace(
            entryconfigure=lambda idx, label: labels.update({idx: label}))
        obj._menu_idx = {"roam": 9}
        obj._refresh_menu_labels = pet.UltronPet._refresh_menu_labels
        obj.config["roam"] = False
        obj._refresh_menu_labels(obj)
        self.assertEqual(labels[9], "Roam: Off")
        obj.config["roam"] = True
        obj._refresh_menu_labels(obj)
        self.assertEqual(labels[9], "Roam: On")

    def test_handle_wake_jumps_and_pauses_roam(self):
        import time
        obj = make_anim_pet()
        obj._handle_wake("hey")
        self.assertEqual(obj._animator.reaction, "wake")
        self.assertIsNotNone(obj._last_wake_at)
        self.assertGreater(obj._roamer.until,
                           time.monotonic() + 15)
        self.assertEqual(obj.entries, [True])  # command box opens
        self.assertIn("Sir", obj.bubbles[-1][0])

    def test_reply_success_celebrates_error_droops(self):
        obj = make_anim_pet()
        obj.thinking = True
        obj._reply_done("Done, Sir.", success=True)
        self.assertEqual(obj._animator.reaction, "celebrate")
        self.assertFalse(obj.thinking)
        obj._reply_done("Backend offline, Sir.", success=False)
        self.assertEqual(obj._animator.reaction, "error")

    def test_no_speaking_bounce_when_voice_off(self):
        obj = make_anim_pet()
        obj.config["voice_replies"] = False
        obj._speak = lambda text: pet.UltronPet._speak(obj, text)
        obj._reply_done("Done, Sir.", success=True)
        self.assertEqual(obj.speaking_until, 0.0)
        self.assertNotEqual(obj.state, "speaking")

    def test_poke_press_occasional_bubble_never_over_reply(self):
        obj = make_anim_pet()
        event = types.SimpleNamespace(x_root=950, y_root=600)
        obj._on_press(event)
        obj._on_press(event)
        self.assertEqual(obj.bubbles, [])  # first pokes are silent
        obj._on_press(event)               # 3rd poke answers
        self.assertEqual(len(obj.bubbles), 1)
        self.assertIn("Sir", obj.bubbles[0][0])
        self.assertEqual(obj.bubbles[0][1], "poke")
        self.assertEqual(obj._animator.reaction, "poke")
        obj._bubble_shown = True           # a real reply is up
        for _ in range(3):
            obj._on_press(event)
        self.assertEqual(len(obj.bubbles), 1)  # not overwritten

    def test_drag_release_landing_and_hover(self):
        obj = make_anim_pet()
        obj._press = (950, 600, 900, 500)
        obj._dragged = True
        obj._animator.set_dragging(True, direction=40, now=0.0)
        obj._on_release(types.SimpleNamespace(x_root=990, y_root=600))
        self.assertEqual(obj._animator.reaction, "landing")
        self.assertIsNone(obj._press)
        # hover left of centre tilts left; leaving clears it
        obj._on_hover(types.SimpleNamespace(x=10, y=120))
        self.assertLess(obj._animator.hover[0], -0.7)
        obj._on_leave()
        self.assertIsNone(obj._animator.hover)

    def test_backend_drop_shakes_return_celebrates(self):
        obj = make_anim_pet()
        obj.snapshot = {"health_ok": False, "brain_state": None,
                        "brain": {}, "operator_active": False}
        obj._refresh_state()
        self.assertEqual(obj.state, "offline")
        self.assertEqual(obj._animator.reaction, "error")
        obj.snapshot = {"health_ok": True, "brain_state": "running",
                        "brain": {}, "operator_active": False}
        obj._refresh_state()
        self.assertEqual(obj.state, "idle")
        self.assertEqual(obj._animator.reaction, "celebrate")

    def test_work_area_fallback(self):
        # On Linux (tests) the fallback is the primary screen size;
        # the Windows SPI_GETWORKAREA path is exercised on Sir's PC.
        if pet.platform.system() != "Windows":
            self.assertEqual(pet.work_area_bounds(FakeRoot()),
                             (0, 0, 1600, 900))


if __name__ == "__main__":
    unittest.main()
