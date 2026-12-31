"""Assistant action layer for AI Chat.

ULTRON is a personal assistant, not only a chatbot: clear action commands
typed in chat ("open chrome", "open youtube") are executed here through the
same allowlisted operator app launcher, instead of being sent to the language
model (which would wrongly reply that it cannot open applications).

Safety: only allowlisted apps (operator.core.APP_ALLOWLIST, no shell /
terminal / powershell) and http/https websites. The user's own explicit
"open X" command is the approval for launching that app/site; anything
riskier still goes through the Operator approval flow.

Sir speaks English, Tamil and Tanglish (Tamil in Latin letters), so the
parser accepts all three: "open chrome", "chrome open pannu",
"chrome thira", and Tamil-script equivalents. Replies address him as
"Sir" in the language he used (see orchestrator).
"""
import re
from urllib.parse import quote_plus

from ..operator import core as operator_core


class ActionError(Exception):
    """An assistant action could not be done. Carries a machine-readable
    ``code`` (not_found | launch_failed | bad_url) plus the display name
    and technical detail so the orchestrator can answer honestly in
    Sir's language instead of crashing or pretending it worked."""

    def __init__(self, message, code="launch_failed", display="", detail=""):
        super().__init__(message)
        self.code = code
        self.display = display
        self.detail = detail or message

# spoken/typed name -> allowlist key in operator.core.APP_ALLOWLIST
APP_ALIASES = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "edge",
    "microsoft edge": "edge",
    "notepad": "notepad",
    "calculator": "calculator",
    "calc": "calculator",
    "paint": "paint",
    "ms paint": "paint",
    "explorer": "explorer",
    "file explorer": "explorer",
    "files": "explorer",
    "vscode": "vscode",
    "vs code": "vscode",
    "visual studio code": "vscode",
    "code": "vscode",
    # Tamil-script spellings of the same app names
    "குரோம்": "chrome",
    "எட்ஜ்": "edge",
    "நோட்பேட்": "notepad",
    "கால்குலேட்டர்": "calculator",
    "பெயிண்ட்": "paint",
    "ஃபைல் எக்ஸ்ப்ளோரர்": "explorer",
}
APP_DISPLAY = {
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "notepad": "Notepad",
    "calculator": "Calculator",
    "paint": "Paint",
    "explorer": "File Explorer",
    "vscode": "Visual Studio Code",
}
SITE_ALIASES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    "chatgpt": "https://chatgpt.com",
    # Tamil-script spellings
    "யூடியூப்": "https://www.youtube.com",
    "கூகுள்": "https://www.google.com",
    "ஜிமெயில்": "https://mail.google.com",
    "வாட்ஸ்அப்": "https://web.whatsapp.com",
}

_OPEN_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch|start|run)\s+(?:the\s+)?(.+?)[.!]*$",
    re.IGNORECASE)
# Tanglish / Tamil: "<app> open pannu", "<app> thira", "thira <app>",
# "<app> திற", "ஓபன் பண்ணு <app>". Optional trailing "sir".
_OPEN_SUFFIX_RE = re.compile(
    r"^(.+?)\s+(?:open\s+pannu(?:nga)?|open\s+sei(?:yu|yunga)?|"
    r"start\s+pannu(?:nga)?|thira(?:nga)?|podu(?:nga)?|"
    r"திற(?:ங்க)?|ஓபன்\s+பண்ணு(?:ங்க)?|தொடங்கு)"
    r"(?:\s+sir)?[.!]*$",
    re.IGNORECASE)
_OPEN_PREFIX_TA_RE = re.compile(
    r"^(?:thira(?:nga)?|open\s+pannu(?:nga)?|"
    r"திற(?:ங்க)?|ஓபன்\s+பண்ணு(?:ங்க)?)\s+(.+?)[.!]*$",
    re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]*"
    r"(?:\.[a-z0-9][a-z0-9-]*)+(?:/\S*)?$", re.IGNORECASE)
_TAMIL_RE = re.compile(r"[\u0b80-\u0bff]")
_TANGLISH_MARKERS = (
    "pannu", "thira", "nyabagam", "vechuko", "vechukonga", "iruku",
    "irukku", "sollu", "enna", "epadi", "eppadi", "venum", "podu",
    "sei", "paar", "aagum", "mudiyum", "konjam", "ippo", "apram",
    "appuram", "seri", "sari", "vanakkam", "irukeenga", "irukkinga",
    "saptiya", "nalla", "romba", "konjam", "puriyudhu", "theriyum",
    "keezha", "keela", "mela", "paatu", "kaalai", "enga", "kammi",
    "maathu", "adutha", "innai", "manikku",
)


