"""Specialist agents. Each performs a real action or fails honestly."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from ..brain import providers
from ..brain.demo import demo_reply
from ..memory.store import current_settings, list_memories, save_memory
from ..models import Automation
from ..security.permissions import resolve_inside
from ..tools import registry as tools


class RecoverableError(Exception):
    """Transient failure (e.g. network) — the task engine retries once."""


AGENTS = [
    {"id": "research", "name": "Research Agent",
     "description": "Searches the web (DuckDuckGo) or fetches a URL and summarizes sources.",
     "capabilities": ["web search", "fetch URL", "summarize sources"], "status": "ready"},
    {"id": "coding", "name": "Coding Agent",
     "description": "Inspects project files in the workspace; running tests requires approval.",
     "capabilities": ["list files", "read files", "search code", "run tests (approval required)"],
     "status": "ready"},
    {"id": "browser", "name": "Browser Agent",
     "description": "Fetches a web page and extracts its title and readable text.",
     "capabilities": ["fetch URL", "extract text"], "status": "ready"},
    {"id": "file", "name": "File Agent",
     "description": "Lists, reads, searches and summarizes files inside the workspace.",
     "capabilities": ["list", "read", "search", "summarize"], "status": "ready"},
    {"id": "computer", "name": "Computer Agent",
     "description": "Desktop control. Limited: screenshot only where supported, no mouse/keyboard yet.",
     "capabilities": ["screenshot (where supported)"],
     "status": "limited: screenshot only where supported, no mouse/keyboard yet"},
    {"id": "automation", "name": "Automation Agent",
     "description": "Creates and lists scheduled automations.",
     "capabilities": ["create automation", "list automations"], "status": "ready"},
    {"id": "general", "name": "General Agent",
     "description": "General assistant chat via the configured LLM or local-demo brain.",
     "capabilities": ["chat", "remember/recall"], "status": "ready"},
]

URL_RE = re.compile(r"https?://[^\s\"']+")


def _url_from(text, payload):
    if payload.get("url"):
        return payload["url"]
    m = URL_RE.search(text or "")
    return m.group(0) if m else None


def _research(text, payload):
    url = _url_from(text, payload)
    try:
        if url:
            page = tools.fetch_url(url)
            return (f"{page['title']}\n{url}\n\n{tools.summarize_text(page['text'], 8)}")
        results = tools.ddg_search(text)
    except ValueError as e:
        raise RuntimeError(str(e))
    except httpx.HTTPError as e:
        raise RecoverableError(f"Web search unreachable (network error): {e}")
    if not results:
        return f"No web results found for '{text}'."
    lines = [f"Top web results for '{text}':"]
    for r in results:
        lines.append(f"\n• {r['title']}\n  {r['url']}\n  {r['snippet']}")
    return "\n".join(lines)


def _browser(text, payload):
    url = _url_from(text, payload)
    if not url:
        raise RuntimeError("Browser agent needs a URL (pass url or include one in the input).")
    try:
        page = tools.fetch_url(url)
    except ValueError as e:
        raise RuntimeError(str(e))
    except httpx.HTTPError as e:
        raise RecoverableError(f"Could not fetch {url}: {e}")
    return f"{page['title']}\n{url}\n\n{page['text'][:4000]}"


def _workspace_path(db, payload, text=""):
    settings = current_settings(db)
    root = Path(settings["workspace_root"]).resolve()
    rel = payload.get("path") or "."
    resolved = resolve_inside(str(root), rel)
    if resolved is None:
        raise RuntimeError(f"Path '{rel}' is outside the workspace root; access denied.")
    return root, resolved


def _file_agent(db, text, payload):
    root, target = _workspace_path(db, payload, text)
    low = text.lower()
    search_m = re.search(r"search(?: for)?\s+(.+)", low)
    if search_m and not payload.get("path"):
        q = search_m.group(1).strip(" '\"")
        hits = tools.search_files(root, q)
        if not hits:
            return f"No matches for '{q}' in the workspace."
        return "\n".join(f"{h['path']}:{h['line']}: {h['snippet']}" for h in hits[:50])
    if target.is_dir():
        entries = tools.list_dir(target, root)
        if not entries:
            return f"Directory '{target.relative_to(root).as_posix()}' is empty."
        lines = []
        for e in entries:
            suffix = "" if e["is_dir"] else " (%d bytes)" % e["size"]
            lines.append(("[dir] " if e["is_dir"] else "") + e["path"] + suffix)
        return "\n".join(lines)
    if target.is_file():
        if not tools.is_text_file(target):
            return f"'{target.name}' is not a text file I can read (size {target.stat().st_size} bytes)."
        content, truncated = tools.read_text(target, cap=200_000)
        if "summar" in low:
            return f"Summary of {target.relative_to(root).as_posix()}:\n{tools.summarize_text(content, 8)}"
        return content[:8000] + ("\n…[truncated]" if truncated or len(content) > 8000 else "")
    raise RuntimeError(f"Path '{payload.get('path')}' does not exist in the workspace.")


def _coding_agent(db, text, payload):
    root, target = _workspace_path(db, payload, text)
    if target.is_file():
        return _file_agent(db, text, payload)
    files = tools.walk_files(target, limit=500)
    if not files:
        return "No files found in that project folder yet."
    listing = "\n".join(f"{'[dir] ' if f['is_dir'] else ''}{f['path']}" for f in files[:200])
    readmes = [f for f in files if Path(f["path"]).name.lower().startswith("readme")]
    extra = ""
    if readmes:
        content, _ = tools.read_text(root / readmes[0]["path"], cap=50_000)
        extra = f"\n\n{readmes[0]['path']} summary:\n{tools.summarize_text(content, 6)}"
    return f"Project files ({len(files)} entries):\n{listing}{extra}"


def _computer_agent(db, text, payload):
    try:
        from PIL import ImageGrab  # optional; not a bundled dependency
        img = ImageGrab.grab()
        return f"Screenshot captured ({img.size[0]}x{img.size[1]}). View it via GET /api/computer/screenshot."
    except Exception:
        raise RuntimeError("Screenshot not supported on this platform "
                           "(no screen-capture tool available). Mouse/keyboard control is not implemented yet.")


def _automation_agent(db, text, payload):
    low = text.lower()
    if "list" in low:
        rows = db.query(Automation).order_by(Automation.id).all()
        if not rows:
            return "No automations exist yet."
        return "\n".join(f"#{a.id} {a.name} — every {a.schedule_minutes} min, "
                         f"{a.action_type}, {'enabled' if a.enabled else 'disabled'}, "
                         f"ran {a.run_count} time(s)" for a in rows)
    m = re.search(r"every\s+(\d+)\s*(minute|min|hour)", low)
    minutes = int(m.group(1)) * (60 if m and m.group(2) == "hour" else 1) if m else 60
    action = "status_check"
    if "memory" in low or "note" in low or "remember" in low:
        action = "memory_note"
    elif "task" in low:
        action = "task"
    name = text.strip()[:80] or "Automation"
    auto = Automation(name=name, description="Created by Automation Agent",
                      schedule_minutes=max(1, minutes), action_type=action, payload=text,
                      enabled=True,
                      next_run_at=datetime.now(timezone.utc) + timedelta(minutes=max(1, minutes)))
    db.add(auto)
    db.commit()
    db.refresh(auto)
    return (f"Created automation #{auto.id} '{auto.name}': runs '{action}' "
            f"every {auto.schedule_minutes} minute(s).")


def _general_agent(db, text, payload):
    settings = current_settings(db)
    remember_m = re.match(r"(?i)remember(?: that)?\s+(.+)", text.strip())
    if remember_m and not providers.is_configured(settings["provider"]):
        fact = remember_m.group(1).strip()
        key, value = (fact.split(" is ", 1) if " is " in fact else (" ".join(fact.split()[:3]), fact))
        save_memory(db, key.strip(), value.strip())
        return f"Saved to memory: {key.strip()} = {value.strip()}"
    if providers.is_configured(settings["provider"]):
        try:
            return providers.chat_llm(settings["provider"], settings["model"],
                                      [{"role": "user", "content": text}])
        except providers.ProviderError as e:
            raise RuntimeError(str(e))
    return demo_reply(text, memories=list_memories(db))


_EXECUTORS = {
    "research": lambda db, t, p: _research(t, p),
    "browser": lambda db, t, p: _browser(t, p),
    "file": _file_agent,
    "coding": _coding_agent,
    "computer": _computer_agent,
    "automation": _automation_agent,
    "general": _general_agent,
}


def execute_agent(db, agent_id, text, payload=None):
    fn = _EXECUTORS.get(agent_id or "general")
    if fn is None:
        raise RuntimeError(f"Unknown agent '{agent_id}'.")
    return fn(db, text or "", payload or {})
