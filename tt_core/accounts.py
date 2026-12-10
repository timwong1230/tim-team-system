"""Account management: password changes, forced first-login change, Leader admin."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from tt_core import passwords
from tt_core.constants import GUEST_ROLE, GUEST_USERNAMES, INACTIVE_MEMBERS
from tt_core.db import read_data, run_query_gs, update_user_field

ROLES = ("Member", "Leader", "Guest")
_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{1,19}$")


def _truthy(v) -> bool:
    return str(v or "").strip().lower() in {"1", "true", "yes", "y"}


def _is_guest(username: str, role: str = "") -> bool:
    return str(username or "").strip().lower() in {g.lower() for g in GUEST_USERNAMES} or (
        str(role or "").strip().lower() == GUEST_ROLE.lower()
    )


def _users() -> pd.DataFrame:
    df = read_data("users")
    if df is None or df.empty or "username" not in df.columns:
        return pd.DataFrame(columns=["username", "password", "role"])
    return df.drop_duplicates(subset=["username"], keep="first")


def user_row(username: str) -> dict[str, Any] | None:
    df = _users()
    if df.empty:
        return None
    hit = df[df["username"].astype(str).str.strip().str.lower() == str(username or "").strip().lower()]
    return None if hit.empty else hit.iloc[0].to_dict()


def needs_password_change(username: str, role: str = "") -> bool:
    """True for starter/temporary passwords. The shared trial guest is exempt."""
    if _is_guest(username, role):
        return False
    row = user_row(username)
    if not row:
        return False
    return _truthy(row.get("must_change")) or passwords.is_default_plaintext(row.get("password"))


def upgrade_after_login(username: str, stored, given: str) -> None:
    """Replace a legacy plaintext cell with a hash once the user proves the password."""
    if passwords.is_hashed(stored):
        return
    was_default = passwords.is_default_plaintext(stored) and not _is_guest(username)
    if _is_guest(username):
        return
    update_user_field(username, "password", passwords.hash_password(given))
    if was_default:
        update_user_field(username, "must_change", "1")


def change_password(username: str, new_password: str) -> bool:
    ok = update_user_field(username, "password", passwords.hash_password(new_password))
    update_user_field(username, "must_change", "")
    return bool(ok)


def admin_reset_password(username: str) -> str:
    temp = passwords.temp_password()
    update_user_field(username, "password", passwords.hash_password(temp))
    update_user_field(username, "must_change", "1")
    return temp


def validate_new_username(username: str) -> str | None:
    name = str(username or "").strip()
    if not _USERNAME_RE.match(name):
        return "登入名要用英文字母開頭，2–20 個英文／數字（可用 _ . -）"
    taken = {str(u).strip().lower() for u in _users()["username"].tolist()}
    taken |= {u.lower() for u in INACTIVE_MEMBERS}
    if name.lower() in taken:
        return f"「{name}」已經有人用"
    return None


def admin_create_account(username: str, role: str = "Member") -> tuple[bool, str, str]:
    """Returns (ok, message, temp_password)."""
    name = str(username or "").strip()
    err = validate_new_username(name)
    if err:
        return False, err, ""
    if role not in ROLES:
        return False, "角色無效", ""
    temp = passwords.temp_password()
    row = {
        "username": name,
        "password": passwords.hash_password(temp),
        "role": role,
        "team": "Tim Team",
        "recruit": 0,
        "avatar": f"https://ui-avatars.com/api/?name={name}&background=d4af37&color=fff&size=128",
        "last_read": "",
        "must_change": "" if role == GUEST_ROLE else "1",
    }
    ok = run_query_gs("INSERT", "users", row)
    msg = f"已開戶：{name}" if ok else f"已開戶：{name}（雲端未同步，已排隊補寫）"
    return True, msg, temp


def list_accounts() -> list[dict[str, Any]]:
    out = []
    inactive = {u.lower() for u in INACTIVE_MEMBERS}
    for _, r in _users().iterrows():
        name = str(r.get("username") or "").strip()
        if not name:
            continue
        pw = r.get("password")
        if _is_guest(name, r.get("role")):
            status = "試用帳戶（共用密碼）"
        elif passwords.is_default_plaintext(pw):
            status = "⚠️ 預設密碼，下次登入要改"
        elif _truthy(r.get("must_change")):
            status = "臨時密碼，下次登入要改"
        elif passwords.is_hashed(pw):
            status = "✅ 已加密"
        else:
            status = "舊式密碼（下次登入自動加密）"
        out.append(
            {
                "username": name,
                "role": str(r.get("role") or ""),
                "status": status,
                "inactive": name.lower() in inactive,
            }
        )
    return out
