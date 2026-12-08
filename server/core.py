# core.py - the server core (Mohamed's part)
import asyncio
import time
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

RESEND_EVERY = 2          # seconds between resend rounds
MAX_REMEMBERED = 100_000  # how many message ids the server remembers
RATE_WINDOW = 5           # messages per second is averaged over this many seconds

# The client table: username -> that user's open connection
clients = {}

# Messages sent but not yet acknowledged: username -> {message id -> message}
pending = {}

# Ids of messages the server already accepted (oldest are forgotten first)
processed = OrderedDict()

# ---------- Statistics ----------
stats = {
    "started": time.monotonic(),   # when the server started
    "total_messages": 0,           # new messages accepted so far
    "duplicates_ignored": 0,       # repeated ids that were skipped
}
recent = deque()                   # the time of each recent message

def record_message():
    """A new message was accepted: count it and remember when."""
    stats["total_messages"] += 1
    recent.append(time.monotonic())

def messages_per_second():
    """Messages accepted during the last few seconds, as a per-second average."""
    now = time.monotonic()
    while recent and recent[0] < now - RATE_WINDOW:
        recent.popleft()                       # forget messages that are too old
    span = min(RATE_WINDOW, max(now - stats["started"], 1))
    return round(len(recent) / span, 2)

def snapshot():
    """All the numbers the /stats page shows."""
    return {
        "active_connections": len(clients),
        "online_users": sorted(clients),
        "total_messages": stats["total_messages"],
        "messages_per_second": messages_per_second(),
        "waiting_for_ack": sum(len(m) for m in pending.values()),
        "duplicates_ignored": stats["duplicates_ignored"],
        "uptime_seconds": int(time.monotonic() - stats["started"]),
    }

# ---------- Duplicate detection ----------
def already_processed(msg_id):
    """Have we accepted a message with this id before?"""
    return msg_id in processed

def mark_processed(msg_id):
    """Remember this id. Forget the oldest ones if the list gets too big."""
    processed[msg_id] = True
    if len(processed) > MAX_REMEMBERED:
        processed.popitem(last=False)

# ---------- Client table ----------
def register_client(user, websocket):
    """Someone came online: add them to the table."""
    clients[user] = websocket
    print(f"[+] {user} connected. Online now: {list(clients)}")

def remove_client(user, websocket=None):
    """Someone left: remove them (only if the table still holds THIS connection)."""
    if websocket is None or clients.get(user) is websocket:
        if clients.pop(user, None) is not None:
            print(f"[-] {user} disconnected. Online now: {list(clients)}")

# ---------- Sending ----------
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
    """The receiver confirmed it: forget the saved copy."""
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

# The numbers, as JSON
@app.get("/stats/data")
def stats_data():
    return snapshot()

# The live page: asks /stats/data once per second and redraws
@app.get("/stats")
def stats_page():
    return HTMLResponse("""
<!DOCTYPE html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Server stats</title>
<style>
  body { font-family: sans-serif; margin: 20px; }
  .card { display: inline-block; min-width: 150px; margin: 6px; padding: 12px;
          border: 1px solid #888; border-radius: 8px; }
  .num { font-size: 32px; font-weight: bold; }
  .label { font-size: 13px; color: #555; }
  #status { margin-top: 12px; font-size: 13px; }
</style></head>
<body>
<h2>Server stats (live)</h2>
<div id="cards"></div>
<p><b>Online users:</b> <span id="users"></span></p>
<div id="status">starting...</div>
<script>
const labels = {
  active_connections: "Active connections",
  total_messages: "Total messages",
  messages_per_second: "Messages per second",
  waiting_for_ack: "Waiting for ack",
  duplicates_ignored: "Duplicates ignored",
  uptime_seconds: "Uptime (seconds)"
};
async function refresh() {
  try {
    const r = await fetch("/stats/data");
    const d = await r.json();
    let html = "";
    for (const key in labels) {
      html += '<div class="card"><div class="num">' + d[key] +
              '</div><div class="label">' + labels[key] + '</div></div>';
    }
    document.getElementById("cards").innerHTML = html;
    document.getElementById("users").textContent = d.online_users.join(", ") || "(nobody)";
    document.getElementById("status").textContent = "updated " + new Date().toLocaleTimeString();
  } catch (e) {
    document.getElementById("status").textContent = "server not reachable";
  }
}
refresh();
setInterval(refresh, 1000);
</script>
</body></html>""")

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
                msg_id = message["id"]
                if not isinstance(recipient, str) or not isinstance(msg_id, str):
                    raise ValueError("'to' and 'id' must be text")
            except WebSocketDisconnect:
                raise                          # a real disconnect: handled below
            except Exception:
                await websocket.send_json(
                    {"type": "error",
                     "error": "Bad message: need JSON with text fields 'id' and 'to'"})
                continue

            if already_processed(msg_id):
                # Same id again: do NOT route it twice, but confirm again
                stats["duplicates_ignored"] += 1
                print(f"[dup] ignored repeated message {msg_id} from {user}")
                await try_send(user, {"type": "ack", "id": msg_id})
                continue

            mark_processed(msg_id)
            record_message()                   # count it for /stats
            await send_to(recipient, message)
            await try_send(user, {"type": "ack", "id": msg_id})   # tell the sender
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
<button onclick="leave()">Leave</button><br>
<label><input type="checkbox" id="noack"> don't send acks (to test resending)</label><br>
<label><input type="checkbox" id="nofilter"> show every copy (turn off this page's duplicate filter)</label>
<br><br>
Send to: <input id="to"> Text: <input id="text">
<button onclick="sendMsg()">Send</button>
<button onclick="sendAgain()">Send the same message again</button>
<pre id="log"></pre>
<script>
let ws, lastMsg, counter = 0;
const seen = new Set();
function show(t) { document.getElementById("log").textContent += t + "\\n"; }
function join() {
  ws = new WebSocket("ws://" + location.host + "/ws/" + document.getElementById("me").value);
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === "ack") { show("[server got it] " + m.id); return; }
    if (m.type) { show("[" + m.type + "] " + (m.error || "")); return; }
    if (!document.getElementById("noack").checked) {
      ws.send(JSON.stringify({type: "ack", id: m.id}));
    }
    if (!document.getElementById("nofilter").checked) {
      if (seen.has(m.id)) return;
      seen.add(m.id);
    }
    show(m.from + ": " + m.text);
  };
}
function leave() { ws.close(); }
function sendMsg() {
  const me = document.getElementById("me").value;
  lastMsg = {
    id: me + "-" + Date.now() + "-" + (++counter) + "-" + Math.random().toString(36).slice(2, 8),
    from: me, to: document.getElementById("to").value,
    text: document.getElementById("text").value, time: Date.now()
  };
  ws.send(JSON.stringify(lastMsg));
}
function sendAgain() { if (lastMsg) ws.send(JSON.stringify(lastMsg)); }
</script>""")