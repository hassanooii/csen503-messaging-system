"""Run Mamdouh's features with demo transports while the team server is in development."""

from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from server import storage
from server.auth import SESSION_COOKIE, require_user, router


class Chat(BaseModel):
    type: Literal["chat"]
    id: str = Field(min_length=1, max_length=100)
    sender: str = Field(alias="from")
    to: str
    text: str = Field(max_length=100_000)
    time: int = Field(strict=True, ge=0, le=2**53 - 1)


class Ack(BaseModel):
    type: Literal["ack"]
    id: str = Field(min_length=1, max_length=100)


def create_app(db_path=storage.DB_PATH.with_name("mamdouh-demo.db")):
    @asynccontextmanager
    async def lifespan(app):
        storage.init_db(db_path)
        yield

    app = FastAPI(lifespan=lifespan)
    app.state.db_path = db_path
    app.include_router(router)
    sockets = defaultdict(set)

    async def persist_and_push(chat, user):
        if chat.sender != user:
            raise HTTPException(403, "Sender must match the signed-in account.")
        users = await run_in_threadpool(storage.list_users, db_path)
        if chat.to not in users:
            raise HTTPException(404, "Recipient does not exist.")
        message = chat.model_dump(by_alias=True)
        try:
            inserted = await run_in_threadpool(storage.save_message, message, db_path)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if inserted:
            # The SQLite backlog already contains the message if live delivery fails.
            for socket in tuple(sockets.get(chat.to, ())):
                try:
                    token = socket.cookies.get(SESSION_COOKIE)
                    if await run_in_threadpool(storage.session_user, token, db_path) != chat.to:
                        sockets[chat.to].discard(socket)
                        await socket.close(code=1008)
                        continue
                    await socket.send_json(message)
                except (WebSocketDisconnect, OSError, RuntimeError):
                    sockets[chat.to].discard(socket)

    @app.post("/http/send")
    async def send(chat: Chat, user: str = Depends(require_user)):
        await persist_and_push(chat, user)
        return {"ok": True}

    @app.post("/http/ack/{name}")
    def ack(name: str, receipt: Ack, user: str = Depends(require_user)):
        if name != user:
            raise HTTPException(403, "That inbox belongs to another account.")
        storage.mark_delivered(user, receipt.id, db_path)
        return {"ok": True}

    @app.get("/http/poll/{name}")
    def poll(name: str, user: str = Depends(require_user)):
        if name != user:
            raise HTTPException(403, "That inbox belongs to another account.")
        return {"messages": storage.get_missed_messages(user, db_path)}

    @app.websocket("/ws/{name}")
    async def websocket(socket: WebSocket, name: str):
        token = socket.cookies.get(SESSION_COOKIE)
        user = await run_in_threadpool(storage.session_user, token, db_path)
        origin = socket.headers.get("origin")
        scheme = "https" if socket.url.scheme == "wss" else "http"
        if not user or user != name or (origin and origin != f"{scheme}://{socket.url.netloc}"):
            await socket.close(code=1008)
            return

        await socket.accept()
        sockets[user].add(socket)
        try:
            missed = await run_in_threadpool(storage.get_missed_messages, user, db_path)
            for message in missed:
                await socket.send_json(message)
            while True:
                frame = await socket.receive_json()
                if not await run_in_threadpool(storage.session_user, token, db_path):
                    await socket.close(code=1008)
                    return
                try:
                    if isinstance(frame, dict) and frame.get("type") == "ack":
                        receipt = Ack.model_validate(frame)
                        await run_in_threadpool(storage.mark_delivered, user, receipt.id, db_path)
                    else:
                        chat = Chat.model_validate(frame)
                        await persist_and_push(chat, user)
                        await socket.send_json({"type": "ack", "id": chat.id})
                except (HTTPException, ValidationError) as error:
                    detail = error.detail if isinstance(error, HTTPException) else "Invalid message."
                    payload = {"type": "error", "code": "bad_message", "detail": detail}
                    if isinstance(frame, dict) and isinstance(frame.get("id"), str):
                        payload["id"] = frame["id"]
                    await socket.send_json(payload)
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            sockets[user].discard(socket)

    root = Path(__file__).resolve().parent.parent
    app.mount("/", StaticFiles(directory=root / "client", html=True), name="client")
    return app


app = create_app()