def detect_language(text):
    """'ta' (Tamil script), 'tanglish' (Tamil in Latin letters) or 'en'.

    Used so deterministic replies answer in the language Sir used.
    """
    t = text or ""
    if _TAMIL_RE.search(t):
        return "ta"
    low = " " + re.sub(r"[^a-z ]+", " ", t.lower()) + " "
    if any(f" {m} " in low or f" {m}" in low.rstrip() + " "
           for m in _TANGLISH_MARKERS):
        return "tanglish"
    return "en"


def _clean_target(raw):
    target = " ".join((raw or "").strip().lower().split())
    target = re.sub(r"\s+(please|sir)$", "", target)
    target = re.sub(r"^(the|en|enoda)\s+", "", target)
    return target.strip(" .!")


def parse_open_command(text):
    """'open chrome' -> ('app', 'chrome', 'Google Chrome').

    Also 'chrome open pannu', 'chrome thira', 'குரோம் திற' (Tanglish/Tamil).
    'open youtube' / 'open youtube.com' -> ('url', url, display).
    Returns None when the text is not a clear open command, or
    ('unknown', name, name) for an open command we cannot do directly.
    """
    raw = (text or "").strip()
    m = _OPEN_RE.match(raw) or _OPEN_SUFFIX_RE.match(raw) \
        or _OPEN_PREFIX_TA_RE.match(raw)
    if not m:
        return None
    target = _clean_target(m.group(1))
    if not target:
        return None
    if target in APP_ALIASES:
        key = APP_ALIASES[target]
        return ("app", key, APP_DISPLAY[key])
    if target in SITE_ALIASES:
        display = target.title() if target.isascii() else target
        return ("url", SITE_ALIASES[target], display)
    if _DOMAIN_RE.match(target):
        url = target if target.startswith(("http://", "https://")) \
            else "https://" + target
        return ("url", url, target)
    # "open the pod bay doors" and friends: not something chat can do
    # directly, but still an action request, not a chat question.
    if len(target.split()) <= 4:
        return ("unknown", target, target)
    return None


# ---------------------------------------------------------------- direct actions
# Deterministic fast paths that bypass the vision planner entirely: the
# destination is fully determined by the words, so screenshotting +
# asking a model where the search box is would only add latency and a
# chance to misclick. Each returns a plain dict the chat layer and the
# Operator loop can execute through the same allowlisted primitives.
# Honesty rule: "play X" opens YouTube *search results* for X; ULTRON
# does not claim the video is playing until Sir picks one.
SEARCH_URLS = {
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "google": "https://www.google.com/search?q={q}",
}
_SITE_WORDS = {"youtube": "youtube", "google": "google",
               "யூடியூப்": "youtube", "கூகுள்": "google"}
_SITE_ALT = "|".join(re.escape(w) for w in _SITE_WORDS)

