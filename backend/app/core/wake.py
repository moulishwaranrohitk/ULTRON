"""Wake phrases: "Hey Ultron" and "Daddy is home".

Shared contract with frontend/src/wake.ts and pet/ultron_pet.py (small
duplicated matchers, kept in sync by tests on the Python side and by the
identical phrase table on the JS/pet side).

Matching is deliberately strict: the phrase must START the utterance
(after normalising case/punctuation), so ordinary conversation mentioning
the words does not trigger ULTRON. Anything after the phrase is returned
as a follow-up command, e.g. "Hey Ultron open chrome" -> command
"open chrome".
"""
import re

# (phrase, kind) — longest first so "daddy is home" / "hey ultron wake
# up" win over their shorter prefixes. "hey ultra" covers the common
# speech-recognition mis-hearing of "Ultron" (pet listener grammar is
# owned separately and should mirror these variants).
WAKE_PHRASES = [
    ("daddy is home", "home"),
    ("daddys home", "home"),
    ("hey ultron wake up", "hey"),
    ("hey ultra wake up", "hey"),
    ("ultron wake up", "hey"),
    ("ultra wake up", "hey"),
    ("wake up ultron", "hey"),
    ("wake up ultra", "hey"),
    ("hey ultron", "hey"),
    ("hey ultra", "hey"),
]

WAKE_REPLIES = {
    "home": "Welcome home, Sir. ULTRON is online.",
    "hey": "At your service, Sir.",
}


def normalize(text):
    """Lowercase, drop punctuation (keep Tamil script), collapse spaces.

    Apostrophes are removed without a space so "daddy's" -> "daddys".
    """
    t = (text or "").lower().replace("’", "'").replace("'", "")
    t = re.sub(r"[^a-z0-9\u0b80-\u0bff ]+", " ", t)
    return " ".join(t.split())


def match_wake(text):
    """Return {"kind", "phrase", "command"} or None.

    command is the normalised remainder after the wake phrase ("" if the
    utterance was only the wake phrase).
    """
    norm = normalize(text)
    if not norm:
        return None
    for phrase, kind in WAKE_PHRASES:
        if norm == phrase:
            return {"kind": kind, "phrase": phrase, "command": ""}
        if norm.startswith(phrase + " "):
            return {"kind": kind, "phrase": phrase,
                    "command": norm[len(phrase):].strip()}
    return None


def wake_reply(kind):
    return WAKE_REPLIES.get(kind, WAKE_REPLIES["hey"])
