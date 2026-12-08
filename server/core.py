# core.py - the server core (Mohamed's part)
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

RESEND_EVERY = 2   # seconds between resend rounds

# The client table: username -> that user's open connection
clients = {}

# Messages sent but not yet acknowledged: username -> {message id -> message}
pending = {}

def register_client(user, websocket):
    """Someone came online: add them to the table."""
    clients[user] = websocket
    print(f"[+] {user} connected. Online now: {list(clients)}")

def remove_client(user, websocket=None):
    """Someone left: remove them (only if the table still holds THIS connection)."""
    if websocket is None or clients.get(user) is websocket:
        if clients.pop(user, None) is not None:
            print(f"[-] {user} disconnected. Online now: {list(clients)}")

async def try_send(user, message):
    """Write a message into the user's connection. True if written, False if not."""
    websocket = clients.get(user)
    if websocket is None:
        return False                      # user is offline
    try:
        await websocket.send_json(message)
        return True
    except Exception:
        remove_client(user, websocket)    # dead connection: clean up
        return False

async def send_to(user, message):
    """Save the message as 'pending', then try to deliver it now.
    It stays pending until the user acknowledges it."""
    pending.setdefault(user, {})[message["id"]] = message
    return await try_send(user, message)

def acknowledge(user, msg_id):
    """The user confirmed receipt: forget the saved copy."""
    if pending.get(user, {}).pop(msg_id, None) is not None:
        print(f"[ok] {user} acknowledged message {msg_id}")

async def deliver_pending(user):
    """Send every unacknowledged message to this user."""
    for message in list(pending.get(user, {}).values()):
        if not await try_send(user, message):
            break                         # offline or failed: stop, try later

async def resend_loop():
    """Background job: every few seconds, resend what is still unacknowledged."""
    while True:
        await asyncio.sleep(RESEND_EVERY)
        try:
            for user in list(pending):
                waiting = pending[user]
                if waiting and user in clients:
                    print(f"[~] resending {len(waiting)} unacknowledged message(s) to {user}")
                    await deliver_pending(user)
        except Exception as error:
            print("resend loop error:", error)   # never let this job die

@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(resend_loop())    # start the background job
    yield
    task.cancel()                                # stop it when the server stops

app = FastAPI(lifespan=lifespan)

@app.get("/")
def home():
    return {"status": "server is running"}

# TEMPORARY: who is online and how many messages are waiting for each user
@app.get("/online")
def online():
    return {"online": list(clients),
            "pending": {u: len(m) for u, m in pending.items() if m}}

# TEMPORARY door for testing. Bassem's protocol files replace this later
# and call register_client / remove_client / send_to.
@app.websocket("/ws/{user}")
async def test_socket(websocket: WebSocket, user: str):
    await websocket.accept()
    register_client(user, websocket)
    try:
        await deliver_pending(user)            # give them what they missed
        while True:
            try:
                message = await websocket.receive_json()
                if message.get("type") == "ack":
                    acknowledge(user, message.get("id"))
                    continue
                recipient = message["to"]
                message["id"]                  # must exist (error if missing)
            except WebSocketDisconnect:
                raise                          # a real disconnect: handled below
            except Exception:
                await websocket.send_json(
                    {"type": "error",
                     "error": "Bad message: need JSON with 'id' and 'to'"})
                continue
            await send_to(recipient, message)
    except Exception:
        pass                                   # any problem ends only THIS user's loop
    finally:
        remove_client(user, websocket)         # always runs

# TEMPORARY test page (Hassan builds the real interface later)
@app.get("/test")
def test_page():
    return HTMLResponse("""
<h3>Test page (temporary)</h3>
Your name: <input id="me"> <button onclick="join()">Join</button>
<button onclick="leave()">Leave</button>
<label><input type="checkbox" id="noack"> don't send acks (to test resending)</label>
<br><br>
Send to: <input id="to"> Text: <input id="text">
<button onclick="sendMsg()">Send</button>
<pre id="log"></pre>
<script>
let ws;
const seen = new Set();
function show(t) { document.getElementById("log").textContent += t + "\\n"; }
function join() {
  ws = new WebSocket("ws://" + location.host + "/ws/" + document.getElementById("me").value);
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type) { show("[" + m.type + "] " + (m.error || "")); return; }
    if (!document.getElementById("noack").checked) {
      ws.send(JSON.stringify({type: "ack", id: m.id}));
    }
    if (seen.has(m.id)) return;
    seen.add(m.id);
    show(m.from + ": " + m.text);
  };
}
function leave() { ws.close(); }
function sendMsg() {
  ws.send(JSON.stringify({
    id: String(Date.now()), from: document.getElementById("me").value,
    to: document.getElementById("to").value,
    text: document.getElementById("text").value, time: Date.now()
  }));
}
</script>""")