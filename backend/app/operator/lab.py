"""Safe Lab Mode (v0.6.1) — NOCA-inspired planner/executor/assessor dry-run.

Original ULTRON code inspired by NVIDIA NOCA's roles/approvals/recorded
runs. No VM/Docker: the executor here is SIMULATED — it never moves the
mouse, types, or launches anything. It produces a Lab Report so Sir can
see the plan, risks and approvals before choosing "Run for real"
(existing Ask-mode Operator).
"""
import re

from . import core

BLOCKED = re.compile(
    r"\b(delete|erase|format|wipe|password|otp|bank|payment|pay now|"
    r"checkout|send (?:the )?(?:message|email)|install|uninstall|"
    r"shutdown|restart pc)\b", re.I)
ASK = re.compile(
    r"\b(save|close|post|upload|download|login|sign in|buy|order|"
    r"move|rename)\b", re.I)
APPS = ["chrome", "edge", "notepad", "calculator", "paint",
        "explorer", "vs code", "vscode", "youtube", "google"]


def _step(idx, phase, action, params, thought):
    verdict = core.classify_action(action, params, thought)
    return {"idx": idx, "phase": phase, "action": action,
            "params": params, "thought": thought,
            "risk": verdict["risk"], "risk_reason": verdict["reason"],
            "simulated": True, "status": "simulated",
            "result": "Simulated only — nothing was executed."}


def plan_goal(goal):
    """Planner role: deterministic step plan from the goal words."""
    text = (goal or "").strip()
    low = text.lower()
    steps = [_step(1, "Plan", "screenshot", {},
                   "Look at the current screen before acting.")]
    idx = 2
    for app in APPS:
        if app in low:
            if app in ("youtube", "google"):
                steps.append(_step(idx, "Act", "open_url",
                                   {"url": f"https://www.{app}.com"},
                                   f"Open {app.title()} in the browser."))
            else:
                steps.append(_step(idx, "Act", "open_app",
                                   {"app": app.replace(" ", "")},
                                   f"Open {app.title()}."))
            idx += 1
            break
    m = re.search(r"(?:type|write|search(?: for)?)\s+(.+)", text, re.I)
    if m:
        steps.append(_step(idx, "Act", "type_text",
                           {"text": m.group(1).strip()[:200]},
                           "Type the requested text."))
        idx += 1
        steps.append(_step(idx, "Act", "press_key", {"key": "enter"},
                           "Confirm with Enter."))
        idx += 1
    if "scroll" in low:
        steps.append(_step(idx, "Act", "scroll",
                           {"direction": "down", "amount": 5},
                           "Scroll to see more."))
        idx += 1
    if len(steps) == 1:
        steps.append(_step(idx, "Act", "click", {},
                           "Click the control that matches the goal "
                           "(exact target chosen from the screenshot "
                           "in a real run)."))
        idx += 1
    steps.append(_step(idx, "Check", "screenshot", {},
                       "Assessor: verify the goal looks complete."))
    return steps


def assess_plan(goal, steps):
    """Assessor role: safety verdict for a simulated plan."""
    blocked = bool(BLOCKED.search(goal or ""))
    approvals = [s for s in steps if s["risk"] == "risky"]
    ask = bool(ASK.search(goal or "")) or bool(approvals)
    if blocked:
        verdict = "blocked"
        summary = ("Blocked in Safe Lab, Sir: this goal mentions a "
                   "destructive, payment, password, install or send "
                   "action. ULTRON will not run it without a fresh, "
                   "specific approval — and never types passwords.")
    elif ask:
        verdict = "ask-first"
        summary = ("Ask-first, Sir: the plan looks doable, but a real "
                   "run must pause for your approval on the risky "
                   "step(s) listed.")
    else:
        verdict = "safe-to-run"
        summary = ("Safe to run, Sir: no risky patterns found. A real "
                   "run still uses Ask mode and STOP stays available.")
    return {"verdict": verdict, "summary": summary,
            "approvals_needed": [
                {"idx": s["idx"], "action": s["action"],
                 "reason": s["risk_reason"]} for s in approvals],
            "roles": {"planner": "Proposed the steps from your goal.",
                      "executor": "Simulated only — mouse, keyboard "
                                  "and apps were NOT touched.",
                      "assessor": "Checked the plan against safety "
                                  "rules and the goal."}}


