"""PostgreSQL membership administration and personal settings."""

import base64
import io
import os
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from PIL import Image, ImageOps
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from tt_core import passwords
from tt_core.constants import GUEST_USERNAMES, INACTIVE_MEMBERS
from . import auth, drive
from .db import connection

router = APIRouter()
RESERVED = {n.casefold() for n in GUEST_USERNAMES + INACTIVE_MEMBERS}


def leader(user=Depends(auth.current_user)):
    if user["role"] != "Leader":
        raise HTTPException(403, "只限團隊經理。")
    return user


def protected(row):
    return bool(os.getenv("M2_STAGING_DATABASE_URL")) and not row["demo_created"]


class Account(BaseModel):
    username: str = Field(min_length=1, max_length=128, pattern=r"^[^\x00]+$")


class Create(Account):
    username: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{1,19}$")
    role: Literal["Member", "Leader"]


class Manage(Account):
    action: Literal["reset", "disable", "enable"]


class Change(auth.NewPassword):
    current: str = Field(min_length=1, max_length=1024)


class Avatar(BaseModel):
    image: str = Field(max_length=2_800_000)


@router.get("/profile")
def profile(user=Depends(auth.current_user)):
    with connection() as db:
        row = db.execute("SELECT team, avatar, demo_created FROM m2_users WHERE username=%s",
                         (user["username"],)).fetchone()
    # Never cause the browser to request an arbitrary avatar URL from an old sheet.
    avatar = row["avatar"]
    return {"team": row["team"], "avatar": avatar if avatar.startswith("data:image/jpeg;base64,") else "",
            "protected": protected(row)}


@router.post("/profile/avatar")
def avatar(body: Avatar, user=Depends(auth.current_user)):
    value = ""
    if body.image:
        try:
            with Image.open(io.BytesIO(base64.b64decode(body.image, validate=True)),
                            formats=["JPEG", "PNG"]) as source:
                if source.width * source.height > 16_000_000:
                    raise ValueError
                source.thumbnail((512, 512))
                image = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (160, 160))
                buf = io.BytesIO()
                image.save(buf, format="JPEG", quality=85)
                value = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        except (ValueError, OSError, Image.DecompressionBombError, SyntaxError):
            raise HTTPException(422, "請使用 2 MB 以內嘅 JPG 或 PNG 圖片。") from None
    with connection() as db:
        db.execute("UPDATE m2_users SET avatar=%s WHERE username=%s", (value, user["username"]))
    return {"avatar": value}


@router.post("/profile/password")
def change_password(body: Change, response: Response, user=Depends(auth.current_user)):
    name = user["username"]
    problem = passwords.validate_new_password(name, body.password)
    if problem or body.current == body.password:
        raise HTTPException(422, problem or "新密碼唔可以同舊密碼相同。")
    with connection() as db:
        row = db.execute("""SELECT password_hash, demo_created, failed_attempts,
                            last_failure > now()-interval '5 minutes' AS recent
                            FROM m2_users WHERE username=%s AND active FOR UPDATE""", (name,)).fetchone()
        if not row or protected(row):
            raise HTTPException(403, "示範帳戶密碼由部署設定管理。")
        attempts = row["failed_attempts"] if row["recent"] else 0
        if attempts >= 6:
            raise HTTPException(429, "嘗試次數過多，請稍後再試。")
        if passwords.verify_password(row["password_hash"], body.current):
            db.execute("UPDATE m2_users SET password_hash=%s, failed_attempts=0 WHERE username=%s",
                       (passwords.hash_password(body.password), name))
            db.execute("DELETE FROM m2_sessions WHERE username=%s", (name,))
            auth.issue(db, response, name)
            return {"ok": True}
        db.execute("UPDATE m2_users SET failed_attempts=%s, last_failure=now() WHERE username=%s",
                   (attempts + 1, name))
    raise HTTPException(403, "現時密碼唔正確。")


