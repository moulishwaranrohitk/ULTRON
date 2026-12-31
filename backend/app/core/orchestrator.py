"""Orchestrator: routes chat to assistant actions, the configured LLM,
or the local-demo brain.

Clear action commands ("open chrome", "remember ...", "create task ...",
"operator: <goal>") are handled by ULTRON itself before the language model
ever sees them, so ULTRON acts like a personal assistant instead of a
chatbot replying that it cannot open applications.
"""
import re

from ..brain import local as local_brain
from ..brain import providers
from ..brain.demo import demo_reply
from ..memory.store import (current_settings, effective_operator_provider,
                            list_memories, save_memory, set_setting)
from ..models import Conversation, Message, Task
from ..operator import core as operator_core
from ..security.permissions import audit
from . import actions, reminders as reminder_core, system_control, wake
from ..callme import service as callme_service
from ..callme.client import CallMeError
from ..opensky.manager import OpenskyError
from ..opensky.manager import manager as opensky_manager
from ..operator import locate as operator_locate


def _status_line(db, settings):
    total = db.query(Task).count()
    active = db.query(Task).filter(
        Task.status.in_(["Pending", "Planning", "Running", "Waiting for approval"])).count()
    configured = providers.is_configured(settings["provider"])
    return (f"backend ok, provider={settings['provider']}, model={settings['model']}, "
            f"provider_configured={configured}, mode={'llm' if configured else 'local-demo'}, "
            f"active_tasks={active}, total_tasks={total}, "
            f"workspace={settings['workspace_root']}")


def _brain_chat_state(settings):
    """None when Chat can really use the local brain, else a dict
    describing why not: not_downloaded | stopped | starting |
    model_mismatch. Only applies when Chat provider is ultron-brain."""
    if settings.get("provider") != "ultron-brain":
        return None
    mgr = local_brain.manager
    running = mgr.running_model()
    selected = settings.get("model") or local_brain.DEFAULT_MODEL_ID
    if running:
        if selected and selected != running:
            return {"state": "model_mismatch", "running_model": running,
                    "selected_model": selected}
        return None
    if getattr(mgr, "is_starting", lambda: False)():
        return {"state": "starting", "running_model": None,
                "selected_model": selected}
    if mgr.any_model_installed():
        return {"state": "stopped", "running_model": None,
                "selected_model": selected}
    return {"state": "not_downloaded", "running_model": None,
            "selected_model": selected}


def _gemini_operator_available(settings):
    return effective_operator_provider(settings) == "gemini" \
        and providers.is_configured("gemini")


