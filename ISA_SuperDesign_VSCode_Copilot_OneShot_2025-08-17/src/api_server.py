from fastapi import FastAPI, Query, HTTPException, Request, Cookie
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import StreamingResponse, Response, JSONResponse
from pydantic import BaseModel
import os, subprocess, sys, time, json, datetime

from .assistant import AssistantOrchestrator
from .auth import verify_credentials, create_token, decode_token
from .pipelines.ingest_eur_lex import ingest_eurlex_esg
from .pipelines.ingest_efrag import ingest_efrag_news
from .pipelines.ingest_gs1_standards_log import ingest_gs1_standards_log
from .metrics import METRICS

app = FastAPI(title="ISA Superdesign API")
orch = AssistantOrchestrator()

# --- Middleware: CORS, security headers, rate limiting, body size guard ---
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
MAX_BODY_BYTES = int(os.getenv("ISA_MAX_BODY_BYTES", "2097152"))
RATE_LIMIT_QPS = float(os.getenv("ISA_RATE_QPS", "5.0"))
_RL_BUCKET = {"tokens": RATE_LIMIT_QPS, "last": time.time()}

@app.middleware("http")
async def security_and_limits(request: Request, call_next):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Payload too large")
    if os.getenv('ISA_TEST_MODE')=='1':
        METRICS.inc('http_requests_total')
        resp: Response = await call_next(request)
    else:
        now = time.time()
        elapsed = now - _RL_BUCKET["last"]
        _RL_BUCKET["last"] = now
        _RL_BUCKET["tokens"] = min(RATE_LIMIT_QPS, _RL_BUCKET["tokens"] + elapsed * RATE_LIMIT_QPS)
        cost = 1.0
        if _RL_BUCKET["tokens"] < cost:
            raise HTTPException(status_code=429, detail="Too Many Requests")
        _RL_BUCKET["tokens"] -= cost
        METRICS.inc('http_requests_total')
        resp: Response = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options","nosniff")
    resp.headers.setdefault("X-Frame-Options","DENY")
    resp.headers.setdefault("Referrer-Policy","no-referrer")
    resp.headers.setdefault("Permissions-Policy","geolocation=(), microphone=(), camera=()")
    resp.headers.setdefault("Cache-Control","no-store")
    resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
    return resp

# Static UI
app.mount("/static", StaticFiles(directory="webui"), name="static")

class AskReq(BaseModel):
    question: str
    explain: bool = False

@app.post("/ask")
def ask(req: AskReq):
    if req.explain:
        ans, x = orch.ask(req.question, explain=True)
        METRICS.inc('ask_total')
        return {"answer": ans, **(x if isinstance(x, dict) else {"trace": x})}
    return {"answer": orch.ask(req.question)}

@app.post("/ui/chat/ask", response_class=HTMLResponse)
async def chat_ask_ui(request: Request):
    form = await request.form()
    question = form.get("question", "")
    ans, x = orch.ask(question, explain=True)

    # Simple HTML escaping
    def esc(s):
        return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;').replace("'", '&#39;')

    html = f"""
    <div><em>You:</em> {esc(question)}</div>
    <div><strong>ISA:</strong> {esc(ans)}<details><summary>Trace</summary><pre>{esc(str(x))}</pre></details></div>
    """
    return HTMLResponse(content=html, status_code=200)

@app.post("/ui/chat/ask_stream_init", response_class=HTMLResponse)
async def chat_ask_stream_init_ui(request: Request):
    form = await request.form()
    question = form.get("question", "")

    # Simple HTML escaping
    def esc(s):
        return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;').replace("'", '&#39;')

    html = f"""
    <div><em>You:</em> {esc(question)}</div>
    <div><strong>ISA (stream):</strong> """
    return HTMLResponse(content=html, status_code=200)

# Streaming chat endpoint
class AskStreamReq(BaseModel):
    question: str
    model: str | None = None

@app.get("/ui/chat/ask_stream")
async def chat_ask_stream_ui(request: Request):
    from .llm_client import OpenRouterClient
    client = OpenRouterClient()
    q = request.query_params.get("question", "")

    async def iter_chunks():
        try:
            import requests, json as _json
            if client.stub:
                ans, trace = orch.ask(q, explain=True)
                yield f"data: {ans}</div>\n\n"
                yield f"data: <details><summary>Trace</summary><pre>{trace}</pre></details>\n\n"
                return

            headers = {"Authorization": f"Bearer {client.api_key}", "HTTP-Referer":"https://local-isa","X-Title":"ISA Superdesign","Content-Type":"application/json"}
            payload = {"model": "openrouter/auto", "messages":[{"role":"user","content": q}], "stream": True}
            r = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload, stream=True, timeout=60)
            r.raise_for_status()

            for line in r.iter_lines():
                if not line: continue
                try:
                    line = line.decode("utf-8")
                    if line.startswith("data:"):
                        line = line[5:].strip()
                        if line == "[DONE]":
                            break
                        j = _json.loads(line)
                        if "choices" in j and j["choices"][0]["delta"] and "content" in j["choices"][0]["delta"]:
                            yield f"data: {j['choices'][0]['delta']['content']}\n\n"
                except Exception: pass
            yield "data: </div>\n\n"
        except Exception as e:
            yield f"data: <strong>Error:</strong> {e}\n\n"

    return StreamingResponse(iter_chunks(), media_type="text/event-stream")

