"""Full FastAPI + PostgreSQL rehearsal, including the real CSV import."""
import os
from uuid import uuid4

import pytest

DSN = os.getenv("M2_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable M2_TEST_DATABASE_URL")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    import psycopg
    from psycopg.conninfo import make_conninfo
    from fastapi.testclient import TestClient
    from m2_api import db, demo, transfer
    from m2_api.app import app

    schema = "app_" + uuid4().hex
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            monkeypatch.setenv("M2_DATABASE_URL", make_conninfo(DSN, options=f"-csearch_path={schema}"))
            monkeypatch.delenv("M2_LOCAL_HTTP", raising=False)
            with psycopg.connect(db.dsn()) as setup:
                setup.execute(db.SCHEMA.read_text())
            demo.generate(tmp_path, "example-demo")
            transfer.apply(transfer.Snapshot(tmp_path))
            with TestClient(app, base_url="https://testserver", headers={"X-M2": "workspace"}) as client:
                yield client, db.connection
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def sign_in(client, name="Tim", password="example-demo"):
    return client.post("/api/login", json={"username": name, "password": password})


def test_session_and_personal_data(workspace):
    client, connect = workspace
    assert client.get("/api/overview").status_code == 401
    assert sign_in(client, "guest").status_code == 401
    login = sign_in(client, "tim")
    assert login.json() == {"username": "Tim", "role": "Member", "must_change": False}
    assert "HttpOnly" in login.headers["set-cookie"] and "Secure" in login.headers["set-cookie"]
    overview = client.get("/api/overview")
    assert overview.headers["cache-control"] == "private, no-store"
    stats = overview.json()
    assert stats["team"] == [] and stats["metrics"]["mdrt_progress"] == 353200
    assert stats["metrics"]["wk_score"] == 3 and stats["tips"][0]["subject"] == "陳先生"
    question = client.post("/api/coach", json={"question": "今日最應該做咩？"})
    assert "陳先生" in question.json()["answer"]
    cases = client.get("/api/cases").json()
    assert len(cases) == 6 and sum(row["name"] == "陳先生" for row in cases) == 2
    assert client.get("/api/cases/demo-7").status_code == 404
    assert client.post("/api/logout", headers={"X-M2": ""}).status_code == 403
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/session").status_code == 401
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM m2_sessions").fetchone()["n"] == 0


def test_manager_summary_not_private_records(workspace):
    client, _ = workspace
    assert sign_in(client, "Manager").status_code == 200
    result = client.get("/api/overview").json()
    assert len(result["team"]) == 3
    assert "陳先生" not in str(result) and "致電" not in str(result)
    assert client.get("/api/cases").json() == []
    assert client.get("/api/cases/demo-1").status_code == 404
    assert result["team"][0]["due"] == 3


def test_stale_tab_cannot_use_new_account(workspace):
    client, _ = workspace
    assert sign_in(client, "Tim").status_code == 200
    old_tab = {"X-M2-Viewer": "Tim"}
    assert client.get("/api/cases", headers=old_tab).status_code == 200
    assert sign_in(client, "Mia").status_code == 200
    assert client.get("/api/cases", headers=old_tab).status_code == 401
    assert client.post("/api/logout", headers=old_tab).status_code == 401
    assert client.get("/api/session").json()["username"] == "Mia"


def test_first_login_and_inactivity(workspace):
    client, connect = workspace
    with connect() as db:
        db.execute("UPDATE m2_users SET must_change=true WHERE username='Tim'")
    assert sign_in(client).json()["must_change"]
    assert client.get("/api/cases").status_code == 403
    assert client.post("/api/change-password", json={"password": "new-example"}).status_code == 200
    assert client.get("/api/cases").status_code == 200
    with connect() as db:
        db.execute("UPDATE m2_sessions SET last_seen=now()-interval '31 minutes'")
    assert client.get("/api/cases").status_code == 401
    assert sign_in(client).status_code == 401
    assert sign_in(client, password="new-example").status_code == 200
    with connect() as db:
        db.execute("UPDATE m2_users SET active=false WHERE username='Tim'")
    assert client.get("/api/overview").status_code == 401
