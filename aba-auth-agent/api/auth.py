"""Sign-in for the API. Every other route depends on `require_user`.

Password first, then (always in production) a six-digit code from an authenticator app. Someone
new also chooses their own password and links their phone on the way in. Until every step is
done the browser only holds a short-lived pending sign-in, which opens nothing else.
"""

import os
import secrets
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlsplit

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import auth_config
from api import totp
from auth_config import get_user, hash_password, password_matches, password_problem
from data import store

router = APIRouter(prefix="/api/auth", tags=["auth"])

MAX_FAILURES = 5
LOCKOUT_SECONDS = 300
_failures: dict[str, list[float]] = {}

IDLE_MINUTES = 30
MAX_SESSION_HOURS = 12
PENDING_SECONDS = 600

# A real bcrypt hash to check against when the username doesn't exist, so a wrong username
# takes as long to reject as a wrong password.
_DUMMY_HASH = hash_password("not-a-real-password")


@dataclass
class PendingLogin:
    """Someone whose password was right but who isn't signed in yet."""

    username: str
    password_hash: str  # a reset meanwhile makes this sign-in void
    new_secret: str = field(default_factory=totp.new_secret, repr=False)  # used only when linking a phone
    code_ok: bool = False
    expires: float = field(default_factory=lambda: time.time() + PENDING_SECONDS)


# In memory like the import jobs: a restart just means signing in again
_pending: dict[str, PendingLogin] = {}
_last_step: dict[str, int] = {}  # newest code each user has used, so none works twice


class LoginBody(BaseModel):
    username: str
    password: str


class PasswordBody(BaseModel):
    password: str


class CodeBody(BaseModel):
    code: str


def _ip(request: Request) -> Optional[str]:
    return request.client.host if request.client else None


def _check_not_locked(username: str) -> None:
    cutoff = time.time() - LOCKOUT_SECONDS
    recent = [t for t in _failures.get(username, []) if t > cutoff]
    _failures[username] = recent
    if len(recent) >= MAX_FAILURES:
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")


def _failed(request: Request, username: str, action: str) -> None:
    _failures.setdefault(username, []).append(time.time())
    # People sometimes type a password in the username box, so an unknown one isn't written down
    known = username if get_user(username) else None
    store.record_activity(action, known, _ip(request), 401, detail=None if known else "Unknown username")


def authenticate(username: str, password: str) -> Optional[dict]:
    """The user's record if the password is right, else None."""
    user = get_user(username)
    valid = password_matches(password, (user or {}).get("password") or _DUMMY_HASH)
    return user if user and valid else None


def _user_json(username: str, user: dict) -> dict:
    return {
        "username": username,
        "name": user.get("name", username),
        "role": user.get("role", "clinician"),
        "idle_minutes": IDLE_MINUTES,
    }


def _next_step(request: Request, pending: PendingLogin) -> dict:
    """What this sign-in still needs, or the signed-in user once nothing is left."""
    user = get_user(pending.username) or {}
    # The phone comes first, so a temporary password alone can't be used to change anything
    if user.get("totp_secret") and not pending.code_ok:
        return {"next": "code"}
    if user.get("must_change_password"):
        return {"next": "password"}
    if auth_config.is_production() and not pending.code_ok:
        qr = segno.make(totp.setup_uri(pending.new_secret, pending.username), error="m")
        return {"next": "link_phone", "secret": pending.new_secret, "qr": qr.svg_data_uri(scale=5, border=4, light="#fff")}
    return _sign_in(request, pending.username, user)


def _sign_in(request: Request, username: str, user: dict) -> dict:
    _pending.pop(request.session.get("pending", ""), None)
    _failures.pop(username, None)
    request.session.clear()
    request.session["token"] = store.create_session(username)
    store.record_activity("Signed in", username, _ip(request), 200)
    return _user_json(username, user)


def _pending_login(request: Request) -> PendingLogin:
    pending = _pending.get(request.session.get("pending", ""))
    user = get_user(pending.username) if pending else None
    if not pending or not user or pending.expires < time.time() or user.get("password") != pending.password_hash:
        raise HTTPException(401, "That took too long. Start again with your username and password.")
    _check_not_locked(pending.username)
    return pending


@router.post("/login")
def login(body: LoginBody, request: Request) -> dict:
    _check_not_locked(body.username)
    user = authenticate(body.username, body.password)
    if user is None:
        _failed(request, body.username, "Sign-in failed: wrong password")
        raise HTTPException(401, "Username or password is incorrect.")

    now = time.time()
    for key in [k for k, p in list(_pending.items()) if p.expires < now]:
        _pending.pop(key, None)
    end_session(request)
    key = secrets.token_urlsafe(32)
    pending = _pending[key] = PendingLogin(body.username, user["password"])
    request.session["pending"] = key
    return _next_step(request, pending)


