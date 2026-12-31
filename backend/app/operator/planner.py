"""Planner: turns (goal + screenshot + history) into the next step.

A step is either one action (the original protocol, still fully
supported) or a small *batch* of actions that are safe to run back to
back without a fresh screenshot in between (click a search box, type,
press Enter). Batching is the main speed lever here: every vision
round-trip costs seconds, so predictable sequences should not each
need one. This is still a screenshot-step loop, not real-time control.

Real planning uses a vision model (brain.providers.vision_chat). The demo
planner is a fixed, clearly-labelled script used when demo=true or when no
provider is configured - it never pretends to be an AI.
"""
import json
import re

from .core import ACTIONS, APP_ALLOWLIST

PLANNER_ACTIONS = sorted(ACTIONS | {"done"})

SYSTEM_PROMPT = """You are ULTRON's computer operator. You control Sir's Windows PC \
from screenshots, one planned step at a time. You are careful and honest: \
never claim something happened unless the screenshot shows it.

Reply with STRICT JSON ONLY - no prose, no markdown fences. Either ONE action:
{"thought": "short reason", "action": "<action>", "params": {...}, "done": false, "summary": "", "narration": "clicking the search box"}
or a BATCH of 2-5 actions that need no fresh screenshot between them:
{"thought": "short reason", "actions": [{"action": "click", "params": {"x": 1, "y": 2}}, {"action": "type_text", "params": {"text": "cats"}}, {"action": "press_key", "params": {"key": "enter"}}], "done": false, "summary": "", "narration": "searching for cats"}

When the goal is fully achieved (or impossible), reply:
{"thought": "...", "action": "done", "params": {}, "done": true, "summary": "what was achieved"}

Rules:
- Coordinates are PIXELS in the screenshot image you were given (its width/height are stated). Click the centre of the target element.
- BATCH predictable sequences (click field -> type -> Enter; Ctrl+L -> type URL -> Enter; open_app -> wait -> type). Never batch a click/drag after open_app/open_url: the screen will have changed and your coordinates would be stale. Never batch screenshot/clipboard reads: you cannot see their results mid-batch. When unsure what the next screen looks like, send one action and look again.
- Prefer the KEYBOARD over mouse hunting: Ctrl+L (browser address bar), Ctrl+F (find in page), Ctrl+T (new tab), Tab/Shift+Tab + Enter to move through forms, Esc to close dialogs, Alt+Tab to switch windows. Keyboard steps are faster and do not depend on pixel-perfect coordinates.
- Prefer open_url / open_app over clicking through menus. For web searches go straight to the results URL: https://www.youtube.com/results?search_query=<query> or https://www.google.com/search?q=<query> (URL-encode the query) instead of opening the home page and hunting for its search box.
- After opening an app or page, include "wait" (1-3s) before typing into it.
- "narration" is one short present-tense phrase Sir will hear, e.g. "clicking the search box". No "Sir" in it; ULTRON adds that.
- Never type passwords or secrets. If a login/payment/delete confirmation appears, stop with done=true and explain in summary that Sir must do that part himself, addressing him as Sir.
- If you are told the screen did not change or an action repeated, do NOT repeat it: use a keyboard shortcut, different coordinates, a wait, or finish with done=true explaining the problem."""

_ACTION_SCHEMA = """Allowed actions and params:
- screenshot {} / screen_size {} (read-only; rarely needed, you already get a screenshot)
- mouse_move {x, y}
- click {x, y, button?: "left"|"right"|"middle", clicks?: 1-3}
- double_click {x, y} / right_click {x, y}
- drag {x1, y1, x2, y2, duration?: seconds}
- scroll {amount (positive=up, negative=down), x?, y?}
- type_text {text} (max 2000 chars)
- press_key {key} (e.g. enter, tab, esc, backspace, up, down, f5)
- hotkey {keys: [..]} (max 4, e.g. ["ctrl","s"])
- open_url {url} (http/https only)
- open_app {app} one of: %s
- wait {seconds} (max 30)
- clipboard_get {} / clipboard_set {text}""" % ", ".join(sorted(APP_ALLOWLIST))


def build_prompt(goal, history, shot_width, shot_height, feedback="",
                 notice=""):
    lines = [SYSTEM_PROMPT, "", _ACTION_SCHEMA, "",
             f"Goal: {goal}", "",
             f"Screenshot size: {shot_width}x{shot_height} pixels. "
             "Give coordinates in this pixel space."]
    if history:
        lines.append("")
        lines.append("Steps so far (most recent last):")
        for h in history[-8:]:
            lines.append(f"- {h}")
    if notice:
        lines.append("")
        lines.append(notice)
    if feedback:
        lines.append("")
        lines.append(f"Your previous reply was invalid: {feedback} "
                     "Reply again with strict JSON only.")
    lines.append("")
    lines.append("What is the next step (one action, or a safe batch)? "
                 "JSON only.")
    return "\n".join(lines)