_DIRECT_RES = [
    # open notepad and type/write X  |  type X in notepad
    ("notepad_type", re.compile(
        r"^(?:please\s+)?(?:open\s+)?notepad\s+(?:open\s+pannu\s+)?"
        r"(?:and\s+)?(?:type|write|ezhudhu|eludhu)\s+(.+)$", re.I)),
    ("notepad_type", re.compile(
        r"^(?:please\s+)?(?:type|write)\s+(.+?)\s+in\s+(?:the\s+)?notepad[.!]*$",
        re.I)),
    # notepad open panni X type pannu / ezhudhu (Tanglish)
    ("notepad_type", re.compile(
        r"^notepad\s+open\s+panni\s+(.+?)\s+(?:type|ezhudhu|eludhu)"
        r"\s+pannu(?:nga)?[.!]*$", re.I)),
    # search youtube/google for X ; search for X on youtube
    ("search", re.compile(
        r"^(?:please\s+)?search\s+(?:on\s+|in\s+)?(" + _SITE_ALT +
        r")\s+(?:for\s+)?(.+)$", re.I)),
    ("search", re.compile(
        r"^(?:please\s+)?search\s+(?:for\s+)?(.+?)\s+on\s+(" + _SITE_ALT +
        r")[.!]*$", re.I)),
    # open youtube and search X
    ("search", re.compile(
        r"^(?:please\s+)?open\s+(" + _SITE_ALT +
        r")\s+and\s+search\s+(?:for\s+)?(.+)$", re.I)),
    # play X on youtube / play X (YouTube search results)
    ("play", re.compile(
        r"^(?:please\s+)?play\s+(.+?)\s+on\s+youtube[.!]*$", re.I)),
    ("play", re.compile(r"^(?:please\s+)?play\s+(.+)$", re.I)),
    # Tanglish: youtube la X search pannu / thedu ; X youtube la search pannu
    ("search", re.compile(
        r"^(" + _SITE_ALT + r")\s+(?:la|le|il)\s+(.+?)\s+"
        r"(?:search|thedu|thedi)\s*(?:pannu(?:nga)?|sei(?:yu)?)?[.!]*$", re.I)),
    ("search", re.compile(
        r"^(.+?)\s+(" + _SITE_ALT + r")\s+(?:la|le|il)\s+"
        r"(?:search|thedu|thedi)\s*(?:pannu(?:nga)?|sei(?:yu)?)?[.!]*$", re.I)),
    # Tanglish play: X play pannu ; youtube la X play pannu
    ("play", re.compile(
        r"^(?:youtube\s+(?:la|le|il)\s+)?(.+?)\s+play\s+pannu(?:nga)?[.!]*$",
        re.I)),
    # Tamil script: யூடியூபில் X தேடு
    ("search", re.compile(
        r"^(" + _SITE_ALT + r")(?:இல்|ல)\s+(.+?)\s+(?:தேடு|தேடுங்க)[.!]*$")),
]


def _clean_query(raw):
    q = " ".join((raw or "").strip().strip("\"'").split())
    q = re.sub(r"\s+(please|sir)$", "", q, flags=re.I).strip(" .!")
    return q


def parse_direct_action(text):
    """Deterministic goal -> action dict, or None.

    Returns one of:
      {"kind": "search"|"play", "site": "youtube"|"google",
       "query": str, "url": str, "display": str}
      {"kind": "notepad_type", "text": str, "display": "Notepad"}
    Queries are capped at 200 chars and typed text at 2000 (the
    type_text limit); over-long input returns None so it falls through
    to the normal planner/chat instead of being silently truncated.
    """
    raw = " ".join((text or "").strip().split())
    if not raw:
        return None
    for kind, rx in _DIRECT_RES:
        m = rx.match(raw)
        if not m:
            continue
        groups = [g for g in m.groups()]
        if kind == "notepad_type":
            typed = groups[0].strip().strip("\"'")
            if not typed or len(typed) > 2000:
                return None
            return {"kind": kind, "text": typed, "display": "Notepad"}
        # search/play: one group may be the site word, the other the query
        site, query = "youtube", ""
        for g in groups:
            if g is None:
                continue
            low = g.strip().lower()
            if low in _SITE_WORDS:
                site = _SITE_WORDS[low]
            else:
                query = g
        query = _clean_query(query)
        if not query or len(query) > 200:
            return None
        return {"kind": kind, "site": site, "query": query,
                "url": SEARCH_URLS[site].format(q=quote_plus(query)),
                "display": "YouTube" if site == "youtube" else "Google"}
    return None


def direct_action_steps(direct):
    """Operator-step list [(action, params), ...] for a direct action.

    Executed through operator.core.execute_action, so every step is
    still validated/classified exactly like a planner step; only the
    screenshot+vision round-trip is skipped.
    """
    if direct["kind"] in ("search", "play"):
        return [("open_url", {"url": direct["url"]})]
    if direct["kind"] == "notepad_type":
        return [("open_app", {"app": "notepad"}),
                ("wait", {"seconds": 1}),
                ("type_text", {"text": direct["text"]})]
    return []


def launch_app(app_key):
    """Launch an allowlisted app and verify it started.

    Returns the display name, or raises ActionError (code not_found /
    launch_failed) with the real reason. Delegates to
    operator.core.launch_app: known install folders + App Paths +
    PATH lookup, detached Popen with start verification, then the
    Windows shell (os.startfile) fallback.
    """
    display = APP_DISPLAY.get(app_key, app_key)
    try:
        operator_core.launch_app(app_key)
    except operator_core.OperatorUnavailable as e:
        detail = str(e)
        code = "not_found" if "not found" in detail else "launch_failed"
        raise ActionError(detail, code=code, display=display, detail=detail)
    return display


