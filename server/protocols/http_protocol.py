"""Protocol B: plain HTTP with polling.
  POST /http/send            body = message JSON        (phone sends)
  GET  /http/poll/{user}     -> {"messages": [...]}     (phone asks every ~1 s)
  POST /http/ack/{user}      body = {"type":"ack","id"} (phone confirms receipt)
Messages for a user wait in a queue until the next poll."""
import time
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from server import core
from server.protocols.message import (ProtocolError, error_payload, maybe_await,
                                      validate_ack, validate_message)

router = APIRouter(prefix="/http")
queues = {}        # user -> list of messages waiting for the next poll
last_seen = {}     # user -> time of last poll
IDLE_TIMEOUT = 10  # no poll for 10 s -> treat the phone as disconnected (keeps the connection count accurate)


def _bad(err):
    return JSONResponse(error_payload(err), status_code=400)


async def _ensure_registered(user):
    if user not in queues:
        queues[user] = []

        async def send_fn(msg):        # core "delivers" by queueing for the next poll
            queues[user].append(msg)

        await maybe_await(core.register_client(user, send_fn))
    last_seen[user] = time.time()


async def _purge_idle():
    now = time.time()
    for u in [u for u, t in last_seen.items() if now - t > IDLE_TIMEOUT]:
        queues.pop(u, None); last_seen.pop(u, None)
        await maybe_await(core.remove_client(u))


async def _json(request):
    try:
        return await request.json()
    except Exception:
        return None


@router.post("/send")
async def send(request: Request):
    try:
        msg = validate_message(await _json(request))
    except ProtocolError as e:
        return _bad(e)
    await maybe_await(core.handle_message(msg))
    return {"status": "ok", "id": msg["id"]}


@router.get("/poll/{user}")
async def poll(user: str):
    await _purge_idle()
    await _ensure_registered(user)
    msgs, queues[user] = queues[user], []
    return {"messages": msgs}


@router.post("/ack/{user}")
async def ack(user: str, request: Request):
    try:
        a = validate_ack(await _json(request))
    except ProtocolError as e:
        return _bad(e)
    await maybe_await(core.handle_ack(user, a["id"]))
    return {"status": "ok"}