# UI routes
@app.get("/ui", response_class=HTMLResponse)
def ui_root():
    return '<meta http-equiv="refresh" content="0; url=/ui/users" />'

@app.get("/ui/users", response_class=HTMLResponse)
def ui_users():
    with open("webui/users.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/ui/admin", response_class=HTMLResponse)
def ui_admin(isa_token: str | None = Cookie(default=None)):
    role = get_user_role(isa_token)
    if role != "admin":
        return HTMLResponse('<div class="wrap"><h3>Admin only</h3><p>Please <a href="/ui/login">login</a> as admin.</p></div>', status_code=403)
    with open("webui/admin.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/ui/alerts", response_class=HTMLResponse)
def ui_alerts():
    with open("webui/alerts.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/ui/login", response_class=HTMLResponse)
def ui_login():
    with open("webui/login.html", "r", encoding="utf-8") as f:
        return f.read()

# Tokens
@app.post("/tokens/generate")
def tokens_generate():
    proc = subprocess.run([sys.executable, "scripts/generate_tokens.py"], capture_output=True, text=True)
    return {"ok": proc.returncode == 0, "stdout": proc.stdout, "stderr": proc.stderr}

@app.get("/tokens.css")
def tokens_css():
    path = "webui/tokens.css"
    if os.path.exists(path):
        return FileResponse(path, media_type="text/css")
    return {"error": "tokens.css not found"}

# Memory browser
@app.get("/memory")
def memory(query: str = Query(default="")):
    items = []
    g = orch.memory.dump_graph()
    for name, ent in g.get("entities", {}).items():
        if query and (query.lower() not in name.lower() and all(query.lower() not in o.lower() for o in ent.get("observations",[]))):
            continue
        preview = " ".join(ent.get("observations", [])[:1])[:140]
        items.append({"name": name, "type": ent.get("type","unknown"), "preview": preview})
    items = sorted(items, key=lambda x: x["name"].lower())[:200]
    return {"items": items}

@app.post("/ui/memory/search", response_class=HTMLResponse)
async def memory_search_ui(request: Request):
    form = await request.form()
    query = form.get("query", "")
    items = []
    g = orch.memory.dump_graph()
    for name, ent in g.get("entities", {}).items():
        if query and (query.lower() not in name.lower() and all(query.lower() not in o.lower() for o in ent.get("observations",[]))):
            continue
        preview = " ".join(ent.get("observations", [])[:1])[:140]
        items.append({"name": name, "type": ent.get("type","unknown"), "preview": preview})
    items = sorted(items, key=lambda x: x["name"].lower())[:200]

    html = ""
    for item in items:
        html += f"<li>[{item['name']}] {item['type']} — {item['preview']}</li>"
    return HTMLResponse(content=html, status_code=200)

# Document generation
class DocReq(BaseModel):
    title: str
    outline: str = ""

@app.post("/doc/generate")
def doc_generate(req: DocReq):
    q = f"Draft a markdown document titled '{req.title}'. Use this outline (optional): {req.outline}. Be concise, executive-ready, cite relevant GS1 standards and ESG attributes where appropriate."
    ans, _x = orch.ask(q, explain=True)
    md = f"# {req.title}\n\n{ans}\n"
    os.makedirs("artifacts/docs", exist_ok=True)
    fname = f"artifacts/docs/{int(time.time())}_{req.title.replace(' ','_')}.md"
    with open(fname, "w", encoding="utf-8") as f:
        f.write(md)
    return {"markdown": md, "download": f"/download/{os.path.basename(fname)}"}

