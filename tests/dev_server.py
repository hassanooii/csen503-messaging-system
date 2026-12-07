"""DEV ONLY: runs the protocols against a FAKE core (no resend, minimal dedup).
Run from repo root:  uvicorn tests.dev_server:app --port 8000
Once Mohamed's real core.py exists, use his main app instead."""
import sys, types
fake = types.ModuleType("server.core")
clients, seen = {}, set()
fake.register_client = lambda user, send_fn: clients.__setitem__(user, send_fn)
fake.remove_client = lambda user: clients.pop(user, None)
async def handle_message(msg):
    if msg["id"] in seen: return
    seen.add(msg["id"])
    if msg["to"] in clients: await clients[msg["to"]](msg)
fake.handle_message = handle_message
fake.handle_ack = lambda user, mid: None
sys.modules["server.core"] = fake
import server; server.core = fake

from fastapi import FastAPI
from server.protocols import ws_protocol, http_protocol
app = FastAPI()
app.include_router(ws_protocol.router)
app.include_router(http_protocol.router)
