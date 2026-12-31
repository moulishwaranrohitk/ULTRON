"""Builder Agent core — real files, real checks, no fake buttons.

Safety model (Sir's mixed autonomy):
- Projects are created ONLY inside the builder root
  (ULTRON_BUILDER_ROOT env, else <ULTRON>/projects-built).
- Slug is sanitised; path traversal is refused.
- Creating needs explicit confirm=True from the API/chat command
  (Sir's own "build ..." command is that approval); an existing
  project is never overwritten without overwrite=True.
- No arbitrary shell: checks are file/HTML validation plus
  `node --check` on the project's own app.js when node exists.
- Preview is served by the backend on localhost only.
"""
import html
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from ..config import PROJECT_ROOT

TEMPLATES = {
    "portfolio": "Personal portfolio — hero, skills, projects, contact",
    "landing": "Product / small-business landing page with enquiry form",
    "todo": "To-do app — add, complete, delete, saved in the browser",
    "calculator": "Calculator — working buttons and keyboard support",
    "expense": "Expense tracker — add expenses, total, saved locally",
}

_CSS = """*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:#070d1d;color:#e2e8f0}
header{padding:64px 24px 32px;text-align:center;background:radial-gradient(600px 300px at 50% 0,#164e63,transparent)}
h1{font-size:44px;margin:0 0 8px;background:linear-gradient(90deg,#67e8f9,#a78bfa);-webkit-background-clip:text;background-clip:text;color:transparent}
main{max-width:880px;margin:0 auto;padding:24px;display:grid;gap:16px}
.card{background:#0f172acc;border:1px solid #164e63;border-radius:16px;padding:20px}
button{background:linear-gradient(90deg,#0891b2,#7c3aed);color:#fff;border:0;border-radius:10px;padding:10px 18px;cursor:pointer;font-weight:600}
input,textarea{width:100%;padding:10px;border-radius:10px;border:1px solid #334155;background:#020617;color:#e2e8f0;margin:6px 0}
.row{display:flex;gap:10px;flex-wrap:wrap}.row>*{flex:1}
li{margin:8px 0}.done{text-decoration:line-through;opacity:.55}
.keys{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.keys button{padding:16px;font-size:18px}
#display{font-size:32px;text-align:right;padding:14px;background:#020617;border-radius:12px;min-height:64px;word-break:break-all}
footer{text-align:center;color:#64748b;padding:24px;font-size:13px}
"""

_BODIES = {
    "portfolio": ("""<section class="card"><h2>About</h2><p id="about">I build useful software and AI projects.</p></section>
<section class="card"><h2>Skills</h2><ul><li>Python</li><li>JavaScript</li><li>AI &amp; Data Science</li></ul></section>
<section class="card"><h2>Projects</h2><ul><li><b>ULTRON</b> — personal AI desktop assistant</li><li><b>OpsPilot-AI</b> — agent operations platform</li></ul></section>
<section class="card"><h2>Contact</h2><p>Say hello — <button onclick="hello()">Say hello</button></p><p id="msg"></p></section>""",
                  "function hello(){document.getElementById('msg').textContent='Hello! Thanks for visiting.';}"),
    "landing": ("""<section class="card"><h2>Why choose us?</h2><ul><li>Fast, friendly service</li><li>Transparent pricing</li><li>Support when you need it</li></ul></section>
<section class="card"><h2>Enquire</h2><input id="name" placeholder="Your name"><input id="phone" placeholder="Phone number">
<textarea id="need" placeholder="What do you need?"></textarea><button onclick="send()">Send enquiry</button><p id="msg"></p></section>""",
                "function send(){var n=document.getElementById('name').value.trim();"
                "document.getElementById('msg').textContent=n?('Thanks '+n+'! We will contact you soon.'):'Please enter your name.';}"),
    "todo": ("""<section class="card"><h2>My tasks</h2><div class="row"><input id="task" placeholder="New task" onkeydown="if(event.key==='Enter')add()">
<button onclick="add()">Add</button></div><ul id="list"></ul></section>""",
             "var tasks=JSON.parse(localStorage.getItem('tasks')||'[]');"
             "function save(){localStorage.setItem('tasks',JSON.stringify(tasks));render();}"
             "function add(){var v=document.getElementById('task').value.trim();if(!v)return;tasks.push({t:v,d:false});document.getElementById('task').value='';save();}"
             "function toggle(i){tasks[i].d=!tasks[i].d;save();}function del(i){tasks.splice(i,1);save();}"
             "function render(){document.getElementById('list').innerHTML=tasks.map(function(x,i){"
             "return '<li class=\"'+(x.d?'done':'')+'\"><label><input type=\"checkbox\" '+(x.d?'checked':'')+' onchange=\"toggle('+i+')\"> '+x.t.replace(/</g,'&lt;')+'</label> <button onclick=\"del('+i+')\">Delete</button></li>';}).join('')||'<li>No tasks yet.</li>';}render();"),
    "calculator": ("""<section class="card"><div id="display">0</div><div class="keys" id="keys"></div></section>""",
                   "var expr='';var keys=['7','8','9','/','4','5','6','*','1','2','3','-','0','.','=','+','C'];"
                   "var box=document.getElementById('keys');keys.forEach(function(k){var b=document.createElement('button');b.textContent=k;b.onclick=function(){press(k);};box.appendChild(b);});"
                   "function show(){document.getElementById('display').textContent=expr||'0';}"
                   "function press(k){if(k==='C'){expr='';}else if(k==='='){try{expr=String(Function('return ('+expr+')')());}catch(e){expr='Error';}}else{if(expr==='Error')expr='';expr+=k;}show();}"
                   "document.addEventListener('keydown',function(e){if(/^[0-9.+\\-*/]$/.test(e.key))press(e.key);if(e.key==='Enter')press('=');if(e.key==='Escape')press('C');});show();"),
    "expense": ("""<section class="card"><h2>Add expense</h2><div class="row"><input id="what" placeholder="What for?">
<input id="amt" type="number" placeholder="Amount (Rs.)"></div><button onclick="add()">Add expense</button>
<h3>Total: Rs. <span id="total">0</span></h3><ul id="list"></ul></section>""",
                "var items=JSON.parse(localStorage.getItem('expenses')||'[]');"
                "function save(){localStorage.setItem('expenses',JSON.stringify(items));render();}"
                "function add(){var w=document.getElementById('what').value.trim();var a=parseFloat(document.getElementById('amt').value);"
                "if(!w||isNaN(a)||a<=0)return;items.push({w:w,a:a});document.getElementById('what').value='';document.getElementById('amt').value='';save();}"
                "function del(i){items.splice(i,1);save();}"
                "function render(){var t=0;document.getElementById('list').innerHTML=items.map(function(x,i){t+=x.a;"
                "return '<li>'+x.w.replace(/</g,'&lt;')+' — Rs. '+x.a+' <button onclick=\"del('+i+')\">Delete</button></li>';}).join('')||'<li>No expenses yet.</li>';"
                "document.getElementById('total').textContent=t;}render();"),
}


