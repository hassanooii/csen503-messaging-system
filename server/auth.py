"""Account routes shared by the phone UI and server transports."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import storage

router = APIRouter(prefix="/api")
SESSION_COOKIE = "chat_session"


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=32, pattern=r"^[a-zA-Z0-9_]+$")
    password: str = Field(min_length=1, max_length=128, repr=False)


def require_user(request: Request):
    username = storage.session_user(request.cookies.get(SESSION_COOKIE), request.app.state.db_path)
    if username is None:
        raise HTTPException(status_code=401, detail="Please log in.")
    return username


@router.post("/register")
def register(credentials: Credentials, request: Request):
    if len(credentials.password) < 8:
        return JSONResponse({"ok": False, "error": "Use at least eight characters."}, 400)
    if not storage.register_user(credentials.username, credentials.password, request.app.state.db_path):
        return JSONResponse({"ok": False, "error": "Username already taken."}, 409)
    return {"ok": True}


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response):
    token = storage.login_user(credentials.username, credentials.password, request.app.state.db_path)
    if token is None:
        return JSONResponse({"ok": False, "error": "Wrong username or password."}, 401)
    response.set_cookie(
        SESSION_COOKIE, token, max_age=storage.SESSION_SECONDS, httponly=True,
        secure=request.url.scheme == "https", samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.get("/session")
def session(response: Response, username: str = Depends(require_user)):
    response.headers["Cache-Control"] = "no-store"
    return {"username": username}


@router.post("/logout")
def logout(request: Request, response: Response):
    storage.end_session(request.cookies.get(SESSION_COOKIE), request.app.state.db_path)
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@router.get("/users")
def users(request: Request, username: str = Depends(require_user)):
    return storage.list_users(request.app.state.db_path)


@router.get("/history/{user}")
def history(user: str, request: Request, response: Response, username: str = Depends(require_user)):
    if user != username:
        raise HTTPException(status_code=403, detail="That history belongs to another account.")
    response.headers["Cache-Control"] = "no-store"
    return storage.get_history(username, request.app.state.db_path)
