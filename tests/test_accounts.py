"""Password hashing, legacy upgrade, forced change and Leader account admin."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tt_core import accounts, data, passwords  # noqa: E402

COLS = ["username", "password", "role", "team", "recruit", "avatar", "last_read", "must_change"]


class Users:
    """In-memory users sheet patched into accounts/data."""

    def __init__(self, rows):
        self.df = pd.DataFrame([dict(zip(COLS, r + [""] * (len(COLS) - len(r)))) for r in rows])
        self.inserts = []

    def read(self, name, **_):
        assert name == "users"
        return self.df.copy()

    def update(self, username, field, value):
        mask = self.df["username"] == username
        self.df.loc[mask, field] = value
        return True

    def insert(self, action, sheet, row, row_id=None):
        self.inserts.append(row)
        self.df = pd.concat([self.df, pd.DataFrame([row])], ignore_index=True)
        return True


@pytest.fixture
def users(monkeypatch):
    u = Users(
        [
            ["Tim", "1234", "Member"],
            ["Admin", passwords.hash_password("s3cret-pw", iterations=1000), "Leader"],
            ["KK", "1234.0", "Member"],
            ["Oscar", "oscar-own", "Member"],
            ["guest", "1234", "Guest"],
        ]
    )
    monkeypatch.setattr(accounts, "read_data", u.read)
    monkeypatch.setattr(accounts, "update_user_field", u.update)
    monkeypatch.setattr(accounts, "run_query_gs", u.insert)
    monkeypatch.setattr(data, "read_data", u.read)
    monkeypatch.setattr(data, "ensure_seed_users", lambda **_: True)
    return u


def test_hash_roundtrip_and_salted():
    h1 = passwords.hash_password("hello-123", iterations=1000)
    h2 = passwords.hash_password("hello-123", iterations=1000)
    assert h1 != h2 and passwords.is_hashed(h1)
    assert passwords.verify_password(h1, "hello-123")
    assert not passwords.verify_password(h1, "hello-124")
    assert not passwords.verify_password("", "")


def test_legacy_plaintext_and_float_cells():
    assert passwords.verify_password("1234", "1234")
    assert passwords.verify_password("1234.0", "1234")
    assert not passwords.verify_password("1234", "12345")
    assert passwords.is_default_plaintext("1234.0")
    assert not passwords.is_default_plaintext(passwords.hash_password("1234", iterations=1000))


def test_validate_new_password():
    assert passwords.validate_new_password("Tim", "abc", "abc")
    assert passwords.validate_new_password("Tim", "1234", "1234")
    assert passwords.validate_new_password("Tim", "tim", "tim")
    assert passwords.validate_new_password("Tim", "abcdef", "abcdeg")
    assert passwords.validate_new_password("Tim", "abcdef", "abcdef") is None


def test_login_upgrades_plaintext_and_flags_default(users):
    assert data.login("tim", "1234")
    row = users.df[users.df.username == "Tim"].iloc[0]
    assert passwords.is_hashed(row.password)
    assert passwords.verify_password(row.password, "1234")
    assert row.must_change == "1"
    assert accounts.needs_password_change("Tim", "Member")


def test_login_upgrades_own_password_without_forcing_change(users):
    assert data.login("Oscar", "oscar-own")
    row = users.df[users.df.username == "Oscar"].iloc[0]
    assert passwords.is_hashed(row.password)
    assert row.must_change == ""
    assert not accounts.needs_password_change("Oscar")


def test_login_with_hash(users):
    assert data.login("Admin", "s3cret-pw")
    assert not data.login("Admin", "admin123")


def test_seed_password_cannot_bypass_changed_password(users):
    accounts.change_password("Tim", "brand-new-pw")
    assert not data.login("Tim", "1234")
    assert data.login("Tim", "brand-new-pw")
    assert not accounts.needs_password_change("Tim")


def test_seed_fallback_still_works_when_account_missing(users):
    users.df = users.df[users.df.username != "Royce"]
    assert data.login("Royce", "1234")
    users.df = users.df[users.df.username != "Bella"]
    assert data.login("Bella", "1234")


def test_guest_is_exempt_and_not_hashed(users):
    assert data.login("guest", "1234")
    assert users.df[users.df.username == "guest"].iloc[0].password == "1234"
    assert not accounts.needs_password_change("guest", "Guest")


def test_float_cell_default_needs_change(users):
    assert accounts.needs_password_change("KK")


def test_admin_create_and_reset(users):
    ok, msg, temp = accounts.admin_create_account("Royce", "Member")
    assert ok and len(temp) == 8
    row = users.inserts[-1]
    assert passwords.verify_password(row["password"], temp) and row["must_change"] == "1"
    assert accounts.admin_create_account("royce", "Member")[0] is False  # taken (case-insensitive)
    assert accounts.admin_create_account("9lives", "Member")[0] is False
    assert accounts.admin_create_account("Wilson", "Member")[0] is False  # inactive name reserved

    temp2 = accounts.admin_reset_password("Oscar")
    row = users.df[users.df.username == "Oscar"].iloc[0]
    assert passwords.verify_password(row.password, temp2) and row.must_change == "1"


def test_list_accounts_status(users):
    st = {r["username"]: r["status"] for r in accounts.list_accounts()}
    assert "預設密碼" in st["Tim"]
    assert "已加密" in st["Admin"]
    assert "試用" in st["guest"]
    assert "舊式" in st["Oscar"]


def test_app_gates_on_password_change():
    import _app_src

    src = _app_src.app_source()
    gate = src.index("needs_password_change(")
    assert gate < src.index("menu_items = [")
    assert 'menu_items.append("👥 帳戶管理")' in src
    assert "page_accounts" in src
