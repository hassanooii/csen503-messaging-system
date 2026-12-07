"""DEV-ONLY stand-in for the real server so Hassan can test the UI and the Wi-Fi today.
Not the project server (that is Mohamed/Bassem/Mamdouh). It has no resend, no real DB, no hashing.
Run from repo root:  uvicorn tests.mock_server:app --host 0.0.0.0 --port 8000"""
import json, pathlib
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = pathlib.Path(__file__).resolve().parent.parent
app = FastAPI()
users, history, queues, sockets = {}, [], {}, {}

async def deliver(msg):
    """Send over the WebSocket if the receiver has one, else queue it (HTTP polling drains the queue)."""
    ws = sockets.get(msg["to"])
    if ws:
        try: return await ws.send_text(json.dumps(msg))
        except Exception: sockets.pop(msg["to"], None)
    queues.setdefault(msg["to"], []).append(msg)

@app.post("/api/register")
async def register(r: Request):
    d = await r.json()
    if d["username"] in users: return JSONResponse({"ok": False, "error": "Username already taken."}, 400)
    users[d["username"]] = d["password"]; return {"ok": True}

@app.post("/api/login")
async def login(r: Request):
    d = await r.json()
    if users.get(d["username"]) != d["password"]: return JSONResponse({"ok": False, "error": "Wrong username or password."}, 401)
    return {"ok": True}

@app.get("/api/users")
def list_users(): return list(users)

@app.get("/api/history/{u}")
def get_history(u: str): return [m for m in history if u in (m["from"], m["to"])]

@app.post("/send")
async def send(r: Request):
    m = await r.json(); history.append(m); await deliver(m); return {"ok": True}

@app.post("/ack")
async def ack(r: Request): return {"ok": True}

@app.get("/poll/{u}")
def poll(u: str):
    out, queues[u] = queues.get(u, []), []; return out

@app.websocket("/ws/{u}")
async def ws_endpoint(ws: WebSocket, u: str):
    await ws.accept(); sockets[u] = ws
    for m in queues.pop(u, []): await ws.send_text(json.dumps(m))   # offline sync on reconnect
    try:
        while True:
            m = json.loads(await ws.receive_text())
            if m.get("type") == "chat": history.append(m); await deliver(m)
    except WebSocketDisconnect: pass
    finally:
        if sockets.get(u) is ws: sockets.pop(u)

app.mount("/tests", StaticFiles(directory=ROOT / "tests"), name="tests")
app.mount("/", StaticFiles(directory=ROOT / "client", html=True), name="client")
