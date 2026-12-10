"""Proactive Telegram reminders from AI Tim.

* Daily (morning): 「今日要跟邊個」— open follow-ups due today or overdue.
* Sunday (evening): members under WEEKLY_MIN_ACTS activities this week.

Only the Bot API ``sendMessage`` / ``getUpdates`` / ``getMe`` calls are used, so
a dedicated reminder bot is recommended: if the token belongs to a bot that
already runs on a webhook elsewhere, ``getUpdates`` (used for linking) fails.

Chat links live in ``system_settings`` as ``tg_chat:<username>``; one-time link
codes as ``tg_code:<username>``.
"""

from __future__ import annotations

import datetime
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import pandas as pd

SETTING_TOKEN = "telegram_reminder_bot_token"
HK_TZ = datetime.timezone(datetime.timedelta(hours=8))


def hk_today() -> datetime.date:
    return datetime.datetime.now(HK_TZ).date()


# ── Settings helpers (system_settings sheet) ─────────────────────────────────
def _get(key: str, default: str = "") -> str:
    from tt_core.coach_tim import _settings_get

    return _settings_get(key, default)


def _set(key: str, value: str) -> bool:
    from tt_core.coach_tim import _settings_set

    return _settings_set(key, value)


def bot_token() -> str:
    env = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if env:
        return env
    try:
        import streamlit as st

        block = st.secrets.get("telegram", {})
        tok = str(block.get("bot_token", "") if hasattr(block, "get") else "").strip()
        if tok:
            return tok
    except Exception:
        pass
    return _get(SETTING_TOKEN, "")


def save_bot_token(token: str) -> bool:
    return _set(SETTING_TOKEN, str(token or "").strip())


def linked_chats() -> dict[str, str]:
    from tt_core.db import read_data

    df = read_data("system_settings")
    if df is None or df.empty or "key" not in df.columns:
        return {}
    out = {}
    for _, r in df.iterrows():
        k = str(r.get("key") or "")
        v = str(r.get("value") or "").strip()
        if k.startswith("tg_chat:") and v:
            out[k.split(":", 1)[1]] = v
    return out


def chat_for(username: str) -> str:
    return _get(f"tg_chat:{username}", "")


def unlink(username: str) -> bool:
    return _set(f"tg_chat:{username}", "")


# ── Bot API ──────────────────────────────────────────────────────────────────
class TelegramError(RuntimeError):
    pass


def api(method: str, token: str | None = None, **params) -> Any:
    tok = token or bot_token()
    if not tok:
        raise TelegramError("未設定 Telegram bot token")
    url = f"https://api.telegram.org/bot{tok}/{method}"
    data = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
    req = urllib.request.Request(url, data=data)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode("utf-8"))
        except Exception:
            raise TelegramError(f"HTTP {e.code}") from e
    if not payload.get("ok"):
        raise TelegramError(str(payload.get("description") or payload)[:200])
    return payload.get("result")


_BOT_NAMES: dict[str, str] = {}


def bot_username(token: str | None = None) -> str:
    tok = token or bot_token()
    if tok not in _BOT_NAMES:
        _BOT_NAMES[tok] = str((api("getMe", token=tok) or {}).get("username") or "")
    return _BOT_NAMES[tok]


def send(chat_id: str, text: str, token: str | None = None) -> None:
    api("sendMessage", token=token, chat_id=chat_id, text=text, disable_web_page_preview="true")


# ── Linking ──────────────────────────────────────────────────────────────────
def link_code(username: str) -> str:
    code = _get(f"tg_code:{username}", "")
    if not code:
        code = secrets.token_hex(4)
        _set(f"tg_code:{username}", code)
    return code


def link_url(username: str) -> str:
    return f"https://t.me/{bot_username()}?start={link_code(username)}"


def find_start_chat(updates: list[dict], code: str) -> str:
    """Chat id of the latest ``/start <code>`` message, or ''."""
    found = ""
    for u in updates or []:
        msg = u.get("message") or u.get("edited_message") or {}
        text = str(msg.get("text") or "").strip()
        if text.split()[:2] == ["/start", code]:
            found = str((msg.get("chat") or {}).get("id") or "")
    return found