def lab_report(goal, planner=None):
    steps = planner(goal) if planner else plan_goal(goal)
    report = assess_plan(goal, steps)
    report.update({"goal": goal, "mode": "safe-lab", "dry_run": True,
                   "steps": steps,
                   "can_run_for_real": report["verdict"] != "blocked"})
    return report


def assess_run(run):
    """Assessor verdict for a recorded/finished Operator run."""
    status = (run or {}).get("status", "")
    steps = (run or {}).get("steps") or []
    errors = [s for s in steps if s.get("status") in ("error", "rejected")]
    if status == "completed" and not errors:
        verdict, note = "done", "Assessor: run completed with no step errors."
    elif status == "completed":
        verdict, note = "done-with-warnings", (
            f"Assessor: completed, but {len(errors)} step(s) had "
            "errors/rejections — check the replay.")
    elif status in ("failed", "stopped"):
        verdict, note = "not-done", (
            "Assessor: goal not confirmed done. "
            + ((run or {}).get("error") or "Run did not complete."))
    else:
        verdict, note = "in-progress", "Assessor: run is still in progress."
    return {"verdict": verdict, "note": note,
            "phases": ["Plan", "Act", "Check"]}


def parse_lab_command(text):
    """'lab mode. <goal>' / 'safe lab-la try pannu <goal>' -> goal."""
    t = (text or "").strip()
    m = re.match(r"(?i)(?:safe\s+)?lab(?:\s+mode)?\s*[:.\-]?\s+(.+)", t)
    if m:
        return m.group(1).strip()
    m = re.match(r"(?i)safe\s+lab(?:-la|-lae)?\s+try\s+pannu\s+(.+)", t)
    if m:
        return m.group(1).strip()
    m = re.match(r"(?i)(.+?)\s+safe\s+lab(?:-la)?\s+try\s+pannu\s*$", t)
    if m:
        return m.group(1).strip()
    return None


def parse_self_test(text):
    return bool(re.match(
        r"(?i)(self[\s-]?test|health\s+check|ellaam\s+ok\s*va|"
        r"system\s+check)\s*[.!?]*$", (text or "").strip()))


def self_test(db):
    """Safe checks only. Returns score card; never executes actions."""
    from sqlalchemy import text as sql_text
    from ..brain import local as local_brain, providers
    from ..config import PROJECT_ROOT, VERSION
    from ..core import actions
    from ..memory.store import current_settings
    checks = []
    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    add("Backend", True, f"ULTRON v{VERSION} responding.")
    try:
        db.execute(sql_text("SELECT 1")); add("Database", True, "SQLite OK.")
    except Exception as e:
        add("Database", False, str(e)[:120])
    settings = current_settings(db)
    brain = local_brain.manager.status()
    add("Local brain", brain["state"] in ("running", "downloaded", "stopped"),
        f"State: {brain['state']}"
        + (f" ({brain.get('running_model')})" if brain.get("running_model") else ""))
    prov = settings.get("provider", "")
    add("Chat provider", providers.is_configured(prov),
        f"{prov} configured." if providers.is_configured(prov)
        else f"{prov} not configured yet — Settings has setup helpers.")
    ok_cmd = actions.parse_open_command("chrome open pannu") is not None
    add("Tanglish commands", ok_cmd, "'chrome open pannu' parses." if ok_cmd else "Parser failed.")
    add("Safe Lab", lab_report("open chrome")["dry_run"], "Dry-run planner OK.")
    try:
        from ..opensky.manager import manager as opensky_manager
        st = opensky_manager.status(settings.get("active_engine", "ultron"))
        add("Opensky Skydive Mode", True,
            "Installed." if st.get("installed") else "Not installed (optional).")
    except Exception as e:
        add("Opensky Skydive Mode", False, str(e)[:120])
    try:
        from ..callme import service as callme_service
        st = callme_service.status(db)
        add("Call Me", True,
            "Key saved." if st.get("configured") else "Not set up (optional).")
    except Exception as e:
        add("Call Me", False, str(e)[:120])
    pet_pid = PROJECT_ROOT / "logs" / "pet.pid"
    add("Desktop pet", pet_pid.exists(),
        "Pet pid file present." if pet_pid.exists()
        else "Pet not running right now.")
    passed = sum(1 for c in checks if c["ok"])
    return {"checks": checks, "passed": passed, "total": len(checks),
            "score": f"{passed}/{len(checks)}",
            "summary": (f"Self test {passed}/{len(checks)}, Sir. "
                        "Optional items not set up yet are listed, "
                        "nothing was executed.")}
