"""Path safety, destructive-action detection, secret redaction, audit log."""
import re
from pathlib import Path

DESTRUCTIVE_KEYWORDS = [
    "delete", "overwrite", "install", "send email", "message",
    "purchase", "buy", "shutdown", "format", "admin",
]

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)(api[_-]?key|authorization|bearer|password|secret|token)\s*[:=]?\s*\S+"),
]


def redact(text) -> str:
    out = str(text or "")
    for pat in _SECRET_PATTERNS:
        out = pat.sub(lambda m: (m.group(1) + "=[redacted]") if m.lastindex else "[redacted]", out)
    return out[:2000]


def destructive_keyword(text: str):
    low = (text or "").lower()
    for kw in DESTRUCTIVE_KEYWORDS:
        if re.search(r"\b" + re.escape(kw) + r"\b", low):
            return kw
    return None


def resolve_inside(workspace_root: str, path: str):
    """Resolve `path` (relative to workspace or absolute) and return a Path
    guaranteed inside workspace_root, or None if it escapes."""
    root = Path(workspace_root).expanduser().resolve()
    p = Path(path or ".").expanduser()
    candidate = p.resolve() if p.is_absolute() else (root / p).resolve()
    if candidate == root or root in candidate.parents:
        return candidate
    return None


def audit(db, action: str, detail: str = ""):
    from ..models import AuditLog

    db.add(AuditLog(action=action, detail=redact(detail)))
    db.commit()
