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
from server.protocols.message import (ProtocolError, error_payload,
                                      maybe_await, parse_incoming)

router = APIRouter()
log = logging.getLogger("ws")


@router.websocket("/ws/{user}")
async def ws_endpoint(ws: WebSocket, user: str):
    db_path = getattr(ws.app.state, "db_path", None)
    token = ws.cookies.get(SESSION_COOKIE)
    if db_path is not None:            # real app: the cookie must belong to this user
        owner = await run_in_threadpool(storage.session_user, token, db_path)
        if owner != user:
            await ws.close(code=1008)
            return
    else:                              # dev server (no database): no login to check
        log.warning("no db_path on app.state: session check skipped (dev only)")
    await ws.accept()

    async def send_fn(msg):            # core calls this to deliver a message to this phone
        await ws.send_json(msg)

    await maybe_await(core.register_client(user, send_fn))
    try:
        while True:
            raw = await ws.receive_text()
            try:
                kind, data = parse_incoming(raw, expected_sender=user)
            except ProtocolError as e:         # wrong message -> clear error, connection stays open
                await ws.send_json(error_payload(e))
                continue
            if kind == "ack":
                await maybe_await(core.handle_ack(user, data["id"]))
            else:
                await maybe_await(core.handle_message(data))
    except WebSocketDisconnect:
        pass                                    # normal: phone left
    except Exception:
        log.exception("ws error for %s", user)  # never crash the server
    finally:
        await maybe_await(core.remove_client(user))