def _brain_not_ready(settings, info, lang):
    """(reply, action_hint): exact press-this guidance in Sir's
    language. Chat is NEVER silently switched to cloud Gemini; when
    Gemini is configured for the Operator, that choice is offered
    explicitly in the text and in action_hint.choices."""
    state = info["state"]
    selected = info["selected_model"]
    running = info["running_model"]
    gemini = _gemini_operator_available(settings)
    choices = {
        "not_downloaded": ["download_and_start_brain"],
        "stopped": ["start_brain"],
        "starting": ["wait_for_brain"],
        "model_mismatch": ["use_running_brain", "start_selected_brain"],
    }[state]
    if gemini:
        choices = choices + ["switch_chat_to_gemini"]
    endpoint = {
        "not_downloaded": "/api/brain/download-and-start",
        "stopped": "/api/brain/start",
        "starting": "/api/brain/status",
        "model_mismatch": "/api/brain/use",
    }[state]
    hint = {"type": f"brain_{state}", "brain_state": state,
            "provider": "ultron-brain", "model": selected,
            "running_model": running, "endpoint": endpoint,
            "model_id": running if state == "model_mismatch" else selected,
            "gemini_available": gemini,
            "operator_provider": effective_operator_provider(settings),
            "choices": choices}
    autostart = settings.get("brain_autostart", True)
    if lang == "tanglish":
        if state == "not_downloaded":
            reply = ("Sir, en local brain innum download aagala, adhanaala "
                     "idha unmaiya answer panna mudiyaadhu — idhu "
                     "local-demo mode, real AI illa. Idha press pannunga: "
                     "Brain page open panni 'Download + Start' press "
                     "pannunga (one-time download). 'Running' nu vandha "
                     "apram marupadiyum kelunga. Adhuvaraikkum 'open "
                     "chrome', 'chrome open pannu', nyabagam vechuko, "
                     "wake phrases ellaame unmaiya seiven.")
        elif state == "stopped":
            reply = ("Sir, local brain download aagiruku aana start "
                     "aagala, adhanaala real AI answer panna mudiyaadhu "
                     "(local-demo mode). Idha press pannunga: Brain "
                     "page -> 'Start'. 'Running' vandha apram kelunga.")
            if autostart:
                reply += (" Brain auto-start ON dhaan iruku, adutha "
                          "backend start-la adhuve start aagum; ippo "
                          "Start press pannunga.")
        elif state == "starting":
            reply = ("Sir, local brain ippo load aagitu iruku. Brain "
                     "page-la green 'Running' badge varra varaikkum konjam "
                     "wait pannunga, apram marupadiyum kelunga.")
        else:
            reply = (f"Sir, brain '{running}' run aagitu iruku, aana "
                     f"Settings '{selected}' select panniruku. Brain "
                     f"page-la '{running}' mela 'Use for Chat' press "
                     f"pannunga, illana '{selected}' Start pannunga.")
        if gemini:
            reply += (" Gemini Operator-ku mattum dhaan set aagiruku; "
                      "Chat-a naan cloud-ku maathala. Chat-um Gemini-la "
                      "venumna: Settings -> Chat provider -> Google "
                      "Gemini -> Save.")
    elif lang == "ta":
        if state == "not_downloaded":
            reply = ("Sir, என் local brain இன்னும் download ஆகவில்லை, "
                     "அதனால் இதற்கு உண்மையாக பதில் சொல்ல முடியாது — இது "
                     "local-demo mode, real AI இல்லை. இதை அழுத்துங்கள்: "
                     "Brain page-ஐத் திறந்து 'Download + Start' அழுத்துங்கள் "
                     "(one-time download). 'Running' என்று வந்த பிறகு "
                     "மீண்டும் கேளுங்கள். அதுவரை 'open chrome', நினைவில் "
                     "வை, wake phrases எல்லாம் உண்மையாகச் செய்வேன்.")
        elif state == "stopped":
            reply = ("Sir, local brain download ஆகியிருக்கிறது ஆனால் "
                     "start ஆகவில்லை, அதனால் real AI பதில் சொல்ல "
                     "முடியாது (local-demo mode). இதை அழுத்துங்கள்: "
                     "Brain page -> 'Start'. 'Running' வந்த பிறகு "
                     "கேளுங்கள்.")
        elif state == "starting":
            reply = ("Sir, local brain இப்போது load ஆகிக்கொண்டிருக்கிறது. "
                     "Brain page-இல் green 'Running' badge வரும் வரை "
                     "கொஞ்சம் wait பண்ணுங்கள், பிறகு மீண்டும் கேளுங்கள்.")
        else:
            reply = (f"Sir, brain '{running}' run ஆகிக்கொண்டிருக்கிறது, "
                     f"ஆனால் Settings '{selected}' select "
                     f"செய்திருக்கிறது. Brain page-இல் '{running}' மீது "
                     f"'Use for Chat' அழுத்துங்கள், அல்லது '{selected}' "
                     "Start செய்யுங்கள்.")
        if gemini:
            reply += (" Gemini Operator-க்கு மட்டும்தான் set "
                      "ஆகியிருக்கிறது; Chat-ஐ நான் cloud-க்கு "
                      "மாற்றவில்லை. Chat-உம் Gemini-இல் வேண்டுமானால்: "
                      "Settings -> Chat provider -> Google Gemini -> Save.")
    else:
        if state == "not_downloaded":
            reply = ("Sir, my local brain is not downloaded yet, so I "
                     "can't truly answer that yet — this is local-demo "
                     "mode, not the real AI. Press this: open the Brain "
                     "page and press 'Download + Start' (one-time "
                     "download). When it says Running, ask me again. "
                     "Meanwhile I can still really do 'open chrome', "
                     "'chrome open pannu', remember/recall and wake "
                     "phrases.")
        elif state == "stopped":
            reply = ("Sir, the local brain is downloaded but not "
                     "started, so I can't give a real AI answer yet "
                     "(local-demo mode). Press this: Brain page -> "
                     "'Start'. When it says Running, ask me again.")
            if autostart:
                reply += (" Brain auto-start is ON, so it will start "
                          "itself on the next backend start; press "
                          "Start now for this session.")
        elif state == "starting":
            reply = ("Sir, the local brain is still loading into "
                     "memory. Wait for the green Running badge on the "
                     "Brain page, then ask me again.")
        else:
            reply = (f"Sir, the brain is running '{running}' but "
                     f"Settings selects '{selected}'. On the Brain "
                     f"page press 'Use for Chat' on {running}, or "
                     f"start {selected} instead.")
        if gemini:
            reply += (" Gemini is set for the Operator only; I have "
                      "NOT switched Chat to the cloud. If you want "
                      "Chat on Gemini too: Settings -> Chat provider "
                      "-> Google Gemini -> Save.")
    return reply, hint


_DEMO_ANSWERABLE_RE = re.compile(
    r"(?i)(\btime\b|\bdate\b|what day|^\s*(help|\?|commands)\s*$|"
    r"what can you do|\bstatus\b|thank)")


def chat(db, message, conversation_id=None):
    settings = current_settings(db)
    provider, model = settings["provider"], settings["model"]
    configured = providers.is_configured(provider)
    mode = "llm" if configured else "local-demo"
    action_hint = None

    conv = db.get(Conversation, conversation_id) if conversation_id else None
    if conv is None:
        conv = Conversation(title=message.strip()[:60] or "New conversation")
        db.add(conv)
        db.commit()
        db.refresh(conv)
    db.add(Message(conversation_id=conv.id, role="user", content=message))
    db.commit()

    # Deterministic assistant commands run FIRST, before any LLM, so
    # they work with the brain stopped/not downloaded and with every
    # chat provider. Wake phrase + a real question ("Hey Ultron, what
    # is...") answers the question with the brain/demo, prefixed with
    # the wake acknowledgement; wake + action is handled inside
    # _assistant_action.
    wake_hit = wake.match_wake(message)
    wake_prefix = ""
    effective = message
    if wake_hit and wake_hit["command"] and \
            _assistant_action(db, wake_hit["command"], settings,
                              dry_run=True) is None:
        effective = wake_hit["command"]
        wake_prefix = wake.wake_reply(wake_hit["kind"]) + " "

    action_reply = _assistant_action(db, effective, settings) \
        if not wake_prefix else None
    lang = actions.detect_language(effective)
    brain_info = _brain_chat_state(settings)
    if action_reply is not None:
        reply = action_reply
        mode = "assistant-action"
    elif brain_info is not None:
        # Local brain selected but not usable: exact press-this
        # guidance, clearly labelled demo, never a silent cloud switch.
        guidance, action_hint = _brain_not_ready(settings, brain_info, lang)
        mode = "local-demo"
        if _DEMO_ANSWERABLE_RE.search(effective.strip()):
            reply = _demo_side_effects(db, effective, settings)
            if "local-demo" not in reply:
                reply = reply + "\n" + guidance
        else:
            reply = guidance
    elif configured:
        history = [{"role": m.role, "content": m.content} for m in conv.messages][-20:]
        if wake_prefix:
            history = history[:-1] + [{"role": "user", "content": effective}]
        try:
            reply = providers.chat_llm(provider, model, history)
        except providers.ProviderError as e:
            if provider == "gemini":
                hint = providers.gemini_error_hint(e, model)
                action_hint = {"type": "gemini_error",
                               "endpoint": "/api/settings/test-gemini",
                               "choices": ["test_gemini"]}
            elif providers.is_cloud_provider(provider):
                hint = providers.provider_error_hint(provider, e, model)
                action_hint = {"type": "provider_error",
                               "provider": provider,
                               "endpoint": "/api/settings/test-provider",
                               "choices": ["test_provider"]}
            elif provider == "ultron-brain":
                hint = ("Open the ULTRON Brain page to download/start "
                        "the built-in brain, or switch provider in "
                        "Settings, Sir.")
            else:
                hint = ("Check your API key in backend/.env and your "
                        "internet connection, or switch provider in "
                        "Settings, Sir.")
            reply = (f"I couldn't get a reply from {provider} ({model}), "
                     f"Sir: {e}\n{hint}")
    else:
        reply = _demo_side_effects(db, effective, settings)
        action_hint = {"type": "provider_not_configured",
                       "provider": provider,
                       "choices": ["download_and_start_brain",
                                   "configure_provider"]}
    if wake_prefix and not reply.startswith(wake_prefix.strip()):
        reply = wake_prefix + reply

    db.add(Message(conversation_id=conv.id, role="assistant", content=reply))
    db.commit()
    audit(db, "chat", f"conv={conv.id} mode={mode} provider={provider}")
    return {"reply": reply, "conversation_id": conv.id,
            "provider": provider, "model": model, "mode": mode,
            "action_hint": action_hint}


