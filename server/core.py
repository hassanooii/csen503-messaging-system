# core.py - the server core (Mohamed's part)
# This is the MAIN app: run it with  python -m uvicorn server.core:app ...
import asyncio
import time
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.concurrency import run_in_threadpool

from server import storage

RESEND_EVERY = 2          # seconds between resend rounds
MAX_REMEMBERED = 100_000  # how many message ids the server remembers
RATE_WINDOW = 5           # messages per second is averaged over this many seconds

# The client table: username -> send_fn, a function that delivers ONE message
# to that user (the protocol files provide it: WebSocket or HTTP queue).
clients = {}

# Unacknowledged message ids: username -> set of ids.
# Only ids live here; the message text is always read from the database.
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
async def register_client(user, send_fn):
    """Someone came online: add them to the table, then give them what they missed.
    send_fn is an async function: await send_fn(message) delivers one message."""
    clients[user] = send_fn
    print(f"[+] {user} connected. Online now: {list(clients)}")
    await deliver_pending(user)            # missed messages appear right away

def remove_client(user, send_fn=None):
    """Someone left: remove them.
    If send_fn is given, only remove the entry if the table still holds THAT
    one, so an old dead connection cannot delete a user who reconnected."""
    if send_fn is None or clients.get(user) is send_fn:
        if clients.pop(user, None) is not None:
            print(f"[-] {user} disconnected. Online now: {list(clients)}")

# ---------- Sending ----------
async def try_send(user, message):
    """Deliver a message through the user's send_fn. True if it worked."""
    send_fn = clients.get(user)
    if send_fn is None:
        return False                      # user is offline
    try:
        await send_fn(message)
        return True
    except Exception:
        remove_client(user, send_fn)      # dead connection: clean up
        return False

async def send_to(user, message):
    """Remember that this message is unacknowledged, then try to deliver it now.
    The database already holds the full copy (handle_message saves it first)."""
    pending.setdefault(user, set()).add(message["id"])
    return await try_send(user, message)

def acknowledge(user, msg_id):
    """The receiver confirmed it: stop resending it."""
    ids = pending.get(user)
    if ids and msg_id in ids:
        ids.discard(msg_id)
        if not ids:
            del pending[user]
        print(f"[ok] {user} acknowledged message {msg_id}")

async def deliver_pending(user):
    """Send this user every message the database says is not yet acknowledged."""
    try:
        missed = await run_in_threadpool(storage.get_missed_messages, user)
    except Exception as error:
        print("database error while loading missed messages:", error)
        return
    if not missed:
        pending.pop(user, None)            # nothing waiting: clear any stale entry
        return
    ids = pending.setdefault(user, set())
    for message in missed:
        ids.add(message["id"])
        if not await try_send(user, message):
            break                          # offline or failed: stop, try later

# ---------- Called by Bassem's protocol files ----------
async def handle_message(msg):
    """A validated message arrived from a sender. Never raises, because a
    failure here must not close the sender's connection."""
    sender, msg_id = msg["from"], msg["id"]

    # 1. Fast duplicate check (memory)
    if already_processed(msg_id):
        stats["duplicates_ignored"] += 1
        print(f"[dup] ignored repeated message {msg_id} from {sender}")
        return

    # 2. Save to the database (runs in a thread so SQLite never blocks the server)
    try:
        is_new = await run_in_threadpool(storage.save_message, msg)
    except ValueError as error:
        # Not in the encrypted v1 format: tell the sender, do not deliver
        await try_send(sender, {"type": "error", "code": "not_encrypted",
                                "detail": str(error)})
        return
    except Exception as error:
        print("database error:", error)
        await try_send(sender, {"type": "error", "code": "server_error",
                                "detail": "Message could not be saved."})
        return

    mark_processed(msg_id)
    if not is_new:                     # the database already had this id (e.g. after a restart)
        stats["duplicates_ignored"] += 1
        print(f"[dup] ignored repeated message {msg_id} from {sender} (database)")
        return

    # 3. Count it, log it, deliver it
    record_message()
    # The server only ever sees the encrypted text, so this is safe to print.
    # (Shortened so a long message does not flood the terminal.)
    shown = msg["text"] if len(msg["text"]) <= 80 else msg["text"][:80] + "..."
    print(f"[msg] {sender} -> {msg['to']} id={msg_id} text={shown}")
    await send_to(msg["to"], {**msg, "type": "chat"})

    # 1. Fast duplicate check (memory)
    if already_processed(msg_id):
        stats["duplicates_ignored"] += 1
        print(f"[dup] ignored repeated message {msg_id} from {sender}")
        return

    # 2. Save to the database (runs in a thread so SQLite never blocks the server)
    try:
        is_new = await run_in_threadpool(storage.save_message, msg)
    except ValueError as error:
        # Not in the encrypted v1 format: tell the sender, do not deliver
        await try_send(sender, {"type": "error", "code": "not_encrypted",
                                "detail": str(error)})
        return
    except Exception as error:
        print("database error:", error)
        await try_send(sender, {"type": "error", "code": "server_error",
                                "detail": "Message could not be saved."})
        return

    mark_processed(msg_id)
    if not is_new:                     # the database already had this id (e.g. after a restart)
        stats["duplicates_ignored"] += 1
        print(f"[dup] ignored repeated message {msg_id} from {sender} (database)")
        return

    # 3. Count it and deliver it
    record_message()
    await send_to(msg["to"], msg)


async def handle_ack(user, msg_id):
    """The receiver confirmed a message: forget the memory copy and tell the database."""
    acknowledge(user, msg_id)
    try:
        await run_in_threadpool(storage.mark_delivered, user, msg_id)
    except Exception as error:
        print("database error while acknowledging:", error)

async def resend_loop():
    """Background job: every few seconds, resend what is still unacknowledged
    and drop HTTP phones that stopped polling."""
    while True:
        await asyncio.sleep(RESEND_EVERY)
        try:
            await http_protocol._purge_idle()          # remove silent HTTP phones
            for user in list(pending):
                if pending.get(user) and user in clients:
                    print(f"[~] resending {len(pending[user])} unacknowledged message(s) to {user}")
                    await deliver_pending(user)
        except Exception as error:
            print("resend loop error:", error)   # never let this job die

# ---------- The app ----------
@asynccontextmanager
async def lifespan(app):
    storage.init_db(app.state.db_path)           # create the database tables
    task = asyncio.create_task(resend_loop())    # start the background job
    yield
    task.cancel()                                # stop it when the server stops

app = FastAPI(lifespan=lifespan)
app.state.db_path = storage.DB_PATH              # auth.py reads the path from here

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

# ---------- Plug in the others' parts (keep this at the BOTTOM of the file) ----------
# These files import "core", so they are imported last, after everything above exists.
from server.auth import router as auth_router                 # noqa: E402  (Mamdouh)
from server.protocols import ws_protocol, http_protocol       # noqa: E402  (Bassem)

app.include_router(auth_router)            # /api/register, /api/login, ...
app.include_router(ws_protocol.router)     # Protocol A: /ws/{user}
app.include_router(http_protocol.router)   # Protocol B: /http/send, /http/poll, /http/ack

# The phone page (Hassan). Added LAST so it never hides the addresses above.
CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"
if CLIENT_DIR.exists():
    app.mount("/", StaticFiles(directory=CLIENT_DIR, html=True), name="client")