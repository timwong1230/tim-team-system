"""Isolated Postgres only. Never contact Telegram, Streamlit or Sheets."""

import json
import os
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

DSN = os.getenv("M2_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable M2_TEST_DATABASE_URL")
SUNDAY = date(2026, 12, 13)
API = "/api/reminders"


@pytest.fixture
def workspace(monkeypatch):
    import psycopg
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.conninfo import make_conninfo
    from m2_api import auth, db, reminders
    from tt_core.passwords import hash_password

    def unexpected(*args, **kwargs):
        pytest.fail("unexpected external call or legacy lookup")

    monkeypatch.setattr(reminders.telegram, "api", unexpected)
    monkeypatch.setattr(reminders.telegram, "bot_token", unexpected)
    monkeypatch.setattr(reminders.telegram, "hk_today", lambda: SUNDAY)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "ignored-legacy")
    for key in ("M2_STAGING_DATABASE_URL", "M2_LOCAL_HTTP", "M2_TELEGRAM_BOT_TOKEN"):
        monkeypatch.delenv(key, raising=False)

    schema = "reminders_" + uuid4().hex
    monkeypatch.setenv("M2_DATABASE_URL", make_conninfo(DSN, options=f"-csearch_path={schema}"))
    app = FastAPI(lifespan=db.lifespan)
    app.include_router(auth.router, prefix="/api")
    app.include_router(reminders.router, prefix="/api")
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            with psycopg.connect(db.dsn()) as setup:
                setup.execute(db.SCHEMA.read_text())
                sql = Path(reminders.__file__).with_suffix(".sql").read_text()
                setup.execute(sql)
                setup.execute(sql)
                setup.execute("""
                    INSERT INTO m2_users (username,role,password_hash)
                    SELECT name,role,%s FROM (VALUES ('One','Member'),('Two','Member'),
                        ('ＫＫ','Member'),('Boss','Leader'),('Guest','Guest'),
                        ('Reset','Member'),('Inactive','Member')) AS accounts(name,role)
                """, (hash_password("test-login"),))
                setup.execute("UPDATE m2_users SET active=false WHERE username='Inactive'")
                setup.execute("UPDATE m2_users SET must_change=true WHERE username='Reset'")
                setup.execute("""
                    INSERT INTO m2_cases (owner,case_id,customer_id,name,track,status,next_date)
                    SELECT owner,id,id,'private-name','做數',status,%s::date+delta FROM (VALUES
                        ('One','a','open',-1),('One','b','open',0),('One','c','paused',0),
                        ('One','d','open',1),('Two','a','open',-2),('ＫＫ','a','open',0)
                    ) AS cases(owner,id,status,delta)
                """, (SUNDAY,))
                setup.execute("""
                    INSERT INTO m2_events (owner,id,outcome,points,act_date)
                    SELECT owner,id,'private-note',points,%s::date+delta FROM (VALUES
                        ('One','a',5,-6),('One','b',1,-7),('One','c',NULL,0),('One','d',3,1),
                        ('Two','a',1,-6),('Two','b',1,-1),('Two','c',1,0)
                    ) AS events(owner,id,points,delta)
                """, (SUNDAY,))
            with TestClient(app, base_url="https://testserver") as client:
                yield client, db.connection, reminders
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def login(client, name="One"):
    assert client.post("/api/login", json={"username": name, "password": "test-login"}).is_success


def test_preview_is_personal_and_local(workspace):
    client, _, reminders = workspace
    assert client.get(API).status_code == 401
    assert client.post(API + "/link").status_code == 401
    login(client, "Reset")
    assert client.get(API).status_code == 403
    login(client)
    first = client.get(API + "?username=Two").json()
    assert first["today"] == SUNDAY.isoformat()
    assert not first["enabled"] and not first["linked"]
    assert "2 個案（其中 1 個已逾期）" in first["daily"]
    assert first["weekly"] == reminders.telegram.weekly_message("One", 1, 3)
    assert "private" not in str(first)
    assert client.post(API + "/link").status_code == 403
    login(client, "Two")
    assert client.get(API).json()["weekly"] is None
    for name in ("Boss", "ＫＫ"):
        login(client, name)
        row = client.get(API).json()
        assert row["weekly"] is None and not row["participates"]
        assert bool(row["daily"]) == (name == "ＫＫ")


def test_staging_blocks_external_even_with_token(workspace, monkeypatch):
    client, _, reminders = workspace
    monkeypatch.setenv("M2_STAGING_DATABASE_URL", "test")
    monkeypatch.setenv("M2_TELEGRAM_BOT_TOKEN", "must-not-use")
    login(client)
    preview = client.get(API).json()
    assert not preview["enabled"] and preview["daily"]
    for action in ("link", "confirm", "unlink"):
        assert client.post(f"{API}/{action}").status_code == 403
    with pytest.raises(SystemExit):
        reminders.main(["daily", "--send"])
    with pytest.raises(RuntimeError):
        reminders.run("weekly", send=True)


