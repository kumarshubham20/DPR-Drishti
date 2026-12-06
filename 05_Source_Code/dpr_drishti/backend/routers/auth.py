"""Sign-in, first-run administrator setup, profile and user management."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from core.config import ROLES
from core.db import db, log, now, one, rows
from core.security import (COOKIE, check_password_policy, current_user, end_session, get_project_for, hash_password, new_session,
                           public_user, user_can_open_project,
                           require, set_cookie, throttle_check, throttle_fail, throttle_reset, user_from_request, verify_password)

router = APIRouter(prefix="/api")
USERNAME = re.compile(r"^[A-Za-z0-9._@-]{3,40}$")


class SetupIn(BaseModel):
    username: str = Field(max_length=40)
    full_name: str = Field(max_length=80)
    designation: str = Field("", max_length=80)
    password: str = Field(max_length=128)


class LoginIn(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=128)


class PasswordIn(BaseModel):
    old_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


class ProfileIn(BaseModel):
    full_name: str = Field(max_length=80)
    designation: str = Field("", max_length=80)


class UserIn(BaseModel):
    username: str = Field(max_length=40)
    full_name: str = Field(max_length=80)
    designation: str = Field("", max_length=80)
    role: str
    password: str = Field(max_length=128)
    can_verify_refs: bool = False


class UserPatch(BaseModel):
    full_name: str | None = Field(None, max_length=80)
    designation: str | None = Field(None, max_length=80)
    role: str | None = None
    active: bool | None = None
    password: str | None = Field(None, max_length=128)
    can_verify_refs: bool | None = None


def _check_names(username: str, full_name: str):
    if not USERNAME.match(username or ""):
        raise HTTPException(400, "User name: 3–40 letters, numbers or . _ - @ (no spaces)")
    if not (full_name or "").strip():
        raise HTTPException(400, "Full name is required")


@router.get("/auth/state")
def auth_state(request: Request):
    with db() as con:
        setup = not con.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    u = user_from_request(request)
    return {"setup_needed": setup, "user": public_user(u) if u else None}


@router.post("/auth/setup")
def setup(body: SetupIn, response: Response):
    _check_names(body.username, body.full_name)
    check_password_policy(body.password)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(409, "Setup is already complete. Please sign in.")
        cur = con.execute("INSERT INTO users (username, full_name, designation, role, pw_hash, created_at, last_login) VALUES (?,?,?,?,?,?,?)",
                          (body.username.strip(), body.full_name.strip(), body.designation.strip(), "admin", hash_password(body.password), now(), now()))
        set_cookie(response, new_session(con, cur.lastrowid))
        log(con, cur.lastrowid, "Administrator account created", entity="user", entity_id=cur.lastrowid)
        u = one(con.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)))
    return {"user": public_user(u)}


@router.post("/auth/login")
def login(body: LoginIn, response: Response):
    name = body.username.strip()
    throttle_check(name)
    with db() as con:
        u = one(con.execute("SELECT * FROM users WHERE username = ?", (name,)))
        if not u or not verify_password(body.password, u["pw_hash"]):
            throttle_fail(name)
            raise HTTPException(401, "User name or password is not correct")
        if not u["active"]:
            raise HTTPException(403, "This account is deactivated. Ask an administrator.")
        throttle_reset(name)
        con.execute("UPDATE users SET last_login = ? WHERE id = ?", (now(), u["id"]))
        set_cookie(response, new_session(con, u["id"]))
        log(con, u["id"], "Signed in", entity="user", entity_id=u["id"])
    return {"user": public_user(u)}


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with db() as con:
            end_session(con, token)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/password")
def change_password(body: PasswordIn, user: dict = Depends(current_user)):
    if not verify_password(body.old_password, user["pw_hash"]):
        raise HTTPException(400, "Current password is not correct")
    check_password_policy(body.new_password)
    with db() as con:
        con.execute("UPDATE users SET pw_hash = ? WHERE id = ?", (hash_password(body.new_password), user["id"]))
        log(con, user["id"], "Password changed", entity="user", entity_id=user["id"])
    return {"ok": True}


@router.patch("/auth/profile")
def profile(body: ProfileIn, user: dict = Depends(current_user)):
    if not body.full_name.strip():
        raise HTTPException(400, "Full name is required")
    with db() as con:
        con.execute("UPDATE users SET full_name = ?, designation = ? WHERE id = ?", (body.full_name.strip(), body.designation.strip(), user["id"]))
        u = one(con.execute("SELECT * FROM users WHERE id = ?", (user["id"],)))
    return {"user": public_user(u)}


# ------------------------------------------------------------- user management (administrator)
@router.get("/users/directory")
def directory(project_id: int | None = None, user: dict = Depends(current_user)):
    """Minimal list for assigning officers / members (any signed-in user). With project_id: only the people who can
    open that project (used when a finding is assigned to someone)."""
    with db() as con:
        out = rows(con.execute("SELECT id, full_name, designation, role FROM users WHERE active = 1 ORDER BY full_name"))
        if project_id:
            get_project_for(con, user, project_id)
            out = [u for u in out if user_can_open_project(con, u["id"], project_id)]
        return out


@router.get("/users")
def list_users(user: dict = Depends(require("admin"))):
    with db() as con:
        us = rows(con.execute("SELECT * FROM users ORDER BY role, full_name"))
        counts = {r[0]: r[1] for r in con.execute("SELECT user_id, COUNT(*) FROM project_members GROUP BY user_id").fetchall()}
    return [{**public_user(u), "projects": counts.get(u["id"], 0)} for u in us]


@router.post("/users")
def create_user(body: UserIn, user: dict = Depends(require("admin"))):
    _check_names(body.username, body.full_name)
    if body.role not in ROLES:
        raise HTTPException(400, "Role must be admin, engineer or reviewer")
    check_password_policy(body.password)
    with db() as con:
        if one(con.execute("SELECT id FROM users WHERE username = ?", (body.username.strip(),))):
            raise HTTPException(409, "This user name is already taken")
        cur = con.execute("INSERT INTO users (username, full_name, designation, role, pw_hash, created_at, can_verify_refs) VALUES (?,?,?,?,?,?,?)",
                          (body.username.strip(), body.full_name.strip(), body.designation.strip(), body.role, hash_password(body.password), now(),
                           int(body.can_verify_refs)))
        log(con, user["id"], "User created", entity="user", entity_id=cur.lastrowid, details=f"{body.username} ({body.role})")
        return public_user(one(con.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,))))


@router.patch("/users/{uid}")
def update_user(uid: int, body: UserPatch, user: dict = Depends(require("admin"))):
    with db() as con:
        u = one(con.execute("SELECT * FROM users WHERE id = ?", (uid,)))
        if not u:
            raise HTTPException(404, "User not found")
        if body.role is not None and body.role not in ROLES:
            raise HTTPException(400, "Role must be admin, engineer or reviewer")
        demote = (body.role is not None and body.role != "admin") or body.active is False
        if u["role"] == "admin" and demote:
            if uid == user["id"]:
                raise HTTPException(400, "You cannot remove your own administrator access or deactivate yourself")
            n = con.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0]
            if n <= 1:
                raise HTTPException(400, "At least one active administrator is required")
        changes = []
        for f in ("full_name", "designation", "role"):
            v = getattr(body, f)
            if v is not None and v != u[f]:
                if f == "full_name" and not v.strip():
                    raise HTTPException(400, "Full name is required")
                con.execute(f"UPDATE users SET {f} = ? WHERE id = ?", (v.strip(), uid))
                changes.append(f"{f}: {v}")
        if body.active is not None and int(body.active) != u["active"]:
            con.execute("UPDATE users SET active = ? WHERE id = ?", (int(body.active), uid))
            if not body.active:
                con.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
            changes.append("activated" if body.active else "deactivated")
        if body.can_verify_refs is not None and int(body.can_verify_refs) != (u.get("can_verify_refs") or 0):
            con.execute("UPDATE users SET can_verify_refs = ? WHERE id = ?", (int(body.can_verify_refs), uid))
            changes.append("may verify references" if body.can_verify_refs else "may no longer verify references")
        if body.password:
            check_password_policy(body.password)
            con.execute("UPDATE users SET pw_hash = ? WHERE id = ?", (hash_password(body.password), uid))
            con.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
            changes.append("password reset")
        if changes:
            log(con, user["id"], "User updated", entity="user", entity_id=uid, details=f"{u['username']}: " + ", ".join(changes))
        return public_user(one(con.execute("SELECT * FROM users WHERE id = ?", (uid,))))
