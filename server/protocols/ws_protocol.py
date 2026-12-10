"""Protocol A: WebSocket + JSON. Endpoint: ws://<laptop-ip>:8000/ws/<username>
Persistent two-way connection; the server pushes messages instantly.
No routing here: everything is delegated to Mohamed's core.
Security: the session cookie from /api/login must belong to <username>, otherwise the
socket is closed with code 1008 (policy violation). Anyone can no longer connect as another user."""
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from server import core, storage
from server.auth import SESSION_COOKIE
from server.protocols.message import ProtocolError, error_payload, parse_incoming

router = APIRouter()
log = logging.getLogger("ws")


@router.websocket("/ws/{user}")
async def ws_endpoint(ws: WebSocket, user: str):
    db_path = ws.app.state.db_path
    token = ws.cookies.get(SESSION_COOKIE)
    scheme = "https" if ws.url.scheme == "wss" else "http"
    origin = ws.headers.get("origin")
    owner = await run_in_threadpool(storage.session_user, token, db_path)
    if owner != user or (origin and origin != f"{scheme}://{ws.url.netloc}"):
        await ws.close(code=1008)
        return
    await ws.accept()

    async def send_fn(msg):            # core calls this to deliver a message to this phone
        if await run_in_threadpool(storage.session_user, token, db_path) != owner:
            await ws.close(code=1008)
            raise WebSocketDisconnect(code=1008)
        await ws.send_json(msg)

    try:
        await core.register_client(user, send_fn)
        while True:
            try:
                frame = await ws.receive_json()
            except ValueError:
                await ws.send_json(error_payload(ProtocolError("bad_json", "Payload is not valid JSON")))
                continue
            if await run_in_threadpool(storage.session_user, token, db_path) != owner:
                await ws.close(code=1008)
                return
            try:
                kind, data = parse_incoming(frame, expected_sender=user)
                if kind == "ack":
                    await core.handle_ack(user, data["id"])
                else:
                    await core.handle_message(data)
                    # The sender may remove its outbox entry once SQLite accepts it.
                    await ws.send_json({"type": "ack", "id": data["id"]})
            except ProtocolError as e:         # wrong message -> clear error, connection stays open
                payload = error_payload(e)
                if isinstance(frame, dict) and frame.get("type") != "ack" and isinstance(frame.get("id"), str):
                    payload["id"] = frame["id"]
                await ws.send_json(payload)
    except WebSocketDisconnect:
        pass                                    # normal: phone left
    except Exception:
        log.exception("ws error for %s", user)  # never crash the server
    finally:
        core.remove_client(user, send_fn)