def complete_link(username: str) -> tuple[bool, str]:
    code = link_code(username)
    try:
        updates = api("getUpdates", timeout=0, allowed_updates='["message"]') or []
    except TelegramError as e:
        if "webhook" in str(e).lower() or "conflict" in str(e).lower():
            return False, "呢個 bot 已經俾其他系統用緊（webhook）。請 Leader 開一個專用提醒 bot。"
        return False, f"Telegram 連線失敗：{e}"
    chat_id = find_start_chat(updates, code)
    if not chat_id:
        return False, "未收到你嘅 Start。請撳上面連結 → Telegram 入面撳「Start」，再返嚟撳一次。"
    _set(f"tg_chat:{username}", chat_id)
    _set(f"tg_code:{username}", "")
    try:
        send(chat_id, f"✅ {username}，AI Tim 提醒已連接！每朝會話你知今日要跟邊個。")
    except TelegramError:
        pass
    return True, "已連接 Telegram 提醒"


# ── Message builders (pure; easy to test) ───────────────────────────────────
def _fmt_date(v) -> str:
    try:
        return pd.Timestamp(v).strftime("%m/%d")
    except Exception:
        return ""


def daily_message(username: str, due: pd.DataFrame, today: datetime.date) -> str | None:
    if due is None or due.empty:
        return None
    lines = [f"🌅 {username}，早晨！今日要跟 {len(due)} 個："]
    for _, r in due.head(8).iterrows():
        nd = pd.Timestamp(r.get("next_date")) if str(r.get("next_date")) not in ("", "NaT", "nan") else None
        late = ""
        if nd is not None and nd.date() < today:
            late = f"（過期 {(today - nd.date()).days} 日）"
        action = str(r.get("next_action") or "").strip() or "跟進"
        lines.append(f"• {r.get('person') or '—'}：{action}{late}")
    if len(due) > 8:
        lines.append(f"…仲有 {len(due) - 8} 個，入 M+2 主頁睇晒。")
    lines.append("跟完記得喺 M+2 打卡 ✅")
    return "\n".join(lines)


def weekly_message(username: str, wk_count: int, minimum: int) -> str | None:
    if wk_count >= minimum:
        return None
    need = minimum - wk_count
    return (
        f"📅 {username}，今個禮拜得 {wk_count} 個活動，仲差 {need} 個先夠 {minimum} 個。\n"
        "今晚約定聽日嘅見面，下禮拜一開波就追返！有咩想傾可以直接問 AI Tim。"
    )


# ── Job runner (GitHub Actions cron / manual) ───────────────────────────────
def run(kind: str, *, today: datetime.date | None = None, dry_run: bool = False) -> dict[str, Any]:
    from tt_core.constants import WEEKLY_MIN_ACTS
    from tt_core.data import get_due_followups, get_weekly_data

    today = today or hk_today()
    chats = linked_chats()
    result: dict[str, Any] = {"kind": kind, "linked": len(chats), "sent": [], "skipped": [], "errors": []}
    if not chats:
        return result
    weekly = None
    if kind == "weekly":
        weekly, _, _ = get_weekly_data()
    for username, chat_id in chats.items():
        if kind == "daily":
            text = daily_message(username, get_due_followups(username, on_or_before=today), today)
        else:
            count = 0
            if weekly is not None and not weekly.empty:
                me = weekly[weekly["username"].astype(str) == username]
                count = int(me.iloc[0]["wk_count"]) if not me.empty else 0
            text = weekly_message(username, count, WEEKLY_MIN_ACTS)
        if not text:
            result["skipped"].append(username)
            continue
        if dry_run:
            result["sent"].append({"user": username, "text": text})
            continue
        try:
            send(chat_id, text)
            result["sent"].append({"user": username})
        except Exception as e:  # noqa: BLE001
            result["errors"].append({"user": username, "error": str(e)[:200]})
    return result