def open_url(url):
    """Open an http/https website (browser, shell, Explorer fallbacks)."""
    if not url.startswith(("http://", "https://")):
        raise ActionError("I can only open http/https websites, Sir.",
                          code="bad_url", display=url)
    try:
        operator_core.launch_url(url)
    except operator_core.OperatorUnavailable as e:
        raise ActionError(str(e), code="launch_failed", display=url,
                          detail=str(e))
    return url


def launch_failure_reply(error, lang="en"):
    """Honest, language-matched failure reply for an ActionError.

    Never claims the app opened. Gives Sir the exact next thing to try.
    """
    display = getattr(error, "display", "") or "that app"
    code = getattr(error, "code", "launch_failed")
    detail = getattr(error, "detail", "") or str(error)
    if lang == "tanglish":
        if code == "not_found":
            return (f"{display} indha PC-la kandupudikka mudiyala, Sir. "
                    "Install aagirundha, Start menu-la irundhu oru vaati "
                    "open panni paarunga; apram marupadiyum sollunga. "
                    "Illana 'operator: open "
                    f"{display.lower()}' nu sollunga, screen-la thedi "
                    "open pandren, approval oda.")
        return (f"{display} open panna mudiyala, Sir — Windows start "
                f"panna maatengudhu. Reason: {detail} "
                "Start menu-la irundhu neengale oru vaati open panni "
                "paarunga; adhu work aana, enakku marupadiyum sollunga.")
    if lang == "ta":
        if code == "not_found":
            return (f"{display} இந்த PC-யில் கண்டுபிடிக்க முடியவில்லை, Sir. "
                    "நிறுவப்பட்டிருந்தால் Start menu-வில் இருந்து ஒரு முறை "
                    "திறந்து பாருங்கள்; பிறகு மீண்டும் சொல்லுங்கள்.")
        return (f"{display} திறக்க முடியவில்லை, Sir — Windows அதைத் "
                f"தொடங்கவில்லை. காரணம்: {detail} "
                "Start menu-வில் இருந்து ஒரு முறை திறந்து பாருங்கள்.")
    if code == "not_found":
        return (f"I couldn't find {display} installed on this PC, Sir. "
                "If it is installed, open it once from the Start menu "
                "and tell me again, or say "
                f"'operator: open {display.lower()}' and I will find it "
                "on screen with your approval.")
    if code == "bad_url":
        return "I can only open http/https websites, Sir."
    return (f"{display} did not start, Sir — Windows would not launch "
            f"it. Reason: {detail} Try opening it once from the Start "
            "menu; if that works, tell me again and I will retry.")


# ================================================================ v0.6.0
# Deterministic commands added in v0.6.0: Opensky switch, expanded
# local computer commands, instant system commands, point-to, Pilot
# alias and screen-explain. All parsers are pure functions (EN /
# Tanglish / Tamil); execution lives in the orchestrator through the
# allowlisted operator primitives / system_control, with approval
# gating for anything that types into other apps.

def _norm(text):
    """Lowercased, punctuation-trimmed, single-spaced command text."""
    t = " ".join((text or "").strip().lower().split())
    return t.strip(" .!?,")


# ---------------------------------------------------------------- switch
_SWITCH_OPEN = {
    "switch to opensky", "switch to open sky", "opensky mode",
    "open sky mode", "skydive mode", "switch to skydive",
    "open opensky", "launch opensky", "start opensky",
    "opensky open pannu", "opensky open pannunga",
    "opensky-ku switch pannu", "opensky ku switch pannu",
    "opensky-ku maathu", "opensky ku maathu", "opensky-ku po",
    "opensky ku po", "skydive mode-ku po", "skydive mode ku po",
    "ஓபன்ஸ்கை திற", "ஓபன்ஸ்கைக்கு மாறு", "ஓபன்ஸ்கைக்கு போ",
    "ஓபன்ஸ்கை மோட்", "ஸ்கைடைவ் மோட்",
}
_SWITCH_BACK = {
    "switch to ultron", "ultron mode", "back to ultron",
    "switch back to ultron", "open ultron",
    "ultron-ku switch pannu", "ultron ku switch pannu",
    "ultron-ku maathu", "ultron ku maathu", "ultron-ku po",
    "ultron ku po", "ultron mode-ku po",
    "அல்ட்ரானுக்கு மாறு", "அல்ட்ரானுக்கு போ", "அல்ட்ரான் மோட்",
}


