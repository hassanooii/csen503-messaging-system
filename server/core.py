# core.py - the server core (Mohamed's part)
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

app = FastAPI()

# The phone book: username -> that user's open connection
clients = {}

def register_client(user, websocket):
    """Someone came online: add them to the phone book."""
    clients[user] = websocket

def remove_client(user):
    """Someone left: remove them (no error if already gone)."""
    clients.pop(user, None)

async def send_to(user, message):
    """Deliver a message to one user. Returns True if sent, False if offline."""
    websocket = clients.get(user)
    if websocket is None:
        return False
    await websocket.send_json(message)
    return True

@app.get("/")
def home():
    return {"status": "server is running"}

# TEMPORARY door so we can test routing now.
# Later, Bassem's protocol files replace this and call the functions above.
@app.websocket("/ws/{user}")
async def test_socket(websocket: WebSocket, user: str):
    await websocket.accept()
    register_client(user, websocket)
    try:
        while True:
            message = await websocket.receive_json()
            await send_to(message["to"], message)
    except WebSocketDisconnect:
        remove_client(user)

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