# Remember/recall in English, Tanglish and Tamil script.
_REMEMBER_RES = [
    re.compile(r"(?i)remember(?: that)?\s+(.+)"),
    re.compile(r"(?i)(?:nyabagam|nyabagathula)\s+vechu(?:ko|konga)\s*[:,-]?\s*(.+)"),
    re.compile(r"(?i)(.+?)\s+nyabagam\s+vechu(?:ko|konga)[.!]*$"),
    re.compile(r"(?:நினைவில்\s+வை|ஞாபகம்\s+வெச்சுக்கோ|ஞாபகம்\s+வை)"
               r"\s*[:,-]?\s*(.+)"),
    re.compile(r"(.+?)\s+(?:நினைவில்\s+வை|ஞாபகம்\s+வெச்சுக்கோ)[.!]*$"),
]
_RECALL_RE = re.compile(
    r"(?i)^(what do you remember( about me)?|enna nyabagam iru(?:ku|kku)|"
    r"nyabagam iruka|என்ன நினைவில் இருக்கு|ஞாபகம் இருக்கா|"
    r"என்ன ஞாபகம் இருக்கு)[?.!]*$")


def _remember_fact(text):
    for rx in _REMEMBER_RES:
        m = rx.match(text.strip())
        if m and m.group(1).strip():
            return m.group(1).strip()
    return None


def _save_fact(db, fact, lang="en"):
    if " is " in fact:
        key, value = fact.split(" is ", 1)
    elif " enna " in fact.lower():
        key, value = fact.lower().split(" enna ", 1)
        key, value = key.strip(), value.strip()
    else:
        key, value = " ".join(fact.split()[:3]), fact
    save_memory(db, key.strip(), value.strip())
    audit(db, "memory.save", f"{key.strip()}={value.strip()}")
    if lang == "tanglish":
        return (f"Nyabagam vechutten, Sir: {key.strip()} = {value.strip()}. "
                "'Enna nyabagam iruku' nu eppo venalum kelunga.")
    if lang == "ta":
        return (f"நினைவில் வைத்துவிட்டேன், Sir: {key.strip()} = "
                f"{value.strip()}.")
    return (f"Saved to memory, Sir: {key.strip()} = {value.strip()}. "
            "Ask 'what do you remember' anytime.")


def _recall_reply(db, lang="en"):
    memories = list_memories(db)
    if not memories:
        if lang == "tanglish":
            return ("Innum edhuvum nyabagam vekkala, Sir. "
                    "'Nyabagam vechuko ...' nu sollunga, vechukkuren.")
        if lang == "ta":
            return ("இன்னும் எதுவும் நினைவில் வைக்கவில்லை, Sir. "
                    "'நினைவில் வை ...' என்று சொல்லுங்கள்.")
        return ("I don't have anything saved about you yet, Sir. "
                "Tell me 'remember ...' and I will keep it.")
    lines = "\n".join(f"- {m.key}: {m.value}" for m in memories)
    if lang == "tanglish":
        return f"Enakku nyabagam irukardhu, Sir:\n{lines}"
    if lang == "ta":
        return f"எனக்கு நினைவில் இருப்பது, Sir:\n{lines}"
    return f"Here is what I remember, Sir:\n{lines}"


def _demo_side_effects(db, message, settings):
    text = message.strip()
    lang = actions.detect_language(text)
    fact = _remember_fact(text)
    if fact:
        return _save_fact(db, fact, lang)
    task_m = re.match(r"(?i)create (?:a )?task[:\s]+(.+)", text)
    if task_m:
        from ..tasks.engine import create_task
        title = task_m.group(1).strip()
        task = create_task(db, title=title, agent="general")
        return (f"Created task #{task.id} '{task.title}', Sir — "
                f"status: {task.status}."
                + (f"\n{task.result}" if task.result else ""))
    return demo_reply(text, memories=list_memories(db),
                      status_line=_status_line(db, settings))


