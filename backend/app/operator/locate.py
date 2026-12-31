"""Point-to + screen-explain (ULTRON v0.6.0).

Uses the existing Operator vision provider (brain.providers.vision_chat)
with a screenshot. Locate returns coordinates and optionally MOVES the
mouse only — it never clicks; clicking stays a separate command Sir
gives after seeing where the pointer landed.
"""
import json

from ..brain import local as local_brain
from ..brain import providers
from ..memory.store import effective_operator_provider
from . import core
from .planner import _extract_json_object


class LocateError(Exception):
    pass


def _vision(provider, model, prompt, shot, vision_fn=None):
    fn = vision_fn or providers.vision_chat
    return fn(provider, model, prompt, shot["image_base64"],
              shot.get("format", "jpeg"))


def locate_target(target, settings, move=False, vision_fn=None,
                  screenshot_fn=None, execute_fn=None):
    """Find ``target`` on screen -> {x, y, screen_x, screen_y,
    provider, model, thought, moved}. x/y are screenshot pixels,
    screen_x/screen_y are real screen pixels."""
    target = " ".join(str(target or "").strip().split())
    if not target:
        raise LocateError("Tell me what to point to, Sir.")
    provider = effective_operator_provider(settings)
    model = providers.effective_vision_model(
        provider, settings.get("vision_model", ""))
    if not providers.is_configured(provider):
        raise LocateError(
            f"The Operator vision provider ({provider}) is not "
            "configured, Sir, so I cannot see the screen to point. "
            "Start ULTRON Brain or set a provider key in Settings.")
    try:
        shot = (screenshot_fn or core.take_screenshot)()
    except core.OperatorUnavailable as e:
        raise LocateError(str(e))
    prompt = (
        f"Find this on the screenshot: {target}. The screenshot is "
        f"{shot['width']}x{shot['height']} pixels. Reply with STRICT "
        'JSON ONLY: {"x": <pixel>, "y": <pixel>, "thought": "short"} '
        "giving the centre of the element. If it is not visible, "
        'reply {"x": -1, "y": -1, "thought": "not visible"}.')
    try:
        reply = _vision(provider, model, prompt, shot, vision_fn)
        data = json.loads(_extract_json_object(reply))
        x, y = int(round(float(data["x"]))), int(round(float(data["y"])))
    except LocateError:
        raise
    except Exception as e:
        raise LocateError(
            f"I could not locate '{target}', Sir: {e}")
    if x < 0 or y < 0 or x >= shot["width"] or y >= shot["height"]:
        raise LocateError(
            f"I could not see '{target}' on the screen, Sir. "
            f"({str(data.get('thought') or 'not visible')[:120]})")
    scale = shot.get("scale") or 1.0
    screen_x = int(round(x / scale))
    screen_y = int(round(y / scale))
    moved = False
    if move:
        (execute_fn or core.execute_action)(
            "mouse_move", {"x": screen_x, "y": screen_y})
        moved = True
    return {"target": target, "x": x, "y": y,
            "screen_x": screen_x, "screen_y": screen_y,
            "provider": provider, "model": model,
            "thought": str(data.get("thought") or "")[:300],
            "moved": moved, "clicked": False}


def explain_screen(settings, vision_fn=None, screenshot_fn=None):
    """Describe the screen. Prefers the local brain when it is
    running (screenshot stays on the PC); otherwise the Operator
    provider, flagged cloud=True so the reply can warn Sir."""
    running = local_brain.manager.running_model()
    if running:
        provider, model, cloud = "ultron-brain", running, False
    else:
        provider = effective_operator_provider(settings)
        model = providers.effective_vision_model(
            provider, settings.get("vision_model", ""))
        cloud = providers.is_cloud_provider(provider)
        if not providers.is_configured(provider):
            raise LocateError(
                "I cannot see the screen yet, Sir: the local brain is "
                "not running and the Operator provider "
                f"({provider}) is not configured. Start ULTRON Brain "
                "on the Brain page, or set a provider in Settings.")
    try:
        shot = (screenshot_fn or core.take_screenshot)()
    except core.OperatorUnavailable as e:
        raise LocateError(str(e))
    prompt = ("Describe what is on this screen for Sir in 3-5 short "
              "sentences: the app/window, the main content, and "
              "anything needing attention. Address him as Sir. Do not "
              "invent text you cannot read.")
    try:
        text = _vision(provider, model, prompt, shot, vision_fn)
    except Exception as e:
        raise LocateError(f"I could not explain the screen, Sir: {e}")
    return {"explanation": str(text or "").strip(),
            "provider": provider, "model": model, "cloud": cloud}
