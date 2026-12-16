"""Personal Telegram opt-in and a separate, dry-by-default PostgreSQL job."""

import argparse
import json
import os
import re
import secrets
from datetime import timedelta

import pandas as pd
import psycopg
from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row

from tt_core import telegram_reminders as telegram
from tt_core.constants import WEEKLY_MIN_ACTS
from tt_core.weekly_report import is_checkin_challenge_skipped

from .auth import current_user, digest
from .db import connection, dsn

router = APIRouter(prefix="/reminders")


def _production():
    return not os.getenv("M2_STAGING_DATABASE_URL") and os.getenv("M2_LOCAL_HTTP") != "1"


def _token():
    return os.getenv("M2_TELEGRAM_BOT_TOKEN", "").strip() if _production() else ""


def _call(method, **params):
    # The legacy transport falls back to Sheets for *any* falsy token.
    token = _token()
    if not token:
        raise HTTPException(403, "呢個環境未開放 Telegram 提醒。")
    try:
        return telegram.api(method, token=token, **params)
    except Exception:
        # Provider errors can contain the token URL, message or recipient.
        raise HTTPException(502, "暫時連唔到 Telegram，請稍後再試。") from None


def _daily(db, username, today):
    rows = db.execute("""
        SELECT next_date FROM m2_cases
        WHERE owner=%s AND status='open' AND next_date<=%s
    """, (username, today)).fetchall()
    return telegram.daily_message(username, pd.DataFrame(rows), today)


def _weekly(db, username, today):
    count = db.execute("""
        SELECT count(*) AS n FROM m2_events
        WHERE owner=%s AND points IS NOT NULL AND act_date BETWEEN %s AND %s
    """, (username, today - timedelta(days=today.weekday()), today)).fetchone()["n"]
    return telegram.weekly_message(username, count, WEEKLY_MIN_ACTS)


def _participates(user):
    return user["role"] == "Member" and not is_checkin_challenge_skipped(user["username"])


@router.get("")
def preview(user=Depends(current_user)):
    name, today = user["username"], telegram.hk_today()
    weekly = _participates(user)
    with connection() as db:
        linked = _production() and bool(db.execute(
            "SELECT 1 FROM m2_telegram_links WHERE username=%s", (name,)
        ).fetchone())
        return dict(today=today, enabled=bool(_token()), linked=linked,
                    daily=_daily(db, name, today), participates=weekly,
                    weekly=_weekly(db, name, today) if weekly else None)


@router.post("/link")
def start_link(user=Depends(current_user)):
    bot = _call("getMe")
    handle = bot.get("username", "") if isinstance(bot, dict) else ""
    if not isinstance(handle, str) or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", handle):
        raise HTTPException(502, "未能確認 Telegram 機械人。")
    code = secrets.token_urlsafe(24)
    with connection() as db:
        if db.execute("SELECT 1 FROM m2_telegram_links WHERE username=%s",
                      (user["username"],)).fetchone():
            raise HTTPException(409, "已連接，請先解除連接。")
        db.execute("""
            INSERT INTO m2_telegram_pending VALUES (%s,%s,now()+interval '10 minutes')
            ON CONFLICT (username) DO UPDATE
            SET code_hash=excluded.code_hash, expires_at=excluded.expires_at
        """, (user["username"], digest(code)))
    return {"url": f"https://t.me/{handle}?start={code}"}


def _private_chats(updates, code_hash):
    chats = set()
    for update in updates or []:
        message = update.get("message") or {}
        chat, sender = message.get("chat") or {}, message.get("from") or {}
        chat_id = chat.get("id")
        parts = str(message.get("text", "")).split()
        if (chat.get("type") == "private" and type(chat_id) is int and chat_id > 0
                and sender.get("id") == chat_id and not sender.get("is_bot")
                and len(parts) == 2 and parts[0] == "/start" and digest(parts[1]) == code_hash):
            chats.add(chat_id)
    return chats


