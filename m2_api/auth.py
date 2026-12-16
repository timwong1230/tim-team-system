"""Team accounts from the reviewed import only. No default or trial login."""

import hashlib
import os
import secrets
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from tt_core import passwords

from .db import connection

router = APIRouter()
COOKIE = "m2_session"
_dummy = passwords.hash_password(secrets.token_hex())


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


class NewPassword(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(db, response, username):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM m2_sessions WHERE expires_at <= now()")
    db.execute("""INSERT INTO m2_sessions(token_hash,username,expires_at)
                  VALUES (%s,%s,now()+interval '12 hours')""", (digest(token), username))
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax",
                        secure=os.getenv("M2_LOCAL_HTTP") != "1", path="/api")


def session(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with connection() as db:
            user = db.execute("""
                UPDATE m2_sessions s SET last_seen=now()
                FROM m2_users u WHERE u.username=s.username AND u.active
                  AND u.role IN ('Leader','Member') AND s.token_hash=%s
                  AND s.expires_at > now() AND s.last_seen > now()-interval '30 minutes'
                RETURNING u.username, u.role, u.must_change
            """, (digest(token),)).fetchone()
            if user:
                expected = request.headers.get("x-m2-viewer")
                if expected is not None and unquote(expected) != user["username"]:
                    raise HTTPException(401, "帳戶已切換，請重新登入。")
                return user
    raise HTTPException(401, "請重新登入。")


def current_user(user=Depends(session)):
    if user["must_change"]:
        raise HTTPException(403, "請先更改密碼。")
    return user


@router.get("/session")
def me(user=Depends(session)):
    return user


@router.post("/login")
def login(body: Login, response: Response, request: Request):
    with connection() as db:
        row = db.execute("""
            SELECT username, password_hash, role, must_change, failed_attempts,
                   last_failure > now()-interval '5 minutes' AS recent
            FROM m2_users WHERE lower(username)=lower(%s)
              AND active AND role IN ('Member','Leader') FOR UPDATE
        """, (body.username.strip(),)).fetchone()
        failures = row["failed_attempts"] if row and row["recent"] else 0
        if failures >= 6:
            raise HTTPException(429, "嘗試次數過多，請稍後再試。")
        valid = passwords.verify_password(row["password_hash"] if row else _dummy, body.password)
        if row and valid:
            db.execute("UPDATE m2_users SET failed_attempts=0 WHERE username=%s", (row["username"],))
            db.execute("DELETE FROM m2_sessions WHERE token_hash=%s",
                       (digest(request.cookies.get(COOKIE, "")),))
            issue(db, response, row["username"])
            return {k: row[k] for k in ("username", "role", "must_change")}
        if row:
            db.execute("UPDATE m2_users SET failed_attempts=%s,last_failure=now() WHERE username=%s",
                       (failures + 1, row["username"]))
    raise HTTPException(401, "登入名或密碼不正確，請使用已開通嘅團隊帳戶。")


@router.post("/change-password")
def change_password(body: NewPassword, response: Response, user=Depends(session)):
    if not user["must_change"]:
        raise HTTPException(403, "此操作只供首次設定密碼。")
    username = user["username"]
    error = passwords.validate_new_password(username, body.password)
    if error:
        raise HTTPException(422, error)
    with connection() as db:
        result = db.execute("""UPDATE m2_users SET password_hash=%s, must_change=false
                               WHERE username=%s AND must_change AND active""",
                            (passwords.hash_password(body.password), username))
        if not result.rowcount:
            raise HTTPException(409, "帳戶已更新，請重新登入。")
        db.execute("DELETE FROM m2_sessions WHERE username=%s", (username,))
        issue(db, response, username)
    return {**user, "must_change": False}


@router.post("/logout", dependencies=[Depends(session)])
def logout(request: Request, response: Response):
    with connection() as db:
        db.execute("DELETE FROM m2_sessions WHERE token_hash=%s",
                   (digest(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE, path="/api")
    return {"ok": True}