def parse_switch_command(text):
    """'switch to opensky' -> {"engine": "opensky"}; reverse likewise.

    Exact-phrase matching (after normalising case/punctuation and an
    optional trailing 'sir'/'please') so ordinary chat mentioning
    Opensky/ULTRON is never hijacked.
    """
    t = _norm(text)
    t = re.sub(r"\s+(please|sir)$", "", t)
    t = re.sub(r"^(please\s+)", "", t)
    if t in _SWITCH_OPEN:
        return {"engine": "opensky"}
    if t in _SWITCH_BACK:
        return {"engine": "ultron"}
    return None


# ---------------------------------------------------------------- local commands
# Each result: {"kind", "action", "params", "approval": bool,
# "display"}. approval=True means: in Ask mode the orchestrator must
# get Sir's explicit confirm first (typing / paste / save / cut /
# undo into other apps); safe commands execute immediately.
_HOTKEY_APPROVAL = {"v", "s", "x", "z"}  # paste/save/cut/undo
_LOCAL_EXACT = {
    # scroll
    "scroll down": ("scroll", {"amount": -600}, False, "scrolling down"),
    "scroll up": ("scroll", {"amount": 600}, False, "scrolling up"),
    "keezha scroll pannu": ("scroll", {"amount": -600}, False, "scrolling down"),
    "keela scroll pannu": ("scroll", {"amount": -600}, False, "scrolling down"),
    "mela scroll pannu": ("scroll", {"amount": 600}, False, "scrolling up"),
    "கீழே ஸ்க்ரோல்": ("scroll", {"amount": -600}, False, "scrolling down"),
    "கீழே ஸ்க்ரோல் பண்ணு": ("scroll", {"amount": -600}, False, "scrolling down"),
    "மேலே ஸ்க்ரோல்": ("scroll", {"amount": 600}, False, "scrolling up"),
    "மேலே ஸ்க்ரோல் பண்ணு": ("scroll", {"amount": 600}, False, "scrolling up"),
    # click at pointer
    "click": ("click_at_pointer", {"clicks": 1}, False, "clicking"),
    "click pannu": ("click_at_pointer", {"clicks": 1}, False, "clicking"),
    "கிளிக் பண்ணு": ("click_at_pointer", {"clicks": 1}, False, "clicking"),
    "double click": ("click_at_pointer", {"clicks": 2}, False, "double-clicking"),
    "double click pannu": ("click_at_pointer", {"clicks": 2}, False, "double-clicking"),
    "right click": ("click_at_pointer", {"clicks": 1, "button": "right"},
                    False, "right-clicking"),
    # tabs / window switch
    "next tab": ("hotkey", {"keys": ["ctrl", "tab"]}, False, "next tab"),
    "previous tab": ("hotkey", {"keys": ["ctrl", "shift", "tab"]}, False,
                     "previous tab"),
    "prev tab": ("hotkey", {"keys": ["ctrl", "shift", "tab"]}, False,
                 "previous tab"),
    "adutha tab": ("hotkey", {"keys": ["ctrl", "tab"]}, False, "next tab"),
    "alt tab": ("hotkey", {"keys": ["alt", "tab"]}, False, "switching window"),
    "alt+tab": ("hotkey", {"keys": ["alt", "tab"]}, False, "switching window"),
    # zoom
    "zoom in": ("hotkey", {"keys": ["ctrl", "="]}, False, "zooming in"),
    "zoom out": ("hotkey", {"keys": ["ctrl", "-"]}, False, "zooming out"),
    "zoom in pannu": ("hotkey", {"keys": ["ctrl", "="]}, False, "zooming in"),
    "zoom out pannu": ("hotkey", {"keys": ["ctrl", "-"]}, False, "zooming out"),
    "perusaakku": ("hotkey", {"keys": ["ctrl", "="]}, False, "zooming in"),
    "சிறிதாக்கு": ("hotkey", {"keys": ["ctrl", "-"]}, False, "zooming out"),
    "பெரிதாக்கு": ("hotkey", {"keys": ["ctrl", "="]}, False, "zooming in"),
    # screenshot to clipboard (honest failure if unsupported)
    "screenshot": ("screenshot_clipboard", {}, False, "screenshot"),
    "take a screenshot": ("screenshot_clipboard", {}, False, "screenshot"),
    "screenshot edu": ("screenshot_clipboard", {}, False, "screenshot"),
    "screenshot pannu": ("screenshot_clipboard", {}, False, "screenshot"),
    "ஸ்கிரீன்ஷாட் எடு": ("screenshot_clipboard", {}, False, "screenshot"),
}
_FOLDER_WORDS = {
    "downloads": "downloads", "download": "downloads",
    "documents": "documents", "document": "documents",
    "desktop": "desktop",
    "டவுன்லோட்ஸ்": "downloads", "டாக்குமெண்ட்ஸ்": "documents",
    "டெஸ்க்டாப்": "desktop",
}
_HOTKEY_RE = re.compile(
    r"^(?:press\s+)?ctrl\s*\+?\s*([acvxzsf])"
    r"(?:\s+(?:press\s+)?pannu(?:nga)?)?$")