def _extract_json_object(text):
    if not text or not isinstance(text, str):
        raise ValueError("Planner returned no text.")
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("Planner reply contained no JSON object.")
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cleaned[start:i + 1]
    raise ValueError("Planner reply JSON object was not closed.")


_COORD_KEYS = ("x", "y", "x1", "y1", "x2", "y2")


MAX_BATCH_ACTIONS = 5
# Actions whose result the planner needs to SEE before deciding the next
# move; batching them would run blind.
_NO_BATCH = {"done", "screenshot", "screen_size", "clipboard_get"}
# Coordinate actions are only valid against the screenshot they were
# planned from; after opening an app/page that screenshot is stale.
_COORD_ACTIONS = {"click", "double_click", "right_click", "drag",
                  "mouse_move"}


def _normalise_action(action, params):
    if not isinstance(action, str) or action.strip().lower() not in PLANNER_ACTIONS:
        raise ValueError(f"Planner action {action!r} is not allowed. "
                         f"Allowed: {PLANNER_ACTIONS}.")
    action = action.strip().lower()
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError("Planner 'params' must be an object.")
    params = dict(params)
    for key in _COORD_KEYS:
        if key in params and params[key] is not None:
            value = params[key]
            if isinstance(value, bool):
                raise ValueError(f"Planner param '{key}' must be a number.")
            try:
                params[key] = int(round(float(value)))
            except (TypeError, ValueError):
                raise ValueError(f"Planner param '{key}' must be a number, got {value!r}.")
    return action, params


def parse_plan(text):
    """Parse + validate a planner reply. Raises ValueError on anything invalid.

    Returns {thought, action, params, actions, done, summary, narration}
    where ``actions`` is always the full step as a list of
    {action, params} (length 1 for the original single-action protocol,
    so old planners/models keep working unchanged) and ``action``/
    ``params`` mirror its first entry. Coordinates are still in
    screenshot pixel space; the loop scales them to real screen coords.
    """
    raw = _extract_json_object(text)
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise ValueError(f"Planner reply was not valid JSON: {e}")
    if not isinstance(data, dict):
        raise ValueError("Planner reply must be a JSON object.")
    thought = str(data.get("thought") or "")[:1000]
    summary = str(data.get("summary") or "")[:2000]
    narration = str(data.get("narration") or "")[:200]
    done = bool(data.get("done"))

    raw_actions = data.get("actions")
    if raw_actions is not None:
        if done:
            raise ValueError("Planner batch cannot also be done; send the "
                             "batch first, then done on the next step.")
        if not isinstance(raw_actions, list) or not raw_actions:
            raise ValueError("Planner 'actions' must be a non-empty list.")
        if len(raw_actions) > MAX_BATCH_ACTIONS:
            raise ValueError(
                f"Planner batch has {len(raw_actions)} actions; "
                f"max is {MAX_BATCH_ACTIONS} per step.")
        actions = []
        opened = False
        for item in raw_actions:
            if not isinstance(item, dict):
                raise ValueError("Each batch entry must be an object "
                                 "{action, params}.")
            action, params = _normalise_action(item.get("action"),
                                               item.get("params", {}))
            if action in _NO_BATCH:
                raise ValueError(
                    f"Action '{action}' cannot be batched; send it alone "
                    "so its result can be seen before the next step.")
            if opened and action in _COORD_ACTIONS:
                raise ValueError(
                    f"Batch puts '{action}' after open_app/open_url; the "
                    "screenshot coordinates would be stale. End the batch "
                    "at the open (plus wait/type) and click next step.")
            if action in ("open_app", "open_url"):
                opened = True
            actions.append({"action": action, "params": params})
        return {"thought": thought, "action": actions[0]["action"],
                "params": actions[0]["params"], "actions": actions,
                "done": False, "summary": summary, "narration": narration}

    action, params = _normalise_action(data.get("action"),
                                       data.get("params", {}))
    done = done or action == "done"
    if done:
        action, params = "done", {}
    return {"thought": thought, "action": action, "params": params,
            "actions": [{"action": action, "params": params}],
            "done": done, "summary": summary, "narration": narration}


_ACTION_PHRASES = {
    "screenshot": "looking at the screen",
    "screen_size": "checking the screen size",
    "mouse_move": "moving the mouse",
    "click": "clicking",
    "double_click": "double-clicking",
    "right_click": "right-clicking",
    "drag": "dragging",
    "scroll": "scrolling",
    "type_text": "typing",
    "press_key": "pressing a key",
    "hotkey": "using a keyboard shortcut",
    "wait": "waiting a moment",
    "clipboard_get": "reading the clipboard",
    "clipboard_set": "copying text to the clipboard",
    "done": "finishing up",
}


