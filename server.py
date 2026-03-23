
import os, json, time, sqlite3, hashlib, secrets
from datetime import datetime
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from contextlib import asynccontextmanager
import asyncio

# --- DB INIT ---
DB_PATH = "data/nexus.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript('''
    CREATE TABLE IF NOT EXISTS strategies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        source TEXT,
        url TEXT,
        raw_content TEXT,
        ai_summary TEXT,
        score INTEGER DEFAULT 0,
        roi_potential TEXT,
        barrier TEXT,
        scalability TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT DEFAULT (datetime('now')),
        approved_at TEXT,
        executed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS agent_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        agent_name TEXT,
        sources_checked INTEGER DEFAULT 0,
        strategies_found INTEGER DEFAULT 0,
        status TEXT DEFAULT 'running',
        started_at TEXT DEFAULT (datetime('now')),
        finished_at TEXT
    );
    CREATE TABLE IF NOT EXISTS executions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        strategy_id INTEGER,
        action TEXT,
        result TEXT,
        status TEXT DEFAULT 'pending',
        executed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS operator_session (
        token TEXT PRIMARY KEY,
        created_at TEXT DEFAULT (datetime('now'))
    );
    '''
    )
    conn.commit()
    conn.close()
    print("✅ NEXUS SOVEREIGN DB initialized")

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # Start background agent scheduler
    asyncio.create_task(agent_scheduler())
    yield

app = FastAPI(title="NEXUS SOVEREIGN", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# --- OPERATOR AUTH (Single Human Gate) ---
OPERATOR_KEY = os.getenv("OPERATOR_KEY", "NEXUS-SOVEREIGN-2026")

def verify_operator(request: Request):
    auth = request.headers.get("X-Operator-Key") or request.cookies.get("operator_key")
    if auth != OPERATOR_KEY:
        raise HTTPException(status_code=403, detail="Sovereign gate denied")
    return True

# --- MODELS ---
class ApprovalAction(BaseModel):
    strategy_id: int
    action: str  # approve | reject | execute

class OperatorLogin(BaseModel):
    key: str

# --- ROUTES ---
@app.get("/api/health")
def health():
    return {"status": "NEXUS SOVEREIGN online", "timestamp": datetime.now().isoformat()}

@app.post("/api/operator/login")
def operator_login(body: OperatorLogin):
    if body.key != OPERATOR_KEY:
        raise HTTPException(status_code=403, detail="Invalid sovereign key")
    token = secrets.token_hex(32)
    db = get_db()
    db.execute("INSERT OR REPLACE INTO operator_session (token) VALUES (?)", (token,))
    db.commit()
    db.close()
    return {"token": token, "message": "Sovereign gate opened"}

@app.get("/api/strategies")
def get_strategies(status: str = "pending", operator: bool = Depends(verify_operator)):
    db = get_db()
    rows = db.execute("SELECT * FROM strategies WHERE status=? ORDER BY score DESC", (status,)).fetchall()
    db.close()
    return [{**dict(r)} for r in rows]

@app.get("/api/dashboard/stats")
def get_stats(operator: bool = Depends(verify_operator)):
    db = get_db()
    pending = db.execute("SELECT COUNT(*) FROM strategies WHERE status='pending'").fetchone()[0]
    approved = db.execute("SELECT COUNT(*) FROM strategies WHERE status='approved'").fetchone()[0]
    executed = db.execute("SELECT COUNT(*) FROM strategies WHERE status='executed'").fetchone()[0]
    runs = db.execute("SELECT COUNT(*) FROM agent_runs WHERE status='complete'").fetchone()[0]
    total = db.execute("SELECT COUNT(*) FROM strategies").fetchone()[0]
    last_run = db.execute("SELECT finished_at FROM agent_runs ORDER BY id DESC LIMIT 1").fetchone()
    db.close()
    return {
        "pending": pending, "approved": approved,
        "executed": executed, "total": total,
        "agent_runs": runs,
        "last_run": last_run[0] if last_run else "Never"
    }

@app.post("/api/operator/action")
def operator_action(body: ApprovalAction, operator: bool = Depends(verify_operator)):
    db = get_db()
    if body.action == "approve":
        db.execute("UPDATE strategies SET status='approved', approved_at=datetime('now') WHERE id=?", (body.strategy_id,))
        msg = f"Strategy {body.strategy_id} approved for execution"
    elif body.action == "reject":
        db.execute("UPDATE strategies SET status='rejected' WHERE id=?", (body.strategy_id,))
        msg = f"Strategy {body.strategy_id} rejected"
    elif body.action == "execute":
        db.execute("UPDATE strategies SET status='executed', executed_at=datetime('now') WHERE id=?", (body.strategy_id,))
        db.execute("INSERT INTO executions (strategy_id, action, status) VALUES (?, 'deploy', 'active')", (body.strategy_id,))
        msg = f"Strategy {body.strategy_id} deployed to execution engine"
    else:
        raise HTTPException(status_code=400, detail="Unknown action")
    db.commit()
    db.close()
    return {"success": True, "message": msg}

@app.post("/api/agents/trigger")
async def trigger_agents(operator: bool = Depends(verify_operator)):
    asyncio.create_task(run_all_agents())
    return {"success": True, "message": "All NEXUS agents deployed"}

@app.get("/api/agents/status")
def agent_status(operator: bool = Depends(verify_operator)):
    db = get_db()
    runs = db.execute("SELECT * FROM agent_runs ORDER BY id DESC LIMIT 20").fetchall()
    db.close()
    return [{**dict(r)} for r in runs]

# --- BACKGROUND SCHEDULER ---
async def agent_scheduler():
    """Run agents every 6 hours automatically"""
    while True:
        await asyncio.sleep(6 * 3600)
        await run_all_agents()

async def run_all_agents():
    try:
        from agents.scraper import ResearchAgent
        from agents.analyzer import AnalyzerAgent
        agent = ResearchAgent(DB_PATH)
        results = await agent.run()
        analyzer = AnalyzerAgent(DB_PATH)
        await analyzer.run()
        print(f"✅ Agent cycle complete: {results} sources checked")
    except Exception as e:
        print(f"⚠️ Agent error: {e}")

# --- SERVE DASHBOARD ---
app.mount("/", StaticFiles(directory="dashboard", html=True), name="dashboard")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