def test_private_one_time_link_and_revoke(workspace, monkeypatch):
    client, connect, reminders = workspace
    monkeypatch.setenv("M2_TELEGRAM_BOT_TOKEN", "test-only")
    updates = []

    def provider(method, token, **params):
        assert token == "test-only"
        if method == "getMe":
            return {"username": "example_bot"}
        assert method == "getUpdates"
        return updates

    def start(code, kind="private", chat=123456):
        return {"message": {"text": f"/start {code}", "chat": {"type": kind, "id": chat},
                            "from": {"id": 123456}}}

    def link():
        url = client.post(API + "/link").json()["url"]
        assert url.startswith("https://t.me/example_bot?start=")
        return url.split("=")[1]

    monkeypatch.setattr(reminders.telegram, "api", provider)
    login(client)
    old, code = link(), link()
    with connect() as db:
        assert db.execute("SELECT code_hash FROM m2_telegram_pending").fetchone()["code_hash"] != code
    updates.extend([start(old), start(code, "group"), start(code, chat=987654)])
    assert client.post(API + "/confirm").status_code == 409
    updates.append(start(code))
    assert client.post(API + "/confirm").json() == {"linked": True}
    assert client.post(API + "/confirm").status_code == 409
    assert client.post(API + "/link").status_code == 409
    login(client, "Two")
    assert not client.get(API).json()["linked"]
    updates.append(start(link()))
    assert client.post(API + "/confirm").status_code == 409  # chat already taken
    with connect() as db:
        db.execute("UPDATE m2_telegram_pending SET expires_at=now()")
    assert client.post(API + "/confirm").status_code == 409
    assert client.post(API + "/unlink", json={"username": "One"}).is_success
    login(client)
    preview = client.get(API)
    assert preview.json()["linked"] and "123456" not in preview.text and code not in preview.text
    assert client.post(API + "/unlink").json() == {"linked": False}
    assert not client.get(API).json()["linked"]


def test_cli_dry_run_eligibility_and_duplicate_claim(workspace, monkeypatch, capsys):
    client, connect, reminders = workspace
    with connect() as db:
        db.execute("""
            INSERT INTO m2_telegram_links SELECT username,row_number() OVER (ORDER BY username)
            FROM m2_users
        """)
    assert reminders.main(["daily"]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] and dry["sent"] == 0 and dry["eligible"] == 3
    assert reminders.run("weekly")["eligible"] == 1
    with connect() as db:
        assert not db.execute("SELECT 1 FROM m2_telegram_attempts").fetchone()
    with pytest.raises(SystemExit):
        reminders.main(["daily", "--send"])
    monkeypatch.setenv("M2_TELEGRAM_BOT_TOKEN", "test-only")
    messages = []

    def provider(method, token, **params):
        assert method == "sendMessage" and token == "test-only"
        messages.append(params["text"])
        if len(messages) == 1:
            # Even while the first call is in flight its claim is visible.
            assert reminders.run("weekly", send=True)["duplicate"] == 1

    monkeypatch.setattr(reminders.telegram, "api", provider)
    login(client)
    preview = client.get(API).json()
    assert reminders.main(["weekly", "--send"]) == 0
    assert messages == [preview["weekly"]]
    assert reminders.run("daily", send=True)["sent"] == 3
    assert preview["daily"] in messages and "private" not in str(messages)
    assert reminders.run("daily", send=True)["duplicate"] == 3
    monkeypatch.setattr(reminders.telegram, "hk_today", lambda: SUNDAY + timedelta(days=1))
    assert reminders.run("weekly", send=True)["sent"] == 0
    assert reminders.run("daily", send=True)["sent"] == 3
    assert len(messages) == 7


def test_unknown_delivery_is_not_retried_or_logged(workspace, monkeypatch, capsys, caplog):
    client, connect, reminders = workspace
    monkeypatch.setenv("M2_TELEGRAM_BOT_TOKEN", "test-only")

    def failed(*args, **kwargs):
        raise RuntimeError("test-only 123456789")

    monkeypatch.setattr(reminders.telegram, "api", failed)
    login(client)
    result = client.post(API + "/link")
    assert result.status_code == 502
    with connect() as db:
        db.execute("INSERT INTO m2_telegram_links VALUES ('One',123456789)")
    assert reminders.main(["daily", "--send"]) == 1
    assert reminders.run("daily", send=True)["duplicate"] == 1
    output = result.text + caplog.text + "".join(capsys.readouterr())
    for private in ("test-only", "123456789", "One"):
        assert private not in output