_GREETING_RE = re.compile(
    r"(?i)^(hi|hello|hey|vanakkam|வணக்கம்)( sir| ultron)?[.!]*$|"
    r"^(eppadi|epadi) iru(keenga|kkinga|ka|kka)( sir)?[?!.]*$|"
    r"^எப்படி இருக்க(ீங்க|ிறீர்கள்)( Sir)?[?!.]*$")



def _direct_action_reply(db, direct, lang):
    """Execute a deterministic direct action (search/play/notepad-type)
    through the allowlisted operator primitives. No vision, no LLM.
    Replies are honest about what actually happened: 'play' opens
    YouTube search results, it does not claim playback started."""
    steps = actions.direct_action_steps(direct)
    # Risky dictated text (password/delete/...) is not typed blindly
    # from chat; the Operator approval flow handles it.
    for action, params in steps:
        if operator_core.classify_action(action, params)["risk"] == "risky":
            return None
    try:
        for action, params in steps:
            operator_core.execute_action(action, params)
    except Exception as e:
        audit(db, "chat.direct_failed", f"{direct['kind']}: {e}")
        operator_core.log_action(db, steps[0][0], steps[0][1],
                                 "safe", "error", str(e))
        if lang == "tanglish":
            return (f"Adha seiya mudiyala, Sir — {e} "
                    "Operator page-la try panni paarunga.")
        return (f"I couldn't do that, Sir — {e} "
                "Try it from the Operator page so you can approve "
                "each step.")
    audit(db, "chat.direct", direct["kind"])
    for action, params in steps:
        logged = ({"chars": len(params.get("text", ""))}
                  if action == "type_text" else params)
        operator_core.log_action(db, action, logged, "safe", "executed",
                                 direct["kind"])
    if direct["kind"] == "notepad_type":
        if lang == "tanglish":
            return "Notepad open panni type pannitten, Sir."
        if lang == "ta":
            return "Notepad திறந்து type செய்துவிட்டேன், Sir."
        return "Opened Notepad and typed that for you, Sir."
    if direct["kind"] == "play":
        if lang == "tanglish":
            return (f"YouTube-la '{direct['query']}' search results "
                    "open pannitten, Sir — vendiya video-va tap pannunga.")
        return (f"YouTube search results for '{direct['query']}' are "
                "open, Sir — tap the video you want and it will play.")
    if lang == "tanglish":
        return (f"{direct['display']}-la '{direct['query']}' results "
                "open pannitten, Sir.")
    if lang == "ta":
        return f"{direct['display']}-இல் '{direct['query']}' results திறந்துவிட்டேன், Sir."
    return f"{direct['display']} results for '{direct['query']}' are open, Sir."