@app.post("/ui/doc/generate", response_class=HTMLResponse)
async def doc_generate_ui(request: Request):
    form = await request.form()
    title = form.get("title", "Untitled")
    outline = form.get("outline", "")
    q = f"Draft a markdown document titled '{title}'. Use this outline (optional): {outline}. Be concise, executive-ready, cite relevant GS1 standards and ESG attributes where appropriate."
    ans, _x = orch.ask(q, explain=True)
    md = f"# {title}\n\n{ans}\n"
    os.makedirs("artifacts/docs", exist_ok=True)
    fname = f"artifacts/docs/{int(time.time())}_{title.replace(' ','_')}.md"
    with open(fname, "w", encoding="utf-8") as f:
        f.write(md)

    download_url = f"/download/{os.path.basename(fname)}"
    html = f"""
    <pre id="doc-out">{md}</pre>
    <a id="dl-link" href="{download_url}" download>Download</a>
    """
    return HTMLResponse(content=html, status_code=200)

@app.get("/download/{fname}")
def download_doc(fname: str):
    if ".." in fname or "/" in fname or "\\" in fname:
        raise HTTPException(status_code=400, detail="invalid filename")
    path = os.path.join("artifacts/docs", fname)
    if os.path.exists(path):
        return FileResponse(path, media_type="text/markdown", filename=fname)
    return {"error": "not found"}

# Semantic search
class SearchReq(BaseModel):
    query: str
    focus: str | None = None

@app.post("/search")
def search(req: SearchReq):
    try:
        orch.rebuild_index_from_memory()
    except Exception:
        pass
    hits = []
    try:
        hits = orch.retriever.search(req.query, k=8)
    except Exception:
        hits = []
    results = []
    for h in hits:
        results.append({"id": h.get("id"), "score": h.get("score", 0.0), "text": h.get("text","")[:300], "title": h.get("meta",{}).get("type")})
    return {"results": results}

@app.post("/ui/esg/search", response_class=HTMLResponse)
async def esg_search_ui(request: Request):
    form = await request.form()
    query = form.get("query", "")
    try:
        orch.rebuild_index_from_memory()
    except Exception:
        pass
    hits = []
    try:
        hits = orch.retriever.search(query, k=8)
    except Exception:
        hits = []

    html = ""
    for h in hits:
        title = h.get("meta",{}).get("type") or h.get("id")
        score = h.get("score", 0.0)
        text = h.get("text","")[:300]
        html += f"""<div class="alert"><strong>{title}</strong> <span class="badge">{score:.2f}</span><div>{text}</div></div>"""
    return HTMLResponse(content=html, status_code=200)

# Simulation
class SimReq(BaseModel):
    type: str
    param: str

@app.post("/simulate")
def simulate(req: SimReq):
    base = [r for r in orch.retriever.search("sustainability ESG regulation", k=5)] if getattr(orch, "retriever", None) else []
    effect = 0.1 if "increase" in req.param.lower() or req.type=="regulation" else -0.05
    for r in base: r["score"] = float(r.get("score",0.0) + effect)
    summary = f"Applied scenario '{req.type}' with param '{req.param}'. Adjusted {len(base)} items by {effect:+.2f}."
    explanation = "Scores shifted to reflect increased regulatory pressure / adoption; tune with real model later."
    return {"summary": summary, "results": base, "explanation": explanation}

@app.post("/ui/simulate", response_class=HTMLResponse)
async def simulate_ui(request: Request):
    form = await request.form()
    sim_type = form.get("type", "")
    param = form.get("param", "")
    base = [r for r in orch.retriever.search("sustainability ESG regulation", k=5)] if getattr(orch, "retriever", None) else []
    effect = 0.1 if "increase" in param.lower() or sim_type=="regulation" else -0.05
    for r in base: r["score"] = float(r.get("score",0.0) + effect)
    summary = f"Applied scenario '{sim_type}' with param '{param}'. Adjusted {len(base)} items by {effect:+.2f}."
    explanation = "Scores shifted to reflect increased regulatory pressure / adoption; tune with real model later."

    import json
    html = f"""
    <p>{summary}</p>
    <p><small>{explanation}</small></p>
    <pre>{json.dumps(base, indent=2)}</pre>
    """
    return HTMLResponse(content=html, status_code=200)

# Alerts
ALERTS_FILE = "artifacts/alerts.jsonl"
def _read_alerts():
    items = []
    if os.path.exists(ALERTS_FILE):
        with open(ALERTS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                try: items.append(json.loads(line))
                except: pass
    return items

@app.get("/alerts")
def alerts_list():
    return {"items": _read_alerts()[::-1]}

class AlertReq(BaseModel):
    title: str
    message: str

@app.post("/alerts")
def alerts_add(req: AlertReq):
    os.makedirs("artifacts", exist_ok=True)
    rec = {"title": req.title, "message": req.message, "ts": datetime.datetime.utcnow().isoformat()+"Z"}
    with open(ALERTS_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec)+"\n")
    return {"ok": True, "item": rec}

# Feedback
FEEDBACK_FILE = "artifacts/feedback.jsonl"
class FeedbackReq(BaseModel):
    context: dict
    type: str
    value: str | None = None
    text: str | None = None