_TYPE_RES = [
    re.compile(r"^type\s+(.+)$", re.I),
    re.compile(r"^(.+?)\s+type\s+pannu(?:nga)?$", re.I),
    re.compile(r"^(.+?)\s+டைப்\s+பண்ணு$"),
]


def parse_local_command(text):
    """Deterministic local computer command -> dict, or None."""
    raw = " ".join((text or "").strip().split())
    t = _norm(raw)
    t = re.sub(r"\s+(please|sir)$", "", t)
    if t in _LOCAL_EXACT:
        action, params, approval, display = _LOCAL_EXACT[t]
        return {"kind": "local", "action": action, "params": dict(params),
                "approval": approval, "display": display}
    m = _HOTKEY_RE.match(t)
    if m:
        key = m.group(1)
        return {"kind": "local", "action": "hotkey",
                "params": {"keys": ["ctrl", key]},
                "approval": key in _HOTKEY_APPROVAL,
                "display": f"Ctrl+{key.upper()}"}
    # open downloads/documents/desktop folders (EN/Tanglish/Tamil)
    folder = None
    m = re.match(r"^(?:open\s+)?(downloads?|documents?|desktop)"
                 r"(?:\s+folder)?$", t)
    if m:
        folder = _FOLDER_WORDS[m.group(1)]
    else:
        m = re.match(r"^(.+?)(?:\s+folder)?\s+"
                     r"(?:open\s+pannu(?:nga)?|thira|திற)$", t)
        if m and m.group(1) in _FOLDER_WORDS:
            folder = _FOLDER_WORDS[m.group(1)]
        else:
            m = re.match(r"^(?:open|thira|திற)\s+(.+?)(?:\s+folder)?$", t)
            if m and m.group(1) in _FOLDER_WORDS:
                folder = _FOLDER_WORDS[m.group(1)]
    if folder:
        return {"kind": "local", "action": "open_folder",
                "params": {"folder": folder}, "approval": False,
                "display": f"{folder} folder"}
    # type <text> (approval-gated; notepad variant is a direct action)
    for rx in _TYPE_RES:
        m = rx.match(raw)
        if m:
            typed = m.group(1).strip().strip("\"'")
            if not typed or len(typed) > 2000:
                return None
            if re.search(r"(?i)\bin\s+(?:the\s+)?notepad$", typed):
                return None  # direct-action path handles it
            return {"kind": "local", "action": "type_text",
                    "params": {"text": typed}, "approval": True,
                    "display": "typing"}
    return None