def _assistant_action(db, message, settings, dry_run=False):
    """Handle clear assistant commands. Returns reply text or None.

    None means: not an action command, let the LLM / demo brain answer.
    Replies address him as Sir, in the language he used (English /
    Tanglish / Tamil) for the deterministic commands.
    """
    text = message.strip()
    lang = actions.detect_language(text)

    # Wake phrases: "Hey Ultron", "Daddy is home", optionally + command.
    wake_hit = wake.match_wake(text)
    if wake_hit:
        if dry_run:
            return "action"
        audit(db, "chat.wake", wake_hit["kind"])
        reply = wake.wake_reply(wake_hit["kind"])
        command = wake_hit["command"]
        if command:
            follow = _assistant_action(db, command, settings)
            if follow is not None:
                return f"{reply} {follow}"
            return (f"{reply} I heard '{command}' — give me that as a "
                    "normal message and I will handle it, Sir.")
        if wake_hit["kind"] == "home":
            return reply + " What shall I do first, Sir?"
        return reply + " What shall I do, Sir?"

    # Greetings get a deterministic Sir reply in Sir's language, with
    # or without a brain connected.
    if _GREETING_RE.match(text):
        if dry_run:
            return "action"
        if lang == "tanglish":
            return ("Vanakkam, Sir. Nalla irukken. "
                    "Enna seiyanum, sollunga.")
        if lang == "ta":
            return ("வணக்கம், Sir. நன்றாக இருக்கிறேன். "
                    "என்ன செய்ய வேண்டும், சொல்லுங்கள்.")
        return "Hello, Sir. At your service — what shall I do?"

    # --- v0.6.0 deterministic commands (before LLM/direct/open) ---
    if dry_run and _pending_confirm["command"] is not None and (
            actions._norm(text) in _CONFIRM_EXACT
            or actions._norm(text).startswith("confirm")):
        return "action"
    confirmed = None if dry_run else _take_confirm(text)
    if confirmed is not None:
        if confirmed["type"] == "lock":
            try:
                reply = system_control.lock_pc()
            except system_control.SystemControlError as e:
                return str(e)
            audit(db, "chat.lock", "")
            return reply
        return _execute_local(db, confirmed["cmd"], lang)

    switch = actions.parse_switch_command(text)
    if switch is not None:
        return "action" if dry_run else _switch_reply(
            db, switch["engine"], lang)


    from ..operator import lab as _lab
    if _lab.parse_self_test(text):
        if dry_run:
            return "action"
        result = _lab.self_test(db)
        lines = [result["summary"]] + [
            f"{'✓' if c['ok'] else '○'} {c['name']}: {c['detail']}"
            for c in result["checks"]]
        return "\n".join(lines)
    lab_goal = _lab.parse_lab_command(text)
    if lab_goal is not None:
        if dry_run:
            return "action"
        report = _lab.lab_report(lab_goal)
        audit(db, "chat.lab", f"verdict={report['verdict']}")
        steps = "\n".join(
            f"{s['idx']}. [{s['phase']}] {s['thought']}"
            for s in report["steps"])
        return (f"Safe Lab report, Sir — dry-run only, nothing was "
                f"executed.\nGoal: {lab_goal}\n{steps}\n"
                f"Verdict: {report['verdict']}. {report['summary']}"
                + ("\nSay 'pilot mode. " + lab_goal + "' to run it "
                   "for real in Ask mode."
                   if report["can_run_for_real"] else ""))

    builder_cmd = actions.parse_builder_command(text)
    if builder_cmd is not None:
        if dry_run:
            return "action"
        from ..builder import core as _builder
        try:
            built = _builder.create_project(
                builder_cmd["template"], builder_cmd["name"], confirm=True)
        except _builder.BuilderError as e:
            return str(e)
        audit(db, "chat.builder", f"slug={built['slug']}")
        ok = built["check"]["ok"]
        if lang == "tanglish":
            return (f"Done, Sir. '{built['name']}' website create "
                    f"panniten — folder: {built['folder']}. "
                    f"Check {'pass' if ok else 'issues iruku'}; "
                    "Projects page > Builder-la Preview paakalam.")
        return (f"Done, Sir. I built '{built['name']}' in "
                f"{built['folder']} and its check "
                f"{'passed' if ok else 'found issues'}. "
                "Open Projects > Builder to preview it.")

    pilot = actions.parse_pilot_command(text)
    if pilot is not None:
        if dry_run:
            return "action"
        try:
            from ..operator import loop as operator_loop
            run = operator_loop.start_run(db, pilot["goal"], mode="ask")
        except Exception as e:
            return (f"Pilot mode start panna mudiyala, Sir: {e}"
                    if lang == "tanglish" else
                    f"I couldn't start Pilot mode, Sir: {e}")
        audit(db, "chat.pilot", f"run={run.id}")
        return (f"Pilot mode on, Sir. Operator run #{run.id} started "
                f"in Ask mode for: {pilot['goal']}\nWatch the "
                "Operator page and approve anything risky.")

    if actions.parse_morning_brief(text):
        return "action" if dry_run else _morning_brief(db, settings, lang)

    reminder = reminder_core.parse_reminder_command(text)
    if reminder is not None:
        return "action" if dry_run else _reminder_reply(db, reminder, lang)

    callme = actions.parse_callme_command(text)
    if callme is not None:
        return "action" if dry_run else _callme_reply(db, callme, lang)

    instant = actions.parse_instant_command(text)
    if instant is not None:
        return "action" if dry_run else _instant_reply(
            db, instant, text, settings, lang)

    if actions.parse_screen_explain(text):
        return "action" if dry_run else _screen_explain_reply(
            db, settings, lang)

    point = actions.parse_point_command(text)
    if point is not None:
        return "action" if dry_run else _point_reply(
            db, point["target"], settings, lang)

    # Explicit computer goal: "operator: open notepad and type hello"
    op_m = re.match(r"(?i)(?:operator|do on my computer|computer)[:\s]+(.+)", text)
    if op_m and text.lower().startswith(("operator", "do on my computer")):
        if dry_run:
            return "action"
        goal = op_m.group(1).strip()
        try:
            from ..operator import loop as operator_loop
            run = operator_loop.start_run(db, goal, mode="ask")
        except Exception as e:
            return (f"I couldn't start the Operator for that goal, Sir: {e}\n"
                    "Open the Operator page to check the screen controls, "
                    "then give the goal there.")
        audit(db, "chat.operator", f"run={run.id} goal={goal[:120]}")
        return (f"On it, Sir. Operator run #{run.id} started in Ask mode "
                f"for: {goal}\nOpen the Operator page to watch each step "
                "and approve anything risky. Press STOP there anytime.")

    # Deterministic direct actions first (search/play/notepad-type):
    # fully determined by the words, so no vision/LLM round-trip.
    direct = actions.parse_direct_action(text)
    if direct is not None:
        if dry_run:
            return "action"
        reply = _direct_action_reply(db, direct, lang)
        if reply is not None:
            return reply
        # Risky dictated text: fall through to the Operator guidance
        # below via the open-command path is wrong, so say it plainly.
        return ("That text looks sensitive, Sir, so I won't type it "
                "without approval. Say 'operator: " + text + "' and "
                "approve the step on the Operator page.")

    local = actions.parse_local_command(text)
    if local is not None:
        return "action" if dry_run else _local_command_reply(
            db, local, text, settings, lang)

    # Open app / website commands (English, Tanglish, Tamil).
    parsed = actions.parse_open_command(text)
    if parsed is not None:
        kind, value, display = parsed
        if kind == "app":
            if dry_run:
                return "action"
            try:
                name = actions.launch_app(value)
            except actions.ActionError as e:
                audit(db, "chat.open_app_failed",
                      f"{value}: {getattr(e, 'detail', e)}")
                operator_core.log_action(
                    db, "open_app", {"app": value}, "safe", "error",
                    getattr(e, "detail", str(e)))
                return actions.launch_failure_reply(e, lang)
            audit(db, "chat.open_app", value)
            operator_core.log_action(db, "open_app", {"app": value},
                                     "safe", "executed", name)
            if lang == "tanglish":
                return f"{name} open pandren, Sir."
            if lang == "ta":
                return f"{name} திறக்கிறேன், Sir."
            return f"Opening {name}, Sir."
        if kind == "url":
            if dry_run:
                return "action"
            try:
                actions.open_url(value)
            except actions.ActionError as e:
                audit(db, "chat.open_url_failed",
                      f"{value}: {getattr(e, 'detail', e)}")
                operator_core.log_action(
                    db, "open_url", {"url": value}, "safe", "error",
                    getattr(e, "detail", str(e)))
                return actions.launch_failure_reply(e, lang)
            audit(db, "chat.open_url", value)
            operator_core.log_action(db, "open_url", {"url": value},
                                     "safe", "executed", display)
            if lang == "tanglish":
                return f"{display} open pandren, Sir."
            if lang == "ta":
                return f"{display} திறக்கிறேன், Sir."
            return f"Opening {display} in your browser, Sir."
        if lang == "tanglish":
            return (f"'{display}' direct-a open panna mudiyadhu, Sir. "
                    "Chrome, Edge, Notepad, Calculator, Paint, File "
                    "Explorer, VS Code, YouTube maari websites open "
                    f"pannuven. Illana 'operator: open {display}' nu "
                    "sollunga, step-step-a seiven, approval oda.")
        if lang == "ta":
            return (f"'{display}' நேரடியாகத் திறக்க முடியாது, Sir. "
                    "Chrome, Edge, Notepad, Calculator, Paint, File "
                    "Explorer, VS Code மற்றும் websites திறப்பேன். "
                    f"இல்லையென்றால் 'operator: open {display}' என்று "
                    "சொல்லுங்கள், approval-உடன் step-step-ஆகச் செய்வேன்.")
        return (f"I can't open '{display}' directly from chat yet, Sir. "
                "Apps I can open: Chrome, Edge, Notepad, Calculator, Paint, "
                "File Explorer, VS Code. Websites too, like 'open youtube'. "
                f"For anything else on screen, say 'operator: open {display}' "
                "and I will do it step by step with your approval.")

    # Memory + tasks work the same with a real brain as in demo mode,
    # in English, Tanglish and Tamil.
    if _remember_fact(text) or \
            re.match(r"(?i)create (?:a )?task[:\s]+.+", text):
        return "action" if dry_run else _demo_side_effects(db, message, settings)
    if _RECALL_RE.match(text):
        return "action" if dry_run else _recall_reply(db, lang)
    return None