class BuilderError(Exception):
    pass


def builder_root() -> Path:
    env = (os.environ.get("ULTRON_BUILDER_ROOT") or "").strip()
    return Path(env) if env else PROJECT_ROOT / "projects-built"


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return slug[:60].strip("-")


def _project_dir(slug: str) -> Path:
    if not slug or slug != slugify(slug):
        raise BuilderError("Invalid project name, Sir.")
    root = builder_root().resolve()
    path = (root / slug).resolve()
    if path.parent != root:
        raise BuilderError("Project path escapes the builder folder, Sir.")
    return path


def plan_project(template: str, name: str) -> dict:
    template = (template or "").strip().lower()
    if template not in TEMPLATES:
        raise BuilderError(
            f"Unknown template '{template}', Sir. Choose: "
            + ", ".join(TEMPLATES))
    slug = slugify(name) or template
    return {"template": template, "description": TEMPLATES[template],
            "name": (name or template).strip(), "slug": slug,
            "folder": str(_project_dir(slug)),
            "files": ["index.html", "style.css", "app.js", "README.md"],
            "exists": _project_dir(slug).exists(),
            "preview_url": f"/builder-preview/{slug}/index.html"}


def create_project(template: str, name: str, confirm=False,
                   overwrite=False) -> dict:
    if not confirm:
        raise BuilderError(
            "Approval needed, Sir: confirm creating the project files.")
    plan = plan_project(template, name)
    folder = _project_dir(plan["slug"])
    if folder.exists() and any(folder.iterdir()) and not overwrite:
        raise BuilderError(
            f"'{plan['slug']}' already exists, Sir. Pick another name "
            "or approve overwrite.")
    folder.mkdir(parents=True, exist_ok=True)
    title = html.escape(plan["name"])
    body, js = _BODIES[plan["template"]]
    files = {
        "index.html": ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
                       "<meta charset=\"utf-8\">\n<meta name=\"viewport\" "
                       "content=\"width=device-width, initial-scale=1\">\n"
                       f"<title>{title}</title>\n"
                       "<link rel=\"stylesheet\" href=\"style.css\">\n"
                       "</head>\n<body>\n<header>"
                       f"<h1>{title}</h1><p>{html.escape(TEMPLATES[plan['template']])}</p>"
                       f"</header>\n<main>\n{body}\n</main>\n"
                       "<footer>Built with ULTRON Builder, Sir.</footer>\n"
                       "<script src=\"app.js\"></script>\n</body>\n</html>\n"),
        "style.css": _CSS,
        "app.js": js + "\n",
        "README.md": (f"# {plan['name']}\n\n{TEMPLATES[plan['template']]}.\n\n"
                      "Open `index.html` in a browser, or preview it from "
                      "ULTRON Projects > Builder. Edit the text in "
                      "`index.html`, colours in `style.css`, behaviour "
                      "in `app.js`.\n"),
    }
    for fname, content in files.items():
        (folder / fname).write_text(content, encoding="utf-8")
    manifest = {**plan, "created_at": datetime.now(timezone.utc).isoformat(),
                "files": sorted(files)}
    (folder / ".ultron-builder.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")
    result = check_project(plan["slug"])
    return {**manifest, "check": result}