# ---------------------------------------------------------------- instant commands
_INSTANT_EXACT = {
    "time enna": "time", "enna time": "time", "what time is it": "time",
    "what is the time": "time", "time": "time", "நேரம் என்ன": "time",
    "இப்போ நேரம் என்ன": "time", "மணி என்ன": "time",
    "date enna": "date", "enna date": "date", "what is the date": "date",
    "what date is it": "date", "today date": "date", "தேதி என்ன": "date",
    "இன்னைக்கு தேதி என்ன": "date",
    "volume up": "volume_up", "sound up": "volume_up",
    "volume increase pannu": "volume_up", "sound athigam pannu": "volume_up",
    "volume down": "volume_down", "sound down": "volume_down",
    "sound kammi pannu": "volume_down", "volume kammi pannu": "volume_down",
    "mute": "mute", "mute pannu": "mute", "sound mute pannu": "mute",
    "unmute": "mute", "மியூட் பண்ணு": "mute",
    "pause": "media_play_pause", "pause pannu": "media_play_pause",
    "paatu pause pannu": "media_play_pause",
    "song pause pannu": "media_play_pause",
    "music pause pannu": "media_play_pause",
    "resume": "media_play_pause", "play": "media_play_pause",
    "paatu play pannu": "media_play_pause",
    "next song": "media_next", "next track": "media_next",
    "adutha paatu": "media_next", "அடுத்த பாட்டு": "media_next",
    "previous song": "media_previous", "previous track": "media_previous",
    "prev song": "media_previous", "munnaadi paatu": "media_previous",
    "brightness up": "brightness_up", "brightness increase pannu": "brightness_up",
    "brightness down": "brightness_down",
    "brightness kammi pannu": "brightness_down",
    "lock pc": "lock", "lock the pc": "lock", "lock computer": "lock",
    "pc lock pannu": "lock", "computer lock pannu": "lock",
    "பிசி லாக் பண்ணு": "lock",
    "weather": "weather", "weather today": "weather",
    "today weather": "weather", "innai weather": "weather",
    "weather enna": "weather", "வானிலை": "weather",
    "இன்னைக்கு வானிலை": "weather", "இன்றைய வானிலை": "weather",
}
_VOLUME_SET_RE = re.compile(
    r"^(?:set\s+)?(?:volume|sound)\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?$")
_VOLUME_SET_TA_RE = re.compile(
    r"^(?:volume|sound)\s+(\d{1,3})\s*(?:%|percent)?\s*(?:la\s+)?"
    r"(?:vei|vaikkum|set\s+pannu|pannu)$")
_BRIGHTNESS_SET_RE = re.compile(
    r"^(?:set\s+)?brightness\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?$")
_WEATHER_CITY_RES = [
    re.compile(r"^weather\s+(?:in|at|for)\s+(.+)$", re.I),
    re.compile(r"^(.+?)\s+weather(?:\s+enna)?$", re.I),
    re.compile(r"^(.+?)\s+la\s+weather\s+enna$", re.I),
]


def parse_instant_command(text):
    """Instant system command -> {"kind": ..., ...}, or None."""
    raw = " ".join((text or "").strip().split())
    t = _norm(raw)
    t = re.sub(r"\s+(please|sir)$", "", t)
    if t in _INSTANT_EXACT:
        return {"kind": _INSTANT_EXACT[t]}
    m = _VOLUME_SET_RE.match(t) or _VOLUME_SET_TA_RE.match(t)
    if m:
        return {"kind": "volume_set",
                "percent": max(0, min(100, int(m.group(1))))}
    m = _BRIGHTNESS_SET_RE.match(t)
    if m:
        return {"kind": "brightness_set",
                "percent": max(0, min(100, int(m.group(1))))}
    for rx in _WEATHER_CITY_RES:
        m = rx.match(raw.strip(" .!?"))
        if m:
            city = " ".join(m.group(1).strip().split())
            if city and len(city) <= 60 and city.lower() not in (
                    "today", "enna", "innai"):
                return {"kind": "weather", "city": city.title()
                        if city.isascii() else city}
    return None


# ---------------------------------------------------------------- point / pilot / screen
_POINT_RES = [
    re.compile(r"^(?:please\s+)?point\s+to\s+(?:the\s+)?(.+)$", re.I),
    re.compile(r"^(?:please\s+)?where\s+is\s+(?:the\s+)?(.+)$", re.I),
    re.compile(r"^enga\s+iru(?:ku|kku)\s+(.+)$", re.I),
    re.compile(r"^(.+?)\s+enga\s+iru(?:ku|kku)$", re.I),
    re.compile(r"^(.+?)\s+எங்கே\s+இருக்கு$"),
    re.compile(r"^(.+?)(?:-ஐ|ஐ)?\s+காட்டு$"),
]


def parse_point_command(text):
    """'point to the search box' -> {"target": "search box"}, or None."""
    raw = " ".join((text or "").strip().split()).strip(" .!?")
    for rx in _POINT_RES:
        m = rx.match(raw)
        if m:
            target = m.group(1).strip().strip("\"'")
            target = re.sub(r"\s+(please|sir)$", "", target, flags=re.I)
            if target and len(target) <= 120:
                return {"target": target}
    return None


