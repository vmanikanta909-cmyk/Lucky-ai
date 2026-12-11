import os, sqlite3, json, datetime
from pathlib import Path
from typing import Optional
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()
ROOT = Path(__file__).resolve().parent
DB = Path(__file__).resolve().parent / "jarvis.db"
app = FastAPI(title="JARVIS Personal Assistant", version="0.1.0")

def db():
    con=sqlite3.connect(DB); con.row_factory=sqlite3.Row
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
    error_log: str
    owner_approved: bool = False

@app.get("/")
def home(): return FileResponse(ROOT/"index.html")

@app.get("/api/health")
def health():
    return {"status":"online","ai_configured":bool(os.getenv("GEMINI_API_KEY")),"database":"sqlite","time":datetime.datetime.now(datetime.timezone.utc).isoformat()}

@app.post("/api/chat")
async def chat(payload: ChatIn):
    con=db()
    mem=[r["content"] for r in con.execute("SELECT content FROM memories WHERE approved=1 ORDER BY id DESC LIMIT 20")]
    recent=[{"role":r["role"],"content":r["content"]} for r in con.execute("SELECT role,content FROM messages ORDER BY id DESC LIMIT 12")][::-1]
    system=("You are JARVIS, a helpful personal assistant. Be thoughtful, plan carefully, explain uncertainty, "
            "and reply in the user's language. Support Kannada, English and multilingual conversation. "
            "Never claim to have performed an external action unless a connected tool actually did it. "
            "Ask for permission before sensitive actions. Approved user memory: "+json.dumps(mem,ensure_ascii=False))
    answer=""
    key=os.getenv("GEMINI_API_KEY")
    if key:
        model=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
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
        except Exception as e:
            raise HTTPException(502, f"Gemini API error: {str(e)[:300]}")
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
    key=os.getenv("GEMINI_API_KEY")
    answer=""
    mode="local-fallback"
    if key:
        model=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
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
        except Exception as e:
            raise HTTPException(502,f"Gemini API error: {str(e)[:250]}")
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
      {"name":"Self repair","status":"Proposal only","description":"No automatic code editing or deployment."}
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
    con=db(); con.execute("INSERT INTO tasks(title,created) VALUES(?,?)",(payload.title,datetime.datetime.now(datetime.timezone.utc).isoformat())); con.commit(); con.close(); return {"created":True}

@app.patch("/api/tasks/{task_id}")
def toggle_task(task_id:int):
    con=db(); row=con.execute("SELECT done FROM tasks WHERE id=?",(task_id,)).fetchone()
    if not row: con.close(); raise HTTPException(404,"Task not found")
    con.execute("UPDATE tasks SET done=? WHERE id=?",(0 if row["done"] else 1,task_id)); con.commit(); con.close(); return {"updated":True}

@app.post("/api/repair/propose")
def propose_repair(payload:RepairIn):
    # Safe by design: no arbitrary file edits or shell execution.
    if not payload.error_log.strip(): raise HTTPException(400,"Please provide an error log")
    return {"status":"proposal-only","owner_approval_required":True,
            "proposal":"Inspect the traceback, identify the first application-owned frame, reproduce the issue in a test environment, then prepare a minimal patch and regression test.",
            "note":"This endpoint never edits files, runs commands, or deploys fixes. A separate sandboxed patch/test/backup system is required for that."}

app.mount("/static",StaticFiles(directory=ROOT),name="static")
