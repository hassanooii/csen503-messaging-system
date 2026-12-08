"""Protocol B: plain HTTP with polling (addresses match Hassan's page and Mamdouh's demo).
  POST /send              body = message JSON            (phone sends)
  GET  /poll/{user}       -> [message, ...]  (plain list) (phone asks every ~1 s)
  POST /ack  or /ack/{user}  body = {"type":"ack","id"}  (phone confirms receipt;
                             /ack takes the user from the login session)
Messages for a user wait in a queue until the next poll."""
import time
from typing import Optional
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from server import core
from server.protocols import session
from server.protocols.message import (ProtocolError, error_payload, maybe_await,
                                      validate_ack, validate_message)

router = APIRouter()
queues = {}        # user -> list of messages waiting for the next poll
last_seen = {}     # user -> time of last poll
IDLE_TIMEOUT = 10  # no poll for 10 s -> treat the phone as disconnected


def _bad(err, status=400):
    return JSONResponse(error_payload(err), status_code=status)


def _unauthorized():
    return _bad(ProtocolError("unauthorized", "Not logged in as this user"), 401)


async def _ensure_registered(user):
    if user not in queues:
        queues[user] = []

        async def send_fn(msg):        # core "delivers" by queueing for the next poll
            queues[user].append(msg)

        await maybe_await(core.register_client(user, send_fn))
    last_seen[user] = time.time()


async def purge_idle():
    """Drop phones that stopped polling. Mohamed's core should call this every few
    seconds from a background task so dead phones leave the connection count."""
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
    if not session.authorized(msg["from"], request.cookies):
        return _unauthorized()
    await maybe_await(core.handle_message(msg))
    return {"status": "ok", "id": msg["id"]}


@router.get("/poll/{user}")
async def poll(user: str, request: Request):
    if not session.authorized(user, request.cookies):
        return _unauthorized()
    await purge_idle()
    await _ensure_registered(user)
    msgs, queues[user] = queues[user], []
    return msgs


@router.post("/ack")
@router.post("/ack/{user}")
async def ack(request: Request, user: Optional[str] = None):
    user = user or session.get_session_user(request.cookies)
    if not user:
        return _bad(ProtocolError("no_user", "Say who is acking: use /ack/<user> or log in"))
    if not session.authorized(user, request.cookies):
        return _unauthorized()
    try:
        a = validate_ack(await _json(request))
    except ProtocolError as e:
        return _bad(e)
    await maybe_await(core.handle_ack(user, a["id"]))
    return {"status": "ok"}
