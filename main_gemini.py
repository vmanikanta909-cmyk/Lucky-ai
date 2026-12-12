import os, sqlite3, json, datetime, difflib, ast, secrets
from pathlib import Path
from typing import Optional
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from integrations import init_tables, oauth_url, oauth_callback, yt_client, youtube_upload, youtube_analytics, trends, create_text_video

load_dotenv()
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
RETIRED_GEMINI_MODELS = {"gemini-2.5-flash", "gemini-2.5-flash-lite"}

def active_gemini_model() -> str:
    """Use Gemini 3.5 Flash-Lite by default and avoid retired 2.5 model overrides."""
    configured = os.getenv("GEMINI_MODEL", "").strip()
    if not configured or configured in RETIRED_GEMINI_MODELS:
        return DEFAULT_GEMINI_MODEL
    return configured

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv("LUCKYAI_DB_PATH", str(ROOT / "luckyai.db"))).resolve()
app = FastAPI(title="Lucky AI Personal Assistant", version="2.0.0")
init_tables()


def require_admin_token(token: Optional[str]) -> None:
    """Protect credential changes and code repair on the public hosting URL."""
    expected = os.getenv("LUCKYAI_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(503, "Owner protection is not configured. Add LUCKYAI_ADMIN_TOKEN in Render Environment first.")
    if not token or not secrets.compare_digest(token, expected):
        raise HTTPException(401, "Owner token is missing or incorrect. Enter the token configured in Render Environment.")


class IntegrationConfigIn(BaseModel):
    gemini_api_key: str = ""
    google_oauth_json: str = ""
    youtube_redirect_uri: str = ""

@app.get("/api/integrations/status")
def integration_status():
    import shutil
    return {"gemini":bool(os.getenv("GEMINI_API_KEY")),
            "google_oauth":bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET") and os.getenv("YOUTUBE_REDIRECT_URI")),
            "youtube_authorized":bool(yt_client()),
            "ffmpeg":bool(shutil.which("ffmpeg")),
            "video_renderer":"FFmpeg + Pillow" if shutil.which("ffmpeg") else "FFmpeg install required",
            "analytics":"YouTube OAuth required" if not yt_client() else "Connected; request analytics to verify"}

@app.post("/api/integrations/configure")
def configure_integrations(payload: IntegrationConfigIn, x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")):
    """Owner-only setup UI. Secrets are saved only on this backend, never returned to browser."""
    require_admin_token(x_admin_token)
    updates={}
    if payload.gemini_api_key.strip():
        updates["GEMINI_API_KEY"]=payload.gemini_api_key.strip()
    if payload.google_oauth_json.strip():
        try:
            doc=json.loads(payload.google_oauth_json)
            block=doc.get("installed") or doc.get("web") or doc
            cid=block.get("client_id"); secret=block.get("client_secret")
            if not cid or not secret: raise ValueError("JSON must contain client_id and client_secret under web/installed")
            updates["GOOGLE_CLIENT_ID"]=cid; updates["GOOGLE_CLIENT_SECRET"]=secret
        except Exception as e: raise HTTPException(400,"Google OAuth JSON invalid: "+str(e)[:180])
    if payload.youtube_redirect_uri.strip(): updates["YOUTUBE_REDIRECT_URI"]=payload.youtube_redirect_uri.strip()
    if not updates: raise HTTPException(400,"Enter Gemini key, upload Google OAuth JSON, or add redirect URI")
    envfile=ROOT/".env"
    existing={}
    if envfile.exists():
        for line in envfile.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k,v=line.split("=",1); existing[k.strip()]=v.strip().strip('"')
    existing.update(updates)
    envfile.write_text("\n".join(f'{k}={json.dumps(v)}' for k,v in existing.items())+"\n",encoding="utf-8")
    try: envfile.chmod(0o600)
    except Exception: pass
    for k,v in updates.items(): os.environ[k]=v
    return {"saved":True,"updated":list(updates.keys()),"restart_required":bool("GOOGLE_CLIENT_ID" in updates or "GOOGLE_CLIENT_SECRET" in updates),"message":"Secrets saved on backend only. Restart server, then Connect Google/YouTube."}

def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con=sqlite3.connect(DB, timeout=20); con.row_factory=sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, role TEXT, content TEXT, created TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, content TEXT UNIQUE, approved INTEGER DEFAULT 1, created TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT, done INTEGER DEFAULT 0, created TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS bot_runs(id INTEGER PRIMARY KEY, bot TEXT, input TEXT, output TEXT, created TEXT)""")
    con.commit(); return con

class ChatIn(BaseModel):
    message: str
    language: str = "auto"
class MemoryIn(BaseModel):
    content: str
class TaskIn(BaseModel):
    title: str
class RepairIn(BaseModel):
    error_log: str = Field(min_length=1, max_length=12000)
    owner_approved: bool = False
    repair_id: str = ""

class RepairApplyIn(BaseModel):
    repair_id: str = Field(min_length=1, max_length=100)
    owner_approved: bool = False

# Self-repair is deliberately approval-gated and restricted to a small allowlist.
REPAIR_ALLOWLIST = {"main_gemini.py", "integrations.py"}
REPAIR_PENDING = {}
REPAIR_DIR = ROOT / "repair_backups"

@app.get("/")
def home(): return FileResponse(ROOT/"index.html")

@app.get("/api/health")
def health():
    return {"status":"online","ai_configured":bool(os.getenv("GEMINI_API_KEY")),"gemini_model":active_gemini_model(),"database":"sqlite","time":datetime.datetime.now(datetime.timezone.utc).isoformat(),"app_version":app.version}

@app.post("/api/chat")
async def chat(payload: ChatIn):
    con=db()
    mem=[r["content"] for r in con.execute("SELECT content FROM memories WHERE approved=1 ORDER BY id DESC LIMIT 20")]
    recent=[{"role":r["role"],"content":r["content"]} for r in con.execute("SELECT role,content FROM messages ORDER BY id DESC LIMIT 12")][::-1]
    system=("You are Lucky AI, a helpful personal assistant. Be thoughtful, plan carefully, explain uncertainty, "
            "and reply in the user's language. Support Kannada, English and multilingual conversation. "
            "Never claim to have performed an external action unless a connected tool actually did it. "
            "Ask for permission before sensitive actions. Approved user memory: "+json.dumps(mem,ensure_ascii=False))
    answer=""
    key=os.getenv("GEMINI_API_KEY")
    if key:
        model=active_gemini_model()
        url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        contents=[]
        for item in recent:
            role="model" if item["role"]=="assistant" else "user"
            contents.append({"role":role,"parts":[{"text":item["content"]}]})
        contents.append({"role":"user","parts":[{"text":payload.message}]})
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                res=await client.post(url,headers={"x-goog-api-key":key,"Content-Type":"application/json"},
                    json={"systemInstruction":{"parts":[{"text":system}]},
                         "contents":contents,
                         "generationConfig":{"temperature":0.7,"maxOutputTokens":2048}})
                res.raise_for_status()
                data=res.json()
                answer="".join(part.get("text","") for part in data["candidates"][0]["content"]["parts"])
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:500]
            raise HTTPException(502, f"Gemini API error for model {model} ({e.response.status_code}): {detail}")
        except Exception as e:
            raise HTTPException(502, f"Gemini API error for model {model}: {str(e)[:300]}")
    else:
        answer="Gemini API key configured ಇಲ್ಲ. Render Environment ನಲ್ಲಿ GEMINI_API_KEY ಸೇರಿಸಿ. ನಾನು ಕನ್ನಡದಲ್ಲಿಯೂ ಸಹಾಯ ಮಾಡಬಹುದು."
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    con.execute("INSERT INTO messages(role,content,created) VALUES(?,?,?)",("user",payload.message,now))
    con.execute("INSERT INTO messages(role,content,created) VALUES(?,?,?)",("assistant",answer,now)); con.commit(); con.close()
    return {"answer":answer,"mode":"live-ai" if key else "local-fallback"}


class BotIn(BaseModel):
    request: str
    platform: str = "YouTube"
    bot: str = "master"

@app.get("/api/bots")
def bot_catalog():
    return [
      {"name":"Master Coordinator","needs":"AI API key; coordinates report"},
      {"name":"Trend Research Bot","needs":"live trend feed not connected"},
      {"name":"Script & Prompt Bot","needs":"AI API key"},
      {"name":"Video Production Bot","needs":"video renderer not connected"},
      {"name":"Analytics Bot","needs":"platform OAuth/API not connected"}
    ]

@app.post("/api/bots/plan")
async def bot_plan(payload: BotIn):
    if not payload.request.strip(): raise HTTPException(400,"Request is required")
    if len(payload.request) > 12000: raise HTTPException(413,"Request is too long (maximum 12,000 characters)")
    key=os.getenv("GEMINI_API_KEY")
    answer=""
    mode="local-fallback"
    if key:
        model=active_gemini_model()
        url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        prompt=("You are Lucky AI's specialist bot team. Reply in the user's language, especially Kannada when requested. "
          "Produce an actionable, structured plan with: goal, assumptions, trend/data status, audience, hook, script, "
          "storyboard, edit/caption suggestions, title/description/hashtags, KPI and risks, next actions. "
          "Never claim live trends or account analytics unless connected data is supplied. Never guarantee views/likes. "
          "Do not upload, publish, trade, or take external action. Owner approval is required for publishing. "
          f"Platform: {payload.platform}; specialist bot: {payload.bot}; user request: {payload.request}")
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                res=await client.post(url,headers={"x-goog-api-key":key,"Content-Type":"application/json"},
                    json={"contents":[{"role":"user","parts":[{"text":prompt}]}],
                         "generationConfig":{"temperature":0.7,"maxOutputTokens":2048}})
                res.raise_for_status()
                data=res.json()
                answer="".join(part.get("text","") for part in data["candidates"][0]["content"]["parts"])
                mode="live-ai"
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:500]
            raise HTTPException(502,f"Gemini API error for model {model} ({e.response.status_code}): {detail}")
        except Exception as e:
            raise HTTPException(502,f"Gemini API error for model {model}: {str(e)[:250]}")
    else:
        answer=("Gemini API key configured ಇಲ್ಲ, ಆದ್ದರಿಂದ ಇದು ನಿಜವಾದ AI analysis ಅಲ್ಲ. "
          "Render Environment ನಲ್ಲಿ GEMINI_API_KEY ಸೇರಿಸಿ. "
          f"ನಿಮ್ಮ request: {payload.request} | Platform: {payload.platform} | Bot: {payload.bot}. "
          "Live trend/analytics, video rendering ಮತ್ತು upload ಸಂಪರ್ಕಿಸಿಲ್ಲ.")
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    con=db()
    con.execute("INSERT INTO bot_runs(bot,input,output,created) VALUES(?,?,?,?)",(payload.bot,payload.request,answer,now))
    con.commit(); con.close()
    return {"answer":answer,"mode":mode,"published":False,"owner_approval_required":True}

@app.get("/api/bots/history")
def bot_history():
    con=db(); rows=con.execute("SELECT id,bot,input,output,created FROM bot_runs ORDER BY id DESC LIMIT 20").fetchall(); con.close()
    return [dict(r) for r in rows]

@app.get("/api/future/capabilities")
def future_capabilities():
    return {"capabilities":[
      {"name":"AI Brain","status":"Requires AI_API_KEY","description":"AI chat and bot planning through configured provider."},
      {"name":"Memory","status":"Local SQLite starter","description":"User-approved saved memory."},
      {"name":"Tasks","status":"Local SQLite starter","description":"Basic task creation and completion."},
      {"name":"Bot team","status":"Planning endpoints available","description":"Master, trend, script, video-plan and analytics roles."},
      {"name":"Live social analytics","status":"Not connected","description":"Requires YouTube/Instagram OAuth and API access."},
      {"name":"Video creation/upload","status":"Not connected","description":"Requires rendering and platform integration; owner approval required."},
      {"name":"Self repair","status":"Gemini proposal + owner-approved patch","description":"Allowlisted Python diff, syntax check and backup before applying; no automatic shell commands or deploy."}
    ]}

@app.get("/api/history")
def history():
    con=db(); rows=con.execute("SELECT role,content,created FROM messages ORDER BY id DESC LIMIT 50").fetchall(); con.close()
    return [dict(r) for r in rows[::-1]]

@app.get("/api/memory")
def memories():
    con=db(); rows=con.execute("SELECT id,content,created FROM memories WHERE approved=1 ORDER BY id DESC").fetchall(); con.close()
    return [dict(r) for r in rows]

@app.post("/api/memory")
def add_memory(payload: MemoryIn):
    if not payload.content.strip(): raise HTTPException(400,"Memory cannot be empty")
    if len(payload.content)>4000: raise HTTPException(413,"Memory is too long (maximum 4,000 characters)")
    con=db()
    try: con.execute("INSERT INTO memories(content,approved,created) VALUES(?,?,?)",(payload.content.strip(),1,datetime.datetime.now(datetime.timezone.utc).isoformat())); con.commit()
    except sqlite3.IntegrityError: pass
    con.close(); return {"saved":True,"owner_approved":True}

@app.delete("/api/memory/{memory_id}")
def delete_memory(memory_id:int):
    con=db(); con.execute("DELETE FROM memories WHERE id=?",(memory_id,)); con.commit(); con.close(); return {"deleted":True}

@app.get("/api/tasks")
def tasks():
    con=db(); rows=con.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall(); con.close(); return [dict(r) for r in rows]

@app.post("/api/tasks")
def add_task(payload:TaskIn):
    title=payload.title.strip()
    if not title: raise HTTPException(400,"Task title cannot be empty")
    if len(title)>500: raise HTTPException(413,"Task title is too long")
    con=db(); con.execute("INSERT INTO tasks(title,created) VALUES(?,?)",(title,datetime.datetime.now(datetime.timezone.utc).isoformat())); con.commit(); con.close(); return {"created":True}

@app.patch("/api/tasks/{task_id}")
def toggle_task(task_id:int):
    con=db(); row=con.execute("SELECT done FROM tasks WHERE id=?",(task_id,)).fetchone()
    if not row: con.close(); raise HTTPException(404,"Task not found")
    con.execute("UPDATE tasks SET done=? WHERE id=?",(0 if row["done"] else 1,task_id)); con.commit(); con.close(); return {"updated":True}


@app.post("/api/backup")
def create_backup():
    """Create an owner-triggered SQLite backup in the local backups folder."""
    backup_dir = ROOT / "backups"
    backup_dir.mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"luckyai-{stamp}.db"
    con = sqlite3.connect(DB)
    try:
        dest = sqlite3.connect(target)
        con.backup(dest)
        dest.close()
    finally:
        con.close()
    return {"status":"success","file":target.name,"download_url":"/api/backup/download/"+target.name}

@app.get("/api/backup/download/{name}")
def download_backup(name: str):
    if not name.startswith("luckyai-") or not name.endswith(".db") or "/" in name or "\\" in name:
        raise HTTPException(400,"Invalid backup name")
    target=ROOT/"backups"/name
    if not target.is_file(): raise HTTPException(404,"Backup not found")
    return FileResponse(target,filename=name,media_type="application/octet-stream")

@app.get("/api/backup/list")
def list_backups():
    folder = ROOT / "backups"
    folder.mkdir(exist_ok=True)
    return [{"name":p.name,"size_bytes":p.stat().st_size} for p in sorted(folder.glob("luckyai-*.db"),reverse=True)]

def apply_unified_diff(original_text: str, patch_text: str) -> str:
    """Apply a narrow unified diff after validating its context against the current file."""
    src = original_text.splitlines(True)
    lines = patch_text.splitlines(True)
    hunks = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("@@"):
            hunk = []
            i += 1
            while i < len(lines) and not lines[i].startswith("@@"):
                if lines[i].startswith((" ", "+", "-")) or lines[i].startswith("\\\\"):
                    hunk.append(lines[i])
                else:
                    raise ValueError("Malformed diff line")
                i += 1
            hunks.append(hunk)
        else:
            i += 1
    if not hunks: raise ValueError("No diff hunks found")
    # Work from the end so earlier line indexes remain valid.
    changes = []
    for hunk in hunks:
        old = [x[1:] for x in hunk if x.startswith((" ","-"))]
        new = [x[1:] for x in hunk if x.startswith((" ","+"))]
        # Find exact context/deletion sequence; reject ambiguous or missing matches.
        matches = [k for k in range(len(src)-len(old)+1) if src[k:k+len(old)] == old]
        if len(matches) != 1: raise ValueError("Diff context does not uniquely match current source")
        changes.append((matches[0],len(old),new))
    for start,count,new in sorted(changes,reverse=True):
        src[start:start+count]=new
    return "".join(src)

@app.post("/api/repair/propose")
async def propose_repair(payload: RepairIn, x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")):
    """Ask Gemini for a review and candidate patch; never apply it automatically."""
    require_admin_token(x_admin_token)
    error_log = payload.error_log.strip()
    if not error_log:
        raise HTTPException(400, "Please provide an error log")
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "Gemini API key is not configured on the backend.")
    model = active_gemini_model()
    prompt = (
        "You are a cautious Python/FastAPI debugging assistant. Analyze this traceback and suggest a minimal safe repair. "
        "Do not propose shell commands, secrets, deleting data, changing authentication, or unrelated refactors. "
        "Return JSON only with keys: summary, cause, steps, file, unified_diff. "
        "file must be main_gemini.py or integrations.py. unified_diff must be a standard unified diff with ---/+++ headers and @@ hunks. "
        "Include context and change only the named file. If no safe minimal diff is possible, return an empty unified_diff. Keep existing features. "
        "The owner will review and approve; do not claim this fix was tested.\nERROR LOG:\n" + error_log
    )
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            res = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json={"contents":[{"role":"user","parts":[{"text":prompt}]}],
                      "generationConfig":{"temperature":0.2,"maxOutputTokens":6000,
                                         "responseMimeType":"application/json"}}
            )
            res.raise_for_status()
            data = res.json()
            raw = "".join(part.get("text","") for part in data["candidates"][0]["content"]["parts"])
            proposal = json.loads(raw)
    except httpx.HTTPStatusError as e:
        detail = e.response.text[:500]
        raise HTTPException(502, f"Gemini repair analysis failed ({e.response.status_code}): {detail}")
    except Exception as e:
        raise HTTPException(502, f"Could not parse Gemini repair proposal: {str(e)[:250]}")
    filename = str(proposal.get("file",""))
    patch_text = str(proposal.get("unified_diff",""))
    if filename not in REPAIR_ALLOWLIST or not patch_text.strip():
        return {"status":"analysis-only","summary":proposal.get("summary",""),
                "cause":proposal.get("cause",""),"steps":proposal.get("steps",[]),
                "note":"Gemini did not return a complete eligible file patch. No file was changed."}
    if len(patch_text) > 30000:
        raise HTTPException(413,"Proposed diff is too large.")
    original = (ROOT / filename).read_text(encoding="utf-8")
    try:
        replacement = apply_unified_diff(original, patch_text)
        if filename.endswith(".py"): ast.parse(replacement)
    except Exception as e:
        return {"status":"rejected","summary":proposal.get("summary",""),
                "cause":proposal.get("cause",""),"note":f"Diff validation failed: {str(e)[:250]}. No file changed."}
    repair_id = secrets.token_urlsafe(18)
    REPAIR_PENDING[repair_id] = {"file":filename,"replacement":replacement,
                                 "original_hash":__import__("hashlib").sha256(original.encode()).hexdigest(),
                                 "summary":proposal.get("summary",""),"cause":proposal.get("cause",""),
                                 "steps":proposal.get("steps",[])}
    diff = patch_text[:20000]
    return {"status":"patch-ready","repair_id":repair_id,"file":filename,
            "summary":proposal.get("summary",""),"cause":proposal.get("cause",""),
            "steps":proposal.get("steps",[]),"diff":diff[:20000],
            "owner_approval_required":True,
            "note":"Candidate only. Review the diff carefully; nothing has been changed yet."}

@app.post("/api/repair/apply")
def apply_repair(payload: RepairApplyIn, x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")):
    """Apply a reviewed patch only after explicit owner approval; create a backup first."""
    require_admin_token(x_admin_token)
    if not payload.owner_approved:
        raise HTTPException(403,"Explicit owner approval is required.")
    candidate = REPAIR_PENDING.get(payload.repair_id)
    if not candidate:
        raise HTTPException(404,"Repair proposal expired or not found. Analyze the error again.")
    filename = candidate["file"]
    if filename not in REPAIR_ALLOWLIST:
        raise HTTPException(403,"File is not in the repair allowlist.")
    target = ROOT / filename
    current = target.read_text(encoding="utf-8")
    digest = __import__("hashlib").sha256(current.encode()).hexdigest()
    if digest != candidate["original_hash"]:
        del REPAIR_PENDING[payload.repair_id]
        raise HTTPException(409,"File changed since proposal. Please create a fresh proposal.")
    replacement = candidate["replacement"]
    if filename.endswith(".py"):
        try: ast.parse(replacement)
        except SyntaxError as e: raise HTTPException(400,f"Syntax check failed: {e}")
    REPAIR_DIR.mkdir(parents=True,exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = REPAIR_DIR / f"{stamp}-{filename}.bak"
    backup.write_text(current,encoding="utf-8")
    temp = target.with_suffix(target.suffix+".repair.tmp")
    temp.write_text(replacement,encoding="utf-8")
    os.replace(temp,target)
    del REPAIR_PENDING[payload.repair_id]
    return {"status":"applied","file":filename,"backup":str(backup.relative_to(ROOT)),
            "syntax_check":"passed" if filename.endswith(".py") else "not-applicable",
            "note":"Patch applied after approval. Syntax was checked; full app tests and deployment are not automatic."}

@app.get("/api/repair/status")
def repair_status():
    return {"mode":"Gemini-assisted proposal + owner-approved patch apply",
            "enabled":bool(os.getenv("GEMINI_API_KEY") and os.getenv("LUCKYAI_ADMIN_TOKEN")),
            "owner_token_configured":bool(os.getenv("LUCKYAI_ADMIN_TOKEN")),
            "gemini_model":active_gemini_model(),
            "automatic_shell_commands":False,"automatic_deploy":False,
            "allowlisted_files":sorted(REPAIR_ALLOWLIST),
            "pending_proposals":len(REPAIR_PENDING),
            "backup_folder":"repair_backups",
            "warning":"Use only on a private, authenticated instance. On Render, filesystem changes may be lost on redeploy; commit approved changes to GitHub for persistence."}

STATIC_DIR = ROOT / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# Optional external services: OAuth credentials and user consent are required.
from fastapi.responses import RedirectResponse
from fastapi import Request
from pydantic import Field

class ScheduleIn(BaseModel):
    title: str = Field(min_length=1,max_length=100)
    description: str = Field(default="",max_length=5000)
    video_path: str = Field(min_length=1,max_length=1000)
    publish_at: str # ISO 8601 UTC timestamp

class RenderIn(BaseModel):
    title: str = Field(min_length=1,max_length=100)
    script: str = Field(min_length=1,max_length=5000)
    output_name: str = "draft.mp4"

@app.get("/api/youtube/status")
def youtube_status():
    return {"authorized":bool(yt_client()),"oauth_configured":bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET") and os.getenv("YOUTUBE_REDIRECT_URI")),"upload_and_analytics_scopes":True}

@app.get("/api/youtube/auth-url")
def youtube_auth_url():
    return {"url":oauth_url()}

@app.get("/api/youtube/callback")
def youtube_callback(code:str,state:str):
    oauth_callback(code,state)
    return {"connected":True,"message":"YouTube account connected. You can return to Lucky AI."}

@app.get("/api/youtube/analytics")
def youtube_stats(days:int=28):
    return youtube_analytics(days)

@app.post("/api/youtube/upload")
def youtube_upload_api(payload:ScheduleIn):
    # Immediate publishing remains private by default; owner can schedule through the scheduler endpoint.
    return youtube_upload(payload.video_path,payload.title,payload.description,privacy="private")

@app.get("/api/trends")
async def trend_api(query:str="YouTube",region:str="US"):
    return await trends(query,region)

@app.post("/api/video/render")
def render_video(payload:RenderIn):
    return create_text_video(payload.title,payload.script,payload.output_name)

@app.get("/api/media/{name}")
def media_download(name:str):
    if not name.endswith(".mp4") or "/" in name or "\\" in name:raise HTTPException(400,"Invalid media filename")
    p=ROOT/"media"/name
    if not p.is_file():raise HTTPException(404,"Media file not found")
    return FileResponse(p,media_type="video/mp4",filename=name)

@app.post("/api/youtube/schedule")
def youtube_schedule(payload:ScheduleIn):
    try:dt=datetime.datetime.fromisoformat(payload.publish_at.replace("Z","+00:00"))
    except:raise HTTPException(400,"publish_at must be ISO-8601 date/time")
    if dt.tzinfo is None:raise HTTPException(400,"publish_at must include timezone, preferably UTC Z")
    if dt<=datetime.datetime.now(datetime.timezone.utc):raise HTTPException(400,"Scheduled time must be in the future")
    vp=Path(payload.video_path).resolve()
    if not vp.is_file() or ROOT not in vp.parents:raise HTTPException(400,"Video must be an existing file inside Lucky AI project media folder")
    con=db();cur=con.execute("INSERT INTO schedules(title,description,video_path,publish_at,status,created) VALUES(?,?,?,?,?,?)",(payload.title,payload.description,str(vp),dt.astimezone(datetime.timezone.utc).isoformat(),"queued",datetime.datetime.now(datetime.timezone.utc).isoformat()));con.commit();sid=cur.lastrowid;con.close()
    return {"scheduled":True,"id":sid,"publish_at":dt.isoformat(),"note":"Scheduler requires server to remain running and YouTube OAuth connected. YouTube scheduled publication initially uploads private and sets publishAt."}

@app.get("/api/youtube/schedules")
def youtube_schedules():
    con=db();rows=con.execute("SELECT * FROM schedules ORDER BY publish_at").fetchall();con.close();return [dict(r) for r in rows]

@app.on_event("startup")
async def schedule_worker_start():
    # lightweight polling worker. Keeps schedule queue in SQLite; if the server stops, execution pauses.
    import asyncio
    async def worker():
        while True:
            try:
                con=db();rows=con.execute("SELECT * FROM schedules WHERE status='queued' AND publish_at<=?",(datetime.datetime.now(datetime.timezone.utc).isoformat(),)).fetchall();con.close()
                for row in rows:
                    try:
                        result=youtube_upload(row['video_path'],row['title'],row['description'],privacy='private',publish_at=row['publish_at'])
                        con=db();con.execute("UPDATE schedules SET status=? WHERE id=?",("uploaded:"+str(result.get('video_id')),row['id']));con.commit();con.close()
                    except Exception as e:
                        con=db();con.execute("UPDATE schedules SET status=? WHERE id=?",("error:"+str(e)[:300],row['id']));con.commit();con.close()
            except Exception:pass
            await asyncio.sleep(30)
    asyncio.create_task(worker())