# ================================================================ v0.6.0 chat commands
# Pending approval for chat commands that type into other apps (and
# lock PC). Single-user PC: one pending command, 2-minute expiry,
# executed only when Sir replies "confirm" / "confirm: <command>".
import time as _time

_pending_confirm = {"command": None, "expires": 0.0}
_CONFIRM_EXACT = {"confirm", "yes confirm", "confirm pannu",
                  "sari confirm", "seri confirm", "உறுதி செய்",
                  "உறுதி பண்ணு"}


def _arm_confirm(original_text, payload):
    _pending_confirm["command"] = {"original": original_text,
                                   "payload": payload}
    _pending_confirm["expires"] = _time.time() + 120


def _take_confirm(text):
    pending = _pending_confirm["command"]
    if not pending or _time.time() > _pending_confirm["expires"]:
        _pending_confirm["command"] = None
        return None
    t = actions._norm(text)
    original = actions._norm(pending["original"])
    if t in _CONFIRM_EXACT or t == f"confirm: {original}" \
            or t == f"confirm {original}":
        _pending_confirm["command"] = None
        return pending["payload"]
    return None


def _confirm_prompt(original, lang, what):
    if lang == "tanglish":
        return (f"Sir, {what} — approval venum. Confirm panna "
                f"'confirm: {original}' nu sollunga (2 minutes-kulla). "
                "Illana ignore pannunga, onnum seiya maaten.")
    if lang == "ta":
        return (f"Sir, {what} — approval வேண்டும். உறுதி செய்ய "
                f"'confirm: {original}' என்று சொல்லுங்கள் "
                "(2 நிமிடங்களுக்குள்). இல்லையென்றால் எதுவும் செய்ய மாட்டேன்.")
    return (f"Sir, {what} needs your approval first. Reply "
            f"'confirm: {original}' within 2 minutes to do it, or "
            "ignore this and I will do nothing.")


def _switch_reply(db, engine, lang):
    if engine == "opensky":
        try:
            opensky_manager.open_opensky()
        except OpenskyError as e:
            audit(db, "chat.switch_failed", str(e)[:200])
            if e.code == "not_installed":
                if lang == "tanglish":
                    return ("Opensky innum install aagala, Sir. HUD-la "
                            "'Install Opensky' press panni approve "
                            "pannunga — naan download panni SHA-256 "
                            "verify pannitu install pandren. Adhuvaraikkum "
                            "ULTRON-la dhaan irukkom.")
                if lang == "ta":
                    return ("Opensky இன்னும் install ஆகவில்லை, Sir. "
                            "HUD-இல் 'Install Opensky' அழுத்தி approve "
                            "செய்யுங்கள் — download செய்து SHA-256 "
                            "verify செய்து install செய்கிறேன்.")
                return ("Opensky is not installed yet, Sir. Press "
                        "'Install Opensky' in the HUD and approve it — "
                        "I will download it, verify its SHA-256, and "
                        "install it. Until then we stay in ULTRON.")
            return f"I could not open Opensky, Sir: {e}"
        set_setting(db, "active_engine", "opensky")
        audit(db, "chat.switch", "engine=opensky")
        if lang == "tanglish":
            return ("Skydive Mode-ku switch pandren, Sir. "
                    "Ctrl+Space press panni pesunga.")
        if lang == "ta":
            return ("Skydive Mode-க்கு மாறுகிறேன், Sir. "
                    "Ctrl+Space அழுத்திப் பேசுங்கள்.")
        return ("Switching to Skydive Mode, Sir. "
                "Press Ctrl+Space and speak.")
    # Back to ULTRON: focus our window, never kill Opensky.
    opensky_manager.focus_ultron()
    set_setting(db, "active_engine", "ultron")
    audit(db, "chat.switch", "engine=ultron")
    if lang == "tanglish":
        return ("ULTRON-ku thirumba vandhuten, Sir. Opensky open-la "
                "dhaan irukum, ready-a. 'Switch to opensky' sonna "
                "marupadiyum poren.")
    if lang == "ta":
        return ("ULTRON-க்குத் திரும்பிவிட்டேன், Sir. Opensky திறந்தே "
                "இருக்கும், ready-ஆக.")
    return ("Back to ULTRON, Sir. Opensky stays open and ready — "
            "say 'switch to opensky' anytime.")