@app.post("/feedback")
def feedback_add(req: FeedbackReq):
    os.makedirs("artifacts", exist_ok=True)
    rec = {"context": req.context, "type": req.type, "value": req.value, "text": req.text, "ts": datetime.datetime.utcnow().isoformat()+"Z"}
    with open(FEEDBACK_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec)+"\n")
    return {"ok": True}

@app.get("/feedback")
def feedback_list():
    items = []
    if os.path.exists(FEEDBACK_FILE):
        with open(FEEDBACK_FILE, "r", encoding="utf-8") as f:
            for line in f:
                try: items.append(json.loads(line))
                except: pass
    return {"items": items[::-1]}

# Admin
@app.post("/admin/verify")
def admin_verify():
    proc = subprocess.run([sys.executable, "scripts/verify_credentials.py"], capture_output=True, text=True)
    try:
        data = json.loads(proc.stdout or "{}")
    except Exception:
        data = {"stdout": proc.stdout, "stderr": proc.stderr}
    return data

@app.post("/admin/ingest")
def admin_ingest():
    try: ingest_eurlex_esg(orch.memory, "ESG", limit=3)
    except Exception: pass
    try: ingest_efrag_news(orch.memory, limit=3)
    except Exception: pass
    try: ingest_gs1_standards_log(orch.memory)
    except Exception: pass
    try: orch.rebuild_index_from_memory()
    except Exception: pass
    return {"ok": True, "entities": len(orch.memory.dump_graph().get("entities",{}))}

@app.post("/admin/reindex")
def admin_reindex():
    try:
        orch.rebuild_index_from_memory()
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# Auth
@app.post("/auth/login")
def auth_login(body: dict):
    username = body.get("username",""); password = body.get("password","")
    role = verify_credentials(username, password)
    if not role: raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_token(username, role)
    resp = JSONResponse({"ok": True, "role": role})
    resp.set_cookie("isa_token", token, httponly=True, secure=False, samesite="lax", max_age=86400)
    return resp

@app.post("/auth/logout")
def auth_logout():
    resp = JSONResponse({"ok": True}); resp.delete_cookie("isa_token"); return resp

def get_user_role(token: str|None) -> str|None:
    if not token: return None
    ok, data = decode_token(token)
    if not ok: return None
    return data.get("role")

@app.get("/auth/me")
def auth_me(isa_token: str | None = Cookie(default=None)):
    role = get_user_role(isa_token)
    return {"role": role}

# Graph & Projects & Metrics
@app.get("/graph")
def graph_dump(): return orch.memory.dump_graph()

@app.get("/ui/graph", response_class=HTMLResponse)
def ui_graph():
    with open("webui/graph.html","r",encoding="utf-8") as f: return f.read()

PROJECTS_FILE = "artifacts/projects.jsonl"

@app.get("/ui/projects/new", response_class=HTMLResponse)
def new_project_ui():
    html = """
    <form hx-post="/projects" hx-target="#proj-list" hx-swap="innerHTML">
        <input type="text" name="title" placeholder="Project title" required>
        <textarea name="desc" placeholder="Note/description"></textarea>
        <button type="submit">Add Project</button>
    </form>
    """
    return HTMLResponse(content=html, status_code=200)

@app.get("/projects", response_class=HTMLResponse)
def projects_list_ui():
    items=[]
    if os.path.exists(PROJECTS_FILE):
        with open(PROJECTS_FILE,"r",encoding="utf-8") as f:
            for line in f:
                try: items.append(json.loads(line))
                except: pass

    html = ""
    for p in reversed(items[-50:]):
        html += f"""<div class="alert"><strong>{p.get('title','Untitled')}</strong><div>{p.get('desc','')}</div><small>{p.get('ts','')}</small></div>"""
    return HTMLResponse(content=html, status_code=200)

@app.post("/projects", response_class=HTMLResponse)
async def projects_add_ui(request: Request):
    form = await request.form()
    title = form.get("title")
    desc = form.get("desc", "")
    os.makedirs("artifacts", exist_ok=True)
    rec = {"ts": datetime.datetime.utcnow().isoformat()+"Z", "title": title, "desc": desc}
    with open(PROJECTS_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec)+"\n")

    return projects_list_ui()

@app.get("/metrics")
def metrics():
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(METRICS.render_prom(), media_type="text/plain")


@app.get("/health")
def health():
    return {"status": "ok", "ts": int(time.time())}

@app.get("/version")
def version():
    try:
        with open("VERSION","r",encoding="utf-8") as f:
            ver=f.read().strip()
    except Exception:
        ver="unknown"
    return {"version": ver}
