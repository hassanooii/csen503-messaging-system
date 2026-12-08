"""Protocol A: WebSocket + JSON. Endpoint: ws://<laptop-ip>:8000/ws/<username>
Persistent two-way connection; the server pushes messages instantly.
No routing here: everything is delegated to Mohamed's core."""
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from server import core
from server.protocols import session
from server.protocols.message import (ProtocolError, error_payload,
                                      maybe_await, parse_incoming)

router = APIRouter()
log = logging.getLogger("ws")


@router.websocket("/ws/{user}")
async def ws_endpoint(ws: WebSocket, user: str):
    # Refuse the connection if the logged-in user is not the one in the URL
    if not session.authorized(user, ws.cookies):
        await ws.close(code=1008)          # policy violation
        return
    await ws.accept()

    async def send_fn(msg):                # core calls this to deliver a message to this phone
        await ws.send_json(msg)

    await maybe_await(core.register_client(user, send_fn))
    try:
        while True:
            raw = await ws.receive_text()
            try:
                kind, data = parse_incoming(raw, expected_sender=user)
            except ProtocolError as e:     # wrong message -> clear error, connection stays open
                await ws.send_json(error_payload(e))
                continue
            if kind == "ack":
                await maybe_await(core.handle_ack(user, data["id"]))
            else:
                await maybe_await(core.handle_message(data))
    except WebSocketDisconnect:
        pass                               # normal: phone left
    except Exception:
        log.exception("ws error for %s", user)  # never crash the server
    finally:
        await maybe_await(core.remove_client(user))