def _execute_local(db, cmd, lang):
    action, params = cmd["action"], cmd["params"]
    try:
        if action == "click_at_pointer":
            x, y = operator_core.mouse_position()
            operator_core.execute_action(
                "click", {"x": x, "y": y,
                          "button": params.get("button", "left"),
                          "clicks": params.get("clicks", 1)})
            detail = f"at ({x}, {y})"
        elif action == "open_folder":
            result = operator_core.open_folder(params["folder"])
            detail = result["path"]
        elif action == "screenshot_clipboard":
            operator_core.screenshot_to_clipboard()
            detail = "clipboard"
        else:
            operator_core.execute_action(action, params)
            detail = cmd["display"]
    except Exception as e:
        audit(db, "chat.local_failed", f"{action}: {e}")
        operator_core.log_action(db, action, params, "safe", "error",
                                 str(e))
        if action == "screenshot_clipboard":
            return (f"Screenshot clipboard-la poda mudiyala, Sir: {e}"
                    if lang == "tanglish" else
                    f"I could not copy a screenshot to the clipboard, "
                    f"Sir: {e}")
        return (f"Adha seiya mudiyala, Sir — {e}" if lang == "tanglish"
                else f"I couldn't do that, Sir — {e}")
    audit(db, "chat.local", action)
    logged = ({"chars": len(params.get("text", ""))}
              if action == "type_text" else params)
    operator_core.log_action(db, action, logged, "safe", "executed",
                             detail)
    if action == "open_folder":
        return (f"{params['folder'].title()} folder open pannitten, Sir."
                if lang == "tanglish" else
                f"{params['folder'].title()} folder is open, Sir.")
    if action == "screenshot_clipboard":
        return ("Screenshot clipboard-la copy pannitten, Sir."
                if lang == "tanglish" else
                "Screenshot copied to your clipboard, Sir.")
    if lang == "tanglish":
        return f"Done, Sir — {cmd['display']}."
    if lang == "ta":
        return f"முடிந்தது, Sir — {cmd['display']}."
    return f"Done, Sir — {cmd['display']}."


def _local_command_reply(db, cmd, original, settings, lang):
    needs_approval = cmd["approval"]
    if cmd["action"] == "type_text" and operator_core.classify_action(
            "type_text", cmd["params"])["risk"] == "risky":
        needs_approval = True  # sensitive text: confirm even in auto
    if needs_approval and settings.get("operator_mode", "ask") != "auto":
        _arm_confirm(original, {"type": "local", "cmd": cmd})
        what = ("vera app-la type panna poren" if lang == "tanglish"
                else "this types into another app")
        return _confirm_prompt(original, lang, what)
    if needs_approval and cmd["action"] == "type_text" and \
            operator_core.classify_action(
                "type_text", cmd["params"])["risk"] == "risky":
        _arm_confirm(original, {"type": "local", "cmd": cmd})
        return _confirm_prompt(
            original, lang,
            "that text looks sensitive, so I will not type it blindly")
    return _execute_local(db, cmd, lang)


def _instant_reply(db, cmd, original, settings, lang):
    from datetime import datetime

    kind = cmd["kind"]
    now = datetime.now().astimezone()
    if kind == "time":
        stamp = now.strftime("%I:%M %p")
        if lang == "tanglish":
            return f"Ippo time {stamp}, Sir."
        if lang == "ta":
            return f"இப்போது நேரம் {stamp}, Sir."
        return f"The time is {stamp}, Sir ({now.tzname()})."
    if kind == "date":
        stamp = now.strftime("%A, %d %B %Y")
        if lang == "tanglish":
            return f"Innai date {stamp}, Sir."
        if lang == "ta":
            return f"இன்றைய தேதி {stamp}, Sir."
        return f"Today is {stamp}, Sir."
    if kind == "lock":
        _arm_confirm(original, {"type": "lock"})
        return _confirm_prompt(original, lang, "locking the PC")
    if kind == "weather":
        city = cmd.get("city") or settings.get("weather_city") or ""
        if not city:
            if lang == "tanglish":
                return ("Endha city weather venum, Sir? "
                        "'Weather in Chennai' maari sollunga — "
                        "nyabagam vechukkuren. Unga location enakku "
                        "theriyadhu, guess panna maaten.")
            return ("Which city's weather, Sir? Say e.g. 'weather in "
                    "Chennai' and I will remember it. I don't know "
                    "your location and won't guess.")
        try:
            weather = system_control.fetch_weather(city)
        except system_control.SystemControlError as e:
            return str(e)
        if cmd.get("city"):
            set_setting(db, "weather_city", city)
        audit(db, "chat.weather", city)
        return system_control.weather_reply(weather, lang)
    # volume / media / brightness
    try:
        if kind == "volume_up":
            reply = system_control.volume_up()
        elif kind == "volume_down":
            reply = system_control.volume_down()
        elif kind == "volume_set":
            reply = system_control.volume_set(cmd["percent"])
        elif kind == "mute":
            reply = system_control.volume_mute()
        elif kind == "media_play_pause":
            reply = system_control.media_play_pause()
        elif kind == "media_next":
            reply = system_control.media_next()
        elif kind == "media_previous":
            reply = system_control.media_previous()
        elif kind == "brightness_up":
            reply = system_control.brightness_step(1)
        elif kind == "brightness_down":
            reply = system_control.brightness_step(-1)
        elif kind == "brightness_set":
            reply = system_control.brightness_set(cmd["percent"])
        else:
            return None
    except system_control.SystemControlError as e:
        return str(e)
    audit(db, "chat.instant", kind)
    return reply


