"""Authentication, sessions and role / project-level access control.

* Passwords: scrypt (memory-hard KDF from the Python standard library) with a random 16-byte salt.
* Sessions: random 256-bit token in an HttpOnly, SameSite=Strict cookie; only its SHA-256 is stored.
* CSRF: every state-changing /api request must carry the X-DD header (see app.py middleware); browsers
  cannot add custom headers to cross-site requests without CORS, which is not enabled.
* Login throttling: 5 failed attempts per username → 60 s lock.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Request

from .config import SESSION_HOURS
from .db import db, now, one

COOKIE = "dd_session"
_N, _R, _P = 2 ** 14, 8, 1
_fail: dict[str, list] = {}
_fail_lock = threading.Lock()


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${h.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, h = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(h) // 2)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


def check_password_policy(pw: str):
    if len(pw) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if len(pw) > 128:
        raise HTTPException(400, "Password is too long")
    if pw.isdigit() or pw.isalpha():
        raise HTTPException(400, "Use letters and numbers (or symbols) in the password")


def throttle_check(username: str):
    with _fail_lock:
        rec = _fail.get(username.lower())
        if rec and rec[0] >= 5 and time.time() - rec[1] < 60:
            raise HTTPException(429, "Too many failed attempts. Wait one minute and try again.")


def throttle_fail(username: str):
    with _fail_lock:
        rec = _fail.setdefault(username.lower(), [0, 0.0])
        if time.time() - rec[1] > 60:
            rec[0] = 0
        rec[0] += 1
        rec[1] = time.time()


def throttle_reset(username: str):
    with _fail_lock:
        _fail.pop(username.lower(), None)


def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(con, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    exp = (datetime.now() + timedelta(hours=SESSION_HOURS)).isoformat(timespec="seconds")
    con.execute("DELETE FROM sessions WHERE expires_at < ?", (now(),))
    con.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                (_th(token), user_id, now(), exp))
    return token


def end_session(con, token: str):
    con.execute("DELETE FROM sessions WHERE token_hash = ?", (_th(token),))


def set_cookie(resp, token: str):
    resp.set_cookie(COOKIE, token, max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", path="/")


def public_user(u: dict) -> dict:
    return {k: u[k] for k in ("id", "username", "full_name", "designation", "role", "active", "created_at", "last_login", "can_verify_refs") if k in u}


def user_from_request(request: Request) -> dict | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with db() as con:
        u = one(con.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ? AND u.active = 1",
            (_th(token), now())))
    return u


def current_user(request: Request) -> dict:
    u = user_from_request(request)
    if not u:
        raise HTTPException(401, "Please sign in")
    return u


def require(*roles):
    def dep(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Your role does not allow this action")
        return user
    return dep


def can_verify_refs(user: dict) -> bool:
    """Verify references / approve clauses: administrators, or users an administrator has authorised."""
    return user["role"] == "admin" or bool(user.get("can_verify_refs"))


CAN_EDIT = ("admin", "engineer")          # create projects, upload, run analysis
CAN_REVIEW = ("admin", "engineer", "reviewer")


def accessible_project_ids(con, user: dict) -> list[int] | None:
    """None = all projects (administrator)."""
    if user["role"] == "admin":
        return None
    r = con.execute("""SELECT id FROM projects WHERE created_by = ? OR assigned_officer_id = ? OR is_sample = 1
                       UNION SELECT project_id FROM project_members WHERE user_id = ?""", (user["id"], user["id"], user["id"]))
    return [x[0] for x in r.fetchall()]


def get_project_for(con, user: dict, pid: int) -> dict:
    p = one(con.execute("SELECT * FROM projects WHERE id = ?", (pid,)))
    if not p:
        raise HTTPException(404, "Project not found")
    ids = accessible_project_ids(con, user)
    if ids is not None and pid not in ids:
        raise HTTPException(403, "You are not assigned to this project")
    return p


def user_can_open_project(con, uid: int, pid: int | None) -> bool:
    """Whether another user (e.g. someone a finding is assigned to) can open this project."""
    u = one(con.execute("SELECT * FROM users WHERE id = ? AND active = 1", (uid,)))
    if not u:
        return False
    if pid is None:
        return u["role"] == "admin"
    ids = accessible_project_ids(con, u)
    return ids is None or pid in ids