@router.get("/admin/accounts")
def accounts(user=Depends(leader)):
    with connection() as db:
        rows = db.execute("""SELECT username, role, active, must_change, demo_created
                             FROM m2_users ORDER BY active DESC, lower(username)""").fetchall()
    for row in rows:
        row["locked"] = (protected(row) or row["username"] == user["username"] or
                         row["role"] == "Guest" or row["username"].casefold() in RESERVED)
        del row["demo_created"]
    return rows


def audit(db, actor, target, action):
    db.execute("INSERT INTO m2_admin_events(actor,account,action) VALUES (%s,%s,%s)", (actor, target, action))


@router.post("/admin/accounts")
def create(body: Create, user=Depends(leader)):
    if body.username.casefold() in RESERVED:
        raise HTTPException(409, "呢個登入名已被保留。")
    staging = bool(os.getenv("M2_STAGING_DATABASE_URL"))
    temp = secrets.token_urlsafe(15)
    with connection() as db:
        if staging:
            db.execute("LOCK TABLE m2_users IN SHARE ROW EXCLUSIVE MODE")
            if db.execute("SELECT count(*) AS n FROM m2_users WHERE demo_created").fetchone()["n"] >= 20:
                raise HTTPException(409, "測試版最多可額外建立 20 個帳戶。")
        try:
            db.execute("""INSERT INTO m2_users(username,password_hash,role,must_change,demo_created)
                          VALUES (%s,%s,%s,true,%s)""",
                       (body.username, passwords.hash_password(temp), body.role, staging))
        except UniqueViolation:
            raise HTTPException(409, "呢個登入名已經有人用。") from None
        audit(db, user["username"], body.username, "create")
    return {"temporary": temp}


@router.post("/admin/manage")
def manage(body: Manage, user=Depends(leader)):
    name = body.username
    temp = None
    with connection() as db:
        # Serialize overlapping changes so two managers cannot suspend each other.
        rows = db.execute("""SELECT username,active,role,demo_created,must_change
                             FROM m2_users WHERE username IN (%s,%s)
                             ORDER BY username COLLATE "C" FOR UPDATE""", (user["username"], name))
        accounts = {row["username"]: row for row in rows}
        actor = accounts.get(user["username"])
        if not actor or not actor["active"] or actor["must_change"] or actor["role"] != "Leader":
            raise HTTPException(403, "請重新登入。")
        target = accounts.get(name)
        if not target:
            raise HTTPException(404, "搵唔到帳戶。")
        if (protected(target) or target["role"] == "Guest" or name.casefold() in RESERVED
                or name == user["username"]):
            raise HTTPException(403, "唔可以更改呢個帳戶。")
        if body.action == "disable":
            db.execute("UPDATE m2_users SET active=false WHERE username=%s", (name,))
        else:
            if (body.action == "enable") == target["active"]:
                raise HTTPException(409, "帳戶狀態已變，請重新整理。")
            temp = secrets.token_urlsafe(15)
            db.execute("""UPDATE m2_users SET active=true, password_hash=%s, must_change=true,
                          failed_attempts=0 WHERE username=%s""", (passwords.hash_password(temp), name))
        db.execute("DELETE FROM m2_sessions WHERE username=%s", (name,))
        audit(db, user["username"], name, body.action)
    return {"temporary": temp}


@router.get("/admin/health")
def health(user=Depends(leader)):
    with connection() as db:
        counts = db.execute("""SELECT (SELECT count(*) FROM m2_users WHERE active) AS accounts,
                              (SELECT count(*) FROM m2_cases) AS cases,
                              (SELECT count(*) FROM m2_events) AS events,
                              (SELECT count(*) FROM m2_fyc) AS reports""").fetchone()
        log = db.execute("""SELECT actor, account, action, recorded_at FROM m2_admin_events
                            ORDER BY id DESC LIMIT 15""").fetchall()
    staging = bool(os.getenv("M2_STAGING_DATABASE_URL"))
    return {"counts": counts, "log": log, "staging": staging, "drive": drive.configured(),
            "telegram": not staging and bool(os.getenv("M2_TELEGRAM_BOT_TOKEN"))}