def list_projects() -> list:
    root = builder_root()
    if not root.exists():
        return []
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        meta = {}
        mf = folder / ".ultron-builder.json"
        if mf.exists():
            try:
                meta = json.loads(mf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
        out.append({"slug": folder.name,
                    "name": meta.get("name", folder.name),
                    "template": meta.get("template", ""),
                    "folder": str(folder),
                    "preview_url": f"/builder-preview/{folder.name}/index.html",
                    "files": sorted(f.name for f in folder.iterdir()
                                    if f.is_file())})
    return out


def check_project(slug: str) -> dict:
    folder = _project_dir(slugify(slug))
    issues = []
    if not folder.exists():
        return {"slug": slug, "ok": False,
                "issues": ["Project folder does not exist."]}
    index = folder / "index.html"
    if not index.exists():
        issues.append("index.html is missing.")
        return {"slug": slug, "ok": False, "issues": issues}
    text = index.read_text(encoding="utf-8", errors="replace")
    if not text.lstrip().lower().startswith("<!doctype html"):
        issues.append("index.html has no <!DOCTYPE html>.")
    if "<title>" not in text.lower():
        issues.append("index.html has no <title>.")
    if "</html>" not in text.lower():
        issues.append("index.html is not closed with </html>.")
    for ref in re.findall(r'(?:href|src)="([^"#]+)"', text):
        if ref.startswith(("http://", "https://", "data:", "mailto:")):
            continue
        if not (folder / ref).exists():
            issues.append(f"Referenced file '{ref}' is missing.")
    js = folder / "app.js"
    if js.exists():
        node = shutil.which("node")
        if node:
            try:
                r = subprocess.run([node, "--check", str(js)],
                                   capture_output=True, text=True, timeout=15)
                if r.returncode != 0:
                    issues.append("app.js syntax error: "
                                  + (r.stderr or r.stdout).strip()[:300])
            except (OSError, subprocess.TimeoutExpired) as e:
                issues.append(f"Could not syntax-check app.js: {e}")
    return {"slug": slug, "ok": not issues, "issues": issues,
            "preview_url": f"/builder-preview/{slug}/index.html"}


def fix_project(slug: str, confirm=False) -> dict:
    """Auto-fix the safe, mechanical issues check_project finds."""
    if not confirm:
        raise BuilderError("Approval needed, Sir: confirm fixing files.")
    slug = slugify(slug)
    folder = _project_dir(slug)
    fixed = []
    index = folder / "index.html"
    if not index.exists():
        raise BuilderError("index.html is missing, Sir — rebuild instead.")
    text = index.read_text(encoding="utf-8", errors="replace")
    if not text.lstrip().lower().startswith("<!doctype html"):
        text = "<!DOCTYPE html>\n" + text
        fixed.append("Added <!DOCTYPE html>.")
    if "<title>" not in text.lower():
        text = re.sub(r"(<head[^>]*>)", r"\1<title>" + html.escape(slug)
                      + "</title>", text, count=1, flags=re.I)
        fixed.append("Added <title>.")
    if "</body>" not in text.lower():
        text += "\n</body>"
        fixed.append("Closed </body>.")
    if "</html>" not in text.lower():
        text += "\n</html>\n"
        fixed.append("Closed </html>.")
    index.write_text(text, encoding="utf-8")
    for ref in re.findall(r'(?:href|src)="([^"#]+)"', text):
        if ref.startswith(("http://", "https://", "data:", "mailto:")):
            continue
        target = (folder / ref).resolve()
        if target.parent == folder.resolve() and not target.exists():
            target.write_text(_CSS if ref.endswith(".css") else
                              "// Created by ULTRON Builder fix.\n",
                              encoding="utf-8")
            fixed.append(f"Created missing {ref}.")
    return {"slug": slug, "fixed": fixed, "check": check_project(slug)}


def preview_file(slug: str, filename: str) -> Path:
    folder = _project_dir(slugify(slug))
    target = (folder / filename).resolve()
    if folder.resolve() not in target.parents or not target.is_file():
        raise BuilderError("Preview file not found, Sir.")
    return target
