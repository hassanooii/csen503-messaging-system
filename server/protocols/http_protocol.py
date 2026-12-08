"""Protocol B sends JSON over HTTP and polls for received messages."""

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from server import core
from server.auth import require_user
from server.protocols.message import ProtocolError, error_payload, validate_ack, validate_message

router = APIRouter(prefix="/http")
queues = {}  # user -> messages by ID, with repeated deliveries coalesced
senders = {}  # user -> callback used to identify this HTTP registration
last_seen = {}
IDLE_TIMEOUT = 10


def _bad(error):
    status = 503 if error.code == "server_error" else 400
    return JSONResponse(error_payload(error), status_code=status)


async def _ensure_registered(user):
    last_seen[user] = time.monotonic()
    if user not in senders:
        queue = queues[user] = {}

        async def send_fn(message):
            queue[message["id"]] = message

        senders[user] = send_fn
    if core.clients.get(user) is not senders[user]:
        await core.register_client(user, senders[user])


async def _purge_idle():
    now = time.monotonic()
    for user in [name for name, seen in last_seen.items() if now - seen > IDLE_TIMEOUT]:
        core.remove_client(user, senders.pop(user))
        queues.pop(user)
        last_seen.pop(user)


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
async def poll(user: str, owner: str = Depends(require_user)):
    if user != owner:
        raise HTTPException(403, "That inbox belongs to another account.")
    await _purge_idle()
    await _ensure_registered(user)
    queue = queues[user]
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
    if owner in queues:
        queues[owner].pop(receipt["id"], None)
    return {"status": "ok"}