def _phrase_for(action, params):
    p = params or {}
    if action == "open_app":
        return f"opening {p.get('app', 'the app')}"
    if action == "open_url":
        from urllib.parse import urlparse
        host = urlparse(str(p.get("url", ""))).netloc or "the website"
        return f"opening {host}"
    if action == "type_text":
        text = str(p.get("text", "")).strip()
        return f"typing '{text[:40]}'" if text else "typing"
    if action == "press_key":
        return f"pressing {p.get('key', 'a key')}"
    if action == "hotkey":
        keys = "+".join(str(k) for k in p.get("keys", []))
        return f"pressing {keys}" if keys else "using a keyboard shortcut"
    if action in ("click", "double_click", "right_click") \
            and p.get("x") is not None:
        return f"{_ACTION_PHRASES[action]} at ({p.get('x')}, {p.get('y')})"
    return _ACTION_PHRASES.get(action, action.replace("_", " "))


def narrate(step_idx, actions, thought="", narration=""):
    """'Step 2: clicking the search box, Sir.' for HUD/voice.

    Prefers the planner's own narration phrase, then a short thought,
    then a phrase built from the action(s). Always addresses Sir and
    never invents an outcome ("clicking", not "clicked successfully").
    """
    phrase = " ".join(str(narration or "").strip().strip(".").split())
    if not phrase:
        t = " ".join(str(thought or "").strip().split())
        # Demo/scripted thoughts and long reasoning are not narration.
        if t and len(t) <= 80 and "DEMO" not in t and "planner" not in t.lower():
            phrase = t.strip(".")
            phrase = phrase[0].lower() + phrase[1:] if phrase else phrase
    if not phrase:
        acts = actions or []
        if len(acts) == 1:
            phrase = _phrase_for(acts[0]["action"], acts[0].get("params"))
        elif acts:
            phrase = ", then ".join(
                _phrase_for(a["action"], a.get("params")) for a in acts)
        else:
            phrase = "working on it"
    phrase = phrase.rstrip(".")
    if not phrase.lower().endswith(", sir"):
        phrase += ", Sir"
    return f"Step {step_idx + 1}: {phrase}."


def scale_params(params, scale):
    """Screenshot-space coords -> real screen coords (divide by scale)."""
    if not scale or scale == 1.0:
        return dict(params or {})
    out = dict(params or {})
    for key in _COORD_KEYS:
        if isinstance(out.get(key), (int, float)):
            out[key] = int(round(out[key] / scale))
    return out


# ---------------------------------------------------------------- demo planner
def demo_plan(goal, step_index, screen_width=1280, screen_height=800):
    """Deterministic, labelled demo script (NOT an AI). step_index is 0-based."""
    goal_low = (goal or "").lower()
    if "notepad" in goal_low:
        script = [
            {"thought": "DEMO planner: opening Notepad (scripted, no AI).",
             "action": "open_app", "params": {"app": "notepad"},
             "done": False, "summary": ""},
            {"thought": "DEMO planner: waiting for Notepad to open.",
             "action": "wait", "params": {"seconds": 1},
             "done": False, "summary": ""},
            {"thought": "DEMO planner: typing a labelled demo sentence.",
             "action": "type_text",
             "params": {"text": "Hello Sir, this is ULTRON's DEMO operator "
                                "(scripted, no AI model was used)."},
             "done": False, "summary": ""},
            {"thought": "DEMO planner: script finished.",
             "action": "done", "params": {}, "done": True,
             "summary": "DEMO planner finished: opened Notepad and typed a demo "
                        "sentence. No AI model was used - download/start ULTRON "
                        "Brain (Chat + Vision) for real computer control."},
        ]
    else:
        script = [
            {"thought": "DEMO planner: taking a screenshot (scripted, no AI).",
             "action": "screenshot", "params": {}, "done": False, "summary": ""},
            {"thought": "DEMO planner: moving the mouse to the screen centre.",
             "action": "mouse_move",
             "params": {"x": screen_width // 2, "y": screen_height // 2},
             "done": False, "summary": ""},
            {"thought": "DEMO planner: waiting 1 second.",
             "action": "wait", "params": {"seconds": 1},
             "done": False, "summary": ""},
            {"thought": "DEMO planner: script finished.",
             "action": "done", "params": {}, "done": True,
             "summary": "DEMO planner finished: screenshot, mouse move and wait. "
                        "No AI model was used - download/start ULTRON Brain "
                        "(Chat + Vision) for real computer control."},
        ]
    if step_index >= len(script):
        plan = {"thought": "DEMO planner: script exhausted.", "action": "done",
                "params": {}, "done": True,
                "summary": "DEMO planner finished (script exhausted). No AI model was used."}
    else:
        plan = dict(script[step_index])
    plan["actions"] = [{"action": plan["action"], "params": plan["params"]}]
    plan.setdefault("narration", "")
    return plan