_PILOT_RE = re.compile(
    r"^pilot\s+mode(?:-la\s+|\s*[-.:]\s*|\s+la\s+|\s+)(.+)$", re.I)


def parse_pilot_command(text):
    """'Pilot mode. open notepad' -> {"goal": ...}, or None."""
    raw = " ".join((text or "").strip().split())
    m = _PILOT_RE.match(raw)
    if m and m.group(1).strip():
        return {"goal": m.group(1).strip()}
    return None


_SCREEN_EXPLAIN = {
    "what's on my screen", "whats on my screen",
    "what is on my screen", "explain my screen",
    "screen-la enna iruku", "screen la enna iruku",
    "screen enna iruku", "ஸ்கிரீனில் என்ன இருக்கு",
    "திரையில் என்ன இருக்கு",
}


def parse_screen_explain(text):
    t = _norm(text).replace("’", "'")
    t = re.sub(r"\s+(please|sir)$", "", t)
    return t in _SCREEN_EXPLAIN


_BRIEF_EXACT = {"morning brief", "kaalai brief", "kaalai vanakkam brief",
                "காலை ப்ரீஃப்", "morning briefing"}


def parse_morning_brief(text):
    return _norm(text) in _BRIEF_EXACT


# ---------------------------------------------------------------- Call Me (agentring)
_CALL_EXACT = {
    "call me", "enakku call pannu", "enakku call pannunga",
    "phone-ku call pannu", "phone ku call pannu",
    "எனக்கு கால் பண்ணு", "எனக்கு கால் பண்ணுங்க",
}
_CALL_WHEN_DONE = {
    "call me when done", "call me when finished",
    "mudinjadhum call pannu", "mudinjadhum enakku call pannu",
    "வேலை முடிந்ததும் கால் பண்ணு",
}
_MESSAGE_RES = [
    re.compile(r"^message\s+me\s+(.+)$", re.I),
    re.compile(r"^enakku\s+message\s+pannu\s+(.+)$", re.I),
    re.compile(r"^எனக்கு\s+மெசேஜ்\s+பண்ணு\s+(.+)$"),
]


def parse_callme_command(text):
    """'call me' / 'call me when done' / 'message me X' -> dict/None."""
    raw = " ".join((text or "").strip().split())
    t = _norm(raw)
    t = re.sub(r"\s+(please|sir)$", "", t)
    if t in _CALL_EXACT:
        return {"kind": "call"}
    if t in _CALL_WHEN_DONE:
        return {"kind": "arm_completion"}
    for rx in _MESSAGE_RES:
        m = rx.match(raw.strip(" .!?"))
        if m and m.group(1).strip():
            return {"kind": "message", "text": m.group(1).strip()[:1000]}
    return None


# ---------------------------------------------------------------- Builder
_BUILDER_TEMPLATES = ("portfolio", "landing", "todo", "calculator",
                      "expense")
_BUILDER_RES = [
    re.compile(r"^(?:builder|build|create|make)\s+(?:a\s+|an\s+|my\s+)?"
               r"(portfolio|landing|todo|calculator|expense)"
               r"(?:\s+(?:website|site|app|page))?"
               r"(?:\s+(?:called|named)\s+(.+?))?[.!]*$", re.I),
    re.compile(r"^(portfolio|landing|todo|calculator|expense)\s+"
               r"(?:website\s+|site\s+|app\s+)?"
               r"(?:create|build|make)\s+pannu(?:nga)?[.!]*$", re.I),
    re.compile(r"^website\s+create\s+pannu(?:nga)?[.!]*$", re.I),
]


def parse_builder_command(text):
    """'build a portfolio website' / 'todo app create pannu' /
    'website create pannu' -> {template, name} or None (v0.7.0)."""
    raw = " ".join((text or "").strip().split())
    for rx in _BUILDER_RES:
        m = rx.match(raw)
        if not m:
            continue
        groups = m.groups()
        if not groups:  # bare "website create pannu"
            return {"template": "portfolio", "name": "My Portfolio"}
        template = groups[0].lower()
        name = (groups[1].strip() if len(groups) > 1 and groups[1]
                else f"My {template.title()}")
        return {"template": template, "name": name[:80]}
    return None
