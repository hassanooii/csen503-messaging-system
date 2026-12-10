"""Protocol B sends JSON over HTTP and polls for received messages."""

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from server import core
from server.auth import SESSION_COOKIE, require_user
from server.protocols.message import ProtocolError, error_payload, validate_ack, validate_message

router = APIRouter(prefix="/http")
queues = {}  # user -> messages by ID, with repeated deliveries coalesced
senders = {}  # user -> callback used to identify this HTTP registration
last_seen = {}
IDLE_TIMEOUT = 10


def _bad(error):
    status = 503 if error.code == "server_error" else 400
    return JSONResponse(error_payload(error), status_code=status)


async def _ensure_registered(user, session):
    key = (user, session)
    last_seen[key] = time.monotonic()
    if key not in senders:
        queue = queues[key] = {}

        async def send_fn(message):
            queue[message["id"]] = message

        senders[key] = send_fn
    if senders[key] not in core.clients.get(user, ()):
        await core.register_client(user, senders[key])


async def _purge_idle():
    now = time.monotonic()
    for key in [key for key, seen in last_seen.items() if now - seen > IDLE_TIMEOUT]:
        core.remove_client(key[0], senders.pop(key))
        queues.pop(key)
        last_seen.pop(key)


async def _json(request):
    try:
        return await request.json()
    except ValueError:
        raise ProtocolError("bad_json", "Payload is not valid JSON") from None


@router.post("/send")
async def send(request: Request, owner: str = Depends(require_user)):
    try:
        message = validate_message(await _json(request), expected_sender=owner)
        await core.handle_message(message)
    except ProtocolError as error:
        return _bad(error)
    return {"status": "ok", "id": message["id"]}


@router.get("/poll/{user}")
async def poll(user: str, request: Request, owner: str = Depends(require_user)):
    if user != owner:
        raise HTTPException(403, "That inbox belongs to another account.")
    await _purge_idle()
    session = request.cookies.get(SESSION_COOKIE)
    await _ensure_registered(user, session)
    key = (user, session)
    queue = queues[key]
    messages = list(queue.values())
    queue.clear()
    return {"messages": messages}


@router.post("/ack/{user}")
async def ack(user: str, request: Request, owner: str = Depends(require_user)):
    if user != owner:
        raise HTTPException(403, "That inbox belongs to another account.")
    try:
        receipt = validate_ack(await _json(request))
        await core.handle_ack(owner, receipt["id"])
    except ProtocolError as error:
        return _bad(error)
    for (user, _), queue in queues.items():
        if user == owner:
            queue.pop(receipt["id"], None)
    return {"status": "ok"}
