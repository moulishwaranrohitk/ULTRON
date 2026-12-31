"""Local-demo rule brain. Used ONLY when no LLM provider is configured.
It never pretends to be an LLM; every reply is labelled mode='local-demo' by callers."""
import re
from datetime import datetime

HELP = ("I'm ULTRON in local-demo mode, Sir (no AI brain connected yet). I can really do these:\n"
        "• 'what time is it' / 'what is the date'\n"
        "• 'status' — backend, provider and task counts\n"
        "• 'remember <something>' / 'nyabagam vechuko ...' — saves it to memory\n"
        "• 'what do you remember' / 'enna nyabagam iruku' — recalls saved memories\n"
        "• 'create task <title>' — creates and runs a task\n"
        "• 'open chrome' / 'chrome open pannu' — opens apps and websites\n"
        "• 'Hey Ultron' / 'Daddy is home' — wake phrases\n"
        "• 'help' — this list\n"
        "For full AI answers with no API key and no Ollama, open the ULTRON Brain "
        "page, download the built-in brain once, and press Start. Or add a "
        "provider key to backend/.env and pick it in Settings.")


def demo_reply(message, memories=None, status_line=""):
    text = (message or "").strip()
    low = text.lower()
    now = datetime.now().astimezone()
    if re.search(r"\b(hi|hello|hey)\b", low) and len(low) < 30:
        return "Hello, Sir. I'm ULTRON running in local-demo mode. Type 'help' to see what I can do right now."
    if "time" in low:
        return f"The current time is {now.strftime('%I:%M %p')}, Sir ({now.tzname()})."
    if "date" in low or "what day" in low:
        return f"Today is {now.strftime('%A, %d %B %Y')}, Sir."
    if low in ("help", "?", "commands") or "what can you do" in low:
        return HELP
    if "status" in low:
        return "ULTRON status, Sir: " + (status_line or "backend ok, local-demo mode (no LLM key configured).")
    if "remember" in low or "recall" in low or "memory" in low or "memories" in low:
        if not memories:
            return "I don't have any memories saved yet, Sir. Say 'remember <something>' and I'll store it."
        lines = "\n".join(f"• {m.key}: {m.value}" for m in memories)
        return f"Here's what I remember, Sir:\n{lines}"
    if "thank" in low:
        return "You're welcome, Sir."
    return ("I'm in local-demo mode, Sir, because no AI brain is connected yet, "
            "so I can't truly answer that yet — and I won't pretend I can.\n"
            "Easiest fix: open the ULTRON Brain page, download the built-in free "
            "brain once, and press Start — then chat and Operator vision run "
            "inside ULTRON itself. (Or add a provider API key to backend/.env.)\n"
            "Meanwhile type 'help' for things I can really do locally "
            "(time, status, remember/recall, create task).")
