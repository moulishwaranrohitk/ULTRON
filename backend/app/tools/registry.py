"""Real tools: web fetch/search, workspace file access, text extraction."""
import html as html_lib
import re
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx

SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", ".next", "dist", "target"}
TEXT_EXTS = {".txt", ".md", ".py", ".js", ".jsx", ".ts", ".tsx", ".json", ".html", ".css",
             ".toml", ".yaml", ".yml", ".ini", ".cfg", ".rs", ".java", ".c", ".cpp", ".h",
             ".sh", ".bat", ".ps1", ".env.example", ".gitignore", ".csv", ".xml", ".sql"}
HEADERS = {"User-Agent": "Mozilla/5.0 (ULTRON personal assistant)"}


def valid_http_url(url):
    try:
        u = urlparse(url or "")
        return u.scheme in ("http", "https") and bool(u.netloc)
    except Exception:
        return False


def html_to_text(raw):
    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw)
    title = html_lib.unescape(re.sub(r"\s+", " ", title_m.group(1)).strip()) if title_m else ""
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    body = re.sub(r"(?s)<[^>]+>", " ", body)
    text = html_lib.unescape(body)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return title, text


def fetch_url(url, timeout=20.0):
    """Returns {url,title,text}. Raises ValueError on bad URL, httpx errors propagate."""
    if not valid_http_url(url):
        raise ValueError("URL must start with http:// or https://")
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=HEADERS) as client:
        r = client.get(url)
        r.raise_for_status()
        raw = r.text
    title, text = html_to_text(raw)
    return {"url": url, "title": title or url, "text": text[:8000]}


def ddg_search(query, timeout=20.0, limit=8):
    """DuckDuckGo HTML search. Returns [{title,url,snippet}]. Raises on network failure."""
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=HEADERS) as client:
        r = client.get(url)
        r.raise_for_status()
        raw = r.text
    results = []
    for m in re.finditer(r'(?is)<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', raw):
        href, title = html_lib.unescape(m.group(1)), html_lib.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if "uddg=" in href:
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        if href.startswith("//"):
            href = "https:" + href
        results.append({"title": title, "url": href, "snippet": ""})
        if len(results) >= limit:
            break
    snippets = [html_lib.unescape(re.sub(r"<[^>]+>", "", s)).strip()
                for s in re.findall(r'(?is)<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', raw)]
    for i, s in enumerate(snippets[:len(results)]):
        results[i]["snippet"] = re.sub(r"\s+", " ", s)
    return results


def is_text_file(path: Path):
    return path.suffix.lower() in TEXT_EXTS or path.name in ("README", "LICENSE", ".env.example")


def read_text(path: Path, cap=200_000):
    data = path.read_bytes()[:cap + 1]
    truncated = len(data) > cap
    return data[:cap].decode("utf-8", errors="replace"), truncated


def list_dir(path: Path, root: Path):
    entries = []
    for child in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        try:
            size = child.stat().st_size if child.is_file() else 0
        except OSError:
            size = 0
        entries.append({"name": child.name,
                        "path": child.relative_to(root).as_posix() if child != root else ".",
                        "is_dir": child.is_dir(), "size": size})
    return entries


def walk_files(root: Path, limit=500):
    out = []
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        try:
            size = p.stat().st_size if p.is_file() else 0
        except OSError:
            continue
        out.append({"path": p.relative_to(root).as_posix(), "is_dir": p.is_dir(), "size": size})
        if len(out) >= limit:
            break
    return out


def search_files(root: Path, query, limit=100):
    results, q = [], query.lower()
    for p in sorted(root.rglob("*")):
        if len(results) >= limit:
            break
        if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if not is_text_file(p):
            continue
        try:
            if p.stat().st_size > 1_000_000:
                continue
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            if q in line.lower():
                results.append({"path": p.relative_to(root).as_posix(), "line": i,
                                "snippet": line.strip()[:300]})
                if len(results) >= limit:
                    break
    return results


def summarize_text(text, max_sentences=5):
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    return " ".join(sentences[:max_sentences])[:1500]