@router.post("/password")
def choose_password(body: PasswordBody, request: Request) -> dict:
    """Replace a temporary password. Only offered while signing in with one."""
    pending = _pending_login(request)
    user = get_user(pending.username)
    if user.get("totp_secret") and not pending.code_ok:
        raise HTTPException(409, "Enter the code from your phone first.")
    if not user.get("must_change_password"):
        raise HTTPException(409, "Your password doesn't need changing.")
    problem = password_problem(body.password)
    if problem is None and password_matches(body.password, user["password"]):
        problem = "Choose a password different from the temporary one."
    if problem:
        raise HTTPException(422, problem)
    new_hash = hash_password(body.password)
    with auth_config.edit_auth_config() as config:
        saved = config["credentials"]["usernames"][pending.username]
        saved["password"] = new_hash
        saved.pop("must_change_password", None)
    pending.password_hash = new_hash
    store.record_activity("Changed password", pending.username, _ip(request), 200)
    return _next_step(request, pending)


@router.post("/code")
def check_code(body: CodeBody, request: Request) -> dict:
    """The six-digit code: finishes a sign-in, or links the phone the first time."""
    pending = _pending_login(request)
    username = pending.username
    user = get_user(username)
    linked = user.get("totp_secret")
    if not linked and user.get("must_change_password"):
        raise HTTPException(409, "Choose a new password first.")
    step = totp.matching_step(linked or pending.new_secret, body.code.replace(" ", ""))
    if step is None or step <= _last_step.get(username, -1):
        _failed(request, username, "Sign-in failed: wrong code")
        raise HTTPException(401, "That code didn't work. Wait for a new one and try again.")
    _last_step[username] = step
    if not linked:
        with auth_config.edit_auth_config() as config:
            config["credentials"]["usernames"][username]["totp_secret"] = pending.new_secret
        store.record_activity("Linked a phone for sign-in codes", username, _ip(request), 200)
    pending.code_ok = True
    return _next_step(request, pending)


def end_session(request: Request) -> None:
    if token := request.session.get("token"):
        store.end_session(token)
    _pending.pop(request.session.get("pending", ""), None)
    request.session.clear()


@router.post("/logout")
def logout(request: Request) -> dict:
    user = _session_user(request)
    end_session(request)
    if user:
        store.record_activity("Signed out", user["username"], _ip(request), 200)
    return {"ok": True}


# --- Skipping sign-in on your own machine ---------------------------------------------
# Opt-in with ABA_LOCAL_NO_LOGIN=1 (the local run configuration sets it). Even then it only
# applies to a request that is plainly from a browser on this computer talking to
# localhost, because other websites you visit can also send requests to localhost.

LOCAL_USER = {"username": "local", "name": "Local tester", "role": "admin", "local": True}
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded")


def local_login_skip_enabled() -> bool:
    enabled = os.environ.get("ABA_LOCAL_NO_LOGIN", "").lower() in ("1", "true", "yes")
    return enabled and not auth_config.is_production()


def _hostname(host_header: str) -> str:
    """The host part of a Host header: 'localhost:5173' -> 'localhost', '[::1]:8000' -> '::1'."""
    host = host_header.strip()
    if host.startswith("["):
        return host[1:].split("]")[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def is_local_request(request: Request) -> bool:
    """True only for a same-machine, same-site request addressed to localhost."""
    if not local_login_skip_enabled():
        return False
    if (request.client.host if request.client else None) not in _LOOPBACK:
        return False  # the connection isn't from this machine
    if _hostname(request.headers.get("host", "")) not in _LOOPBACK:
        return False  # addressed to some other name (DNS rebinding)
    if any(header in request.headers for header in _PROXY_HEADERS):
        return False  # came through a proxy, so the loopback address says nothing
    if request.headers.get("sec-fetch-site") == "cross-site":
        return False  # the browser says another website caused this request
    origin = request.headers.get("origin")
    if origin and (urlsplit(origin).hostname or "") not in _LOOPBACK:
        return False  # a form or script on another site
    return True


def _session_user(request: Request) -> Optional[dict]:
    token = request.session.get("token")
    username = store.touch_session(token, IDLE_MINUTES * 60, MAX_SESSION_HOURS * 3600) if token else None
    user = get_user(username) if username else None  # removed users are out at once
    return _user_json(username, user) if user else None


def require_user(request: Request) -> dict:
    user = _session_user(request) or (LOCAL_USER if is_local_request(request) else None)
    if user is None:
        raise HTTPException(401, "Not signed in.")
    request.state.username = user["username"]  # for the activity log
    return user


def require_admin(user: dict = Depends(require_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Only an administrator can see this.")
    return user


@router.get("/me")
def me(user: dict = Depends(require_user)) -> dict:
    return user