def _reminder_reply(db, parsed, lang):
    if parsed["action"] == "list":
        rows = reminder_core.list_reminders(db)
        if not rows:
            return ("Reminders edhuvum illa, Sir. 'Remind me in 20 "
                    "minutes to stretch' nu sollunga."
                    if lang == "tanglish" else
                    "No reminders set, Sir. Say 'remind me in 20 "
                    "minutes to stretch'.")
        lines = "\n".join(
            f"- #{r.id} {r.text} — "
            f"{reminder_core.serialize_reminder(r)['due_local']}"
            for r in rows)
        return f"Your reminders, Sir:\n{lines}"
    if parsed["action"] == "cancel":
        row = reminder_core.cancel_reminder(db, parsed["id"])
        if row is None:
            return f"Reminder #{parsed['id']} kandupudikka mudiyala, Sir." \
                if lang == "tanglish" else \
                f"I couldn't find reminder #{parsed['id']}, Sir."
        audit(db, "reminder.cancel", f"#{row.id}")
        return f"Reminder #{row.id} cancelled, Sir."
    row = reminder_core.create_reminder(db, parsed["text"],
                                        parsed["due_at"])
    audit(db, "reminder.create", f"#{row.id} {row.text[:80]}")
    due_local = reminder_core.serialize_reminder(row)["due_local"]
    if lang == "tanglish":
        return (f"Sari, Sir — {due_local}-ku '{row.text}' remind "
                f"pandren. (Reminder #{row.id})")
    if lang == "ta":
        return (f"சரி, Sir — {due_local}-க்கு '{row.text}' "
                f"நினைவூட்டுகிறேன். (Reminder #{row.id})")
    return (f"Done, Sir — I will remind you to {row.text} at "
            f"{due_local}. (Reminder #{row.id})")


def _morning_brief(db, settings, lang):
    from datetime import datetime

    now = datetime.now().astimezone()
    lines = [f"Good morning, Sir. {now.strftime('%A, %d %B %Y')}, "
             f"{now.strftime('%I:%M %p')}."]
    today = now.date()
    todays = [r for r in reminder_core.list_reminders(db)
              if reminder_core._aware(r.due_at).astimezone().date()
              == today]
    if todays:
        lines.append("Today's reminders: " + "; ".join(
            f"{r.text} at "
            f"{reminder_core.serialize_reminder(r)['due_local']}"
            for r in todays) + ".")
    else:
        lines.append("No reminders today, Sir.")
    active = db.query(Task).filter(Task.status.in_(
        ["Pending", "Planning", "Running",
         "Waiting for approval"])).count()
    lines.append(f"Active tasks: {active}.")
    city = settings.get("weather_city") or ""
    if city:
        try:
            weather = system_control.fetch_weather(city, timeout=5.0)
            lines.append(system_control.weather_reply(weather, lang))
        except system_control.SystemControlError:
            lines.append("Weather unavailable right now (offline?), Sir.")
    running = local_brain.manager.running_model()
    lines.append(
        f"Brain: {running + ' running' if running else 'not running'}; "
        f"Chat provider {settings['provider']}, Operator "
        f"{effective_operator_provider(settings)}.")
    try:
        status = opensky_manager.status(
            active_engine=settings.get("active_engine", "ultron"))
        lines.append(
            "Opensky: " + ("installed" if status["installed"]
                           else "not installed")
            + f"; active engine {status['active_engine']}.")
    except Exception:
        pass
    audit(db, "chat.morning_brief", "")
    return "\n".join(lines)


def _callme_reply(db, parsed, lang):
    try:
        if parsed["kind"] == "call":
            callme_service.start_call(
                db, "Sir asked ULTRON to call him.")
            audit(db, "chat.callme_call", "")
            if lang == "tanglish":
                return "Ippo call pandren, Sir — phone edunga."
            if lang == "ta":
                return "இப்போது கால் செய்கிறேன், Sir — phone எடுங்கள்."
            return "Calling you now, Sir — please pick up."
        if parsed["kind"] == "arm_completion":
            callme_service.arm_completion_call(db, armed=True)
            audit(db, "chat.callme_arm", "")
            if lang == "tanglish":
                return ("Sari, Sir — velai mudinjadhum call pandren. "
                        "(Call Me auto-triggers ON + quiet hours/cap "
                        "guards apply aagum.)")
            return ("Done, Sir — I will call you when the work is "
                    "finished. (Call Me auto-triggers must be enabled; "
                    "quiet-hours and daily-cap guards still apply.)")
        callme_service.send_message(db, parsed["text"])
        audit(db, "chat.callme_message", "")
        return "Message sent, Sir."
    except CallMeError as e:
        return str(e)


def _point_reply(db, target, settings, lang):
    try:
        result = operator_locate.locate_target(
            target, settings, move=True)
    except operator_locate.LocateError as e:
        return str(e)
    audit(db, "chat.point", f"{target[:80]} "
          f"({result['screen_x']},{result['screen_y']})")
    if lang == "tanglish":
        return (f"'{target}' inga dhaan iruku, Sir — mouse-a "
                f"({result['screen_x']}, {result['screen_y']})-ku "
                "move pannitten, click pannala. Click panna 'click' "
                "nu sollunga.")
    return (f"'{target}' is here, Sir — I moved the mouse to "
            f"({result['screen_x']}, {result['screen_y']}) without "
            "clicking. Say 'click' if you want me to click it.")


def _screen_explain_reply(db, settings, lang):
    try:
        result = operator_locate.explain_screen(settings)
    except operator_locate.LocateError as e:
        return str(e)
    audit(db, "chat.screen_explain", result["provider"])
    reply = result["explanation"]
    if result["cloud"]:
        reply += (f"\n(Screenshot {result['provider']} cloud-ku "
                  "anuppinen, Sir — local brain run aagala.)"
                  if lang == "tanglish" else
                  f"\n(Note, Sir: the screenshot was sent to "
                  f"{result['provider']} cloud because the local "
                  "brain is not running.)")
    return reply
