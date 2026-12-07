# core.py - the server core (Mohamed's part)
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

app = FastAPI()

# The client table: username -> that user's open connection
clients = {}

def register_client(user, websocket):
    """Someone came online: add them to the table."""
    clients[user] = websocket
    print(f"[+] {user} connected. Online now: {list(clients)}")

def remove_client(user, websocket=None):
    """Someone left: remove them.
    If a websocket is given, only remove the entry if it is THAT connection.
    This protects a user who reconnected quickly from being removed by
    their old, dead connection closing later."""
    if websocket is None or clients.get(user) is websocket:
        if clients.pop(user, None) is not None:
            print(f"[-] {user} disconnected. Online now: {list(clients)}")

async def send_to(user, message):
    """Deliver a message to one user. Returns True if sent, False if not."""
    websocket = clients.get(user)
    if websocket is None:
        return False                      # user is offline
    try:
        await websocket.send_json(message)
        return True
    except Exception:
        # The connection is dead: remove it, but do not crash anyone else
        remove_client(user, websocket)
        return False

@app.get("/")
def home():
    return {"status": "server is running"}

# TEMPORARY: shows who is online (the real /stats page comes in Step 6)
@app.get("/online")
def online():
    return {"online": list(clients)}

# TEMPORARY door for testing. Bassem's protocol files replace this later
# and call register_client / remove_client / send_to.
@app.websocket("/ws/{user}")
async def test_socket(websocket: WebSocket, user: str):
    await websocket.accept()
    register_client(user, websocket)
    try:
        while True:
            try:
                message = await websocket.receive_json()
                recipient = message["to"]
            except WebSocketDisconnect:
                raise                      # a real disconnect: handled below
            except Exception:
                # Bad message (not JSON, or no "to"): reply with an error,
                # keep the connection open.
                await websocket.send_json(
                    {"type": "error",
                     "error": "Bad message: must be JSON with a 'to' field"})
                continue
            await send_to(recipient, message)
    except Exception:
        pass                               # any problem ends only THIS user's loop
    finally:
        remove_client(user, websocket)     # always runs, however the loop ended

# TEMPORARY test page (Hassan builds the real interface later)
@app.get("/test")
def test_page():
    return HTMLResponse("""
<h3>Test page (temporary)</h3>
Your name: <input id="me"> <button onclick="join()">Join</button><br><br>
Send to: <input id="to"> Text: <input id="text">
<button onclick="sendMsg()">Send</button>
<pre id="log"></pre>
<script>
let ws;
function join() {
  ws = new WebSocket("ws://" + location.host + "/ws/" + document.getElementById("me").value);
  ws.onmessage = (e) => { document.getElementById("log").textContent += e.data + "\\n"; };
}
function sendMsg() {
  ws.send(JSON.stringify({
    id: String(Date.now()), from: document.getElementById("me").value,
    to: document.getElementById("to").value,
    text: document.getElementById("text").value, time: Date.now()
  }));
}
</script>""")