@router.post("/confirm")
def confirm(user=Depends(current_user)):
    name = user["username"]
    if not _token():
        raise HTTPException(403, "呢個環境未開放 Telegram 提醒。")
    expired = "連結已失效，請重新產生連結。"
    with connection() as db:
        pending = db.execute("""
            SELECT code_hash FROM m2_telegram_pending WHERE username=%s AND expires_at>now()
        """, (name,)).fetchone()
    if not pending:
        raise HTTPException(409, expired)
    # Dedicated bot only. Look back without acknowledging another pending Start.
    updates = _call("getUpdates", offset=-100, timeout=0, allowed_updates='["message"]')
    chats = _private_chats(updates, pending["code_hash"])
    if not chats:
        raise HTTPException(409, "未收到你嘅 Start。請喺 Telegram 撳 Start，再返嚟確認。")
    if len(chats) != 1:
        raise HTTPException(409, "多人使用同一連結，請重新產生連結。")
    with connection() as db:
        consumed = db.execute("""
            DELETE FROM m2_telegram_pending
            WHERE username=%s AND code_hash=%s AND expires_at>now()
        """, (name, pending["code_hash"]))
        if not consumed.rowcount:
            raise HTTPException(409, expired)
        linked = db.execute("""
            INSERT INTO m2_telegram_links (username,chat_id) VALUES (%s,%s)
            ON CONFLICT DO NOTHING
        """, (name, chats.pop()))
        if not linked.rowcount:
            raise HTTPException(409, "已連接其他帳戶，請先解除連接。")
    return {"linked": True}


@router.post("/unlink")
def unlink(user=Depends(current_user)):
    # Production users can revoke consent even while the bot token is offline.
    if not _production():
        raise HTTPException(403, "呢個環境未開放 Telegram 提醒。")
    with connection() as db:
        for table in ("m2_telegram_pending", "m2_telegram_links"):
            db.execute(f"DELETE FROM {table} WHERE username=%s", (user["username"],))
    return {"linked": False}


def run(kind, *, send=False):
    if kind not in ("daily", "weekly"):
        raise ValueError("Expected daily or weekly")
    if send and not _token():
        raise RuntimeError("Telegram delivery disabled")
    today = telegram.hk_today()
    stats = dict(kind=kind, date=today.isoformat(), dry_run=not send,
                 eligible=0, duplicate=0, sent=0, errors=0, skipped=0)
    if kind == "weekly" and today.weekday() != 6:
        return stats
    with psycopg.connect(dsn(), row_factory=dict_row, autocommit=True) as db:
        names = db.execute("SELECT username FROM m2_telegram_links").fetchall()
        for row in names:
            name = row["username"]
            key = (name, kind, today)
            with db.transaction():
                user = db.execute("""
                    SELECT username, role, chat_id FROM m2_users JOIN m2_telegram_links USING (username)
                    WHERE username=%s AND active AND NOT must_change AND role IN ('Member','Leader')
                    FOR SHARE
                """, (name,)).fetchone()
                if not user or (kind == "weekly" and not _participates(user)):
                    stats["skipped"] += 1
                    continue
                message = (_daily if kind == "daily" else _weekly)(db, name, today)
                if not message:
                    stats["skipped"] += 1
                    continue
                if send:
                    available = db.execute("""
                        INSERT INTO m2_telegram_attempts (username,kind,hk_date)
                        VALUES (%s,%s,%s) ON CONFLICT DO NOTHING
                    """, key).rowcount
                else:
                    available = not db.execute("""
                        SELECT 1 FROM m2_telegram_attempts WHERE username=%s AND kind=%s AND hk_date=%s
                    """, key).fetchone()
                if not available:
                    stats["duplicate"] += 1
                    continue
                stats["eligible"] += 1
            # Commit before contacting Telegram, including for concurrent runners.
            if send:
                try:
                    _call("sendMessage", chat_id=user["chat_id"], text=message,
                          disable_web_page_preview="true")
                    outcome = "sent"
                    stats["sent"] += 1
                except HTTPException:
                    outcome = "error"
                    stats["errors"] += 1
                db.execute("""
                    UPDATE m2_telegram_attempts SET outcome=%s
                    WHERE username=%s AND kind=%s AND hk_date=%s
                """, (outcome, *key))
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("kind", choices=["daily", "weekly"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="default: counts only")
    mode.add_argument("--send", action="store_true", help="deliver to opted-in production users")
    args = parser.parse_args(argv)
    if args.send and not _token():
        parser.error("Production delivery disabled or M2_TELEGRAM_BOT_TOKEN missing")
    try:
        stats = run(args.kind, send=args.send)
    except Exception:
        parser.exit(1, "Reminder job failed; check the database and configuration.\n")
    print(json.dumps(stats))
    return int(bool(stats["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
