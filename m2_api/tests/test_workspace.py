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
                db.install(setup)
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


def test_proposals_reflect_the_shared_quarterly_catalog(workspace):
    client, connect = workspace
    assert sign_in(client).status_code == 200
    quarter = client.get("/api/resources/offers").json()["quarter"]
    with connect() as db:
        db.execute("""INSERT INTO m2_quarterly_offers(id,title,detail,kind,quarter)
                      VALUES ('demo','易衛您','測試折扣 10%%','customer',%s)""", (quarter,))
    response = client.post("/api/proposals/preview", json={
        "kind": "full_protection", "age": 30, "gender": "男", "medical_id": "veasy", "medical_level": "標準",
    })
    assert response.json()["sections"][0]["promo"]["detail"] == "測試折扣 10%"


def test_prospect_commission_uses_personal_threshold_and_preserves_saved_quotes(workspace):
    client, connect = workspace
    assert sign_in(client).status_code == 200
    payload = {"premiums": {"vprime": 1000, "crisis_20": 10000},
               "others": [{"name": "其他", "rate": 25, "premium": 2000}]}
    result = client.post("/api/commission", json=payload).json()
    assert result["total"] == 6250 and result["active"]
    assert sum(row["qsb"] for row in result["rows"]) == 1
    with connect() as db:
        db.execute("UPDATE m2_cases SET selling_products=%s,fyc=%s WHERE case_id='demo-1'",
                   (result["encoded"], result["total"]))
        db.execute("UPDATE m2_fyc SET amount=87999 WHERE owner='Tim' AND month='YTD'")
    assert client.post("/api/commission", json=payload).json()["total"] == 5750
    case = client.get("/api/cases/demo-1").json()
    assert case["fyc"] == 6250 and "危疾應援保" in case["product_summary"]
    assert client.post("/api/commission", json={"premiums": {"unknown": 1000}}).status_code == 422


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


def test_member_settings_and_leader_administration(workspace):
    client, _ = workspace
    assert sign_in(client).is_success
    for path in ("accounts", "health"):
        assert client.get("/api/admin/" + path).status_code == 403
    account = {"username": "Colleague", "role": "Member"}
    assert client.post("/api/admin/accounts", json=account).status_code == 403
    assert client.post("/api/profile/avatar", json={"image": "invalid"}).status_code == 422
    assert client.post("/api/profile/password", json={"current": "wrong", "password": "new-example"}).status_code == 403
    assert client.post("/api/profile/password", json={"current": "example-demo", "password": "new-example"}).is_success
    assert client.get("/api/session").json()["username"] == "Tim"
    assert sign_in(client, "Manager").is_success
    assert client.post("/api/admin/manage", json={"username": "Manager", "action": "disable"}).status_code == 403
    temp = client.post("/api/admin/accounts", json=account).json()["temporary"]
    assert client.post("/api/admin/accounts", json=account).status_code == 409
    assert sign_in(client, "Colleague", temp).json()["must_change"]
    assert client.get("/api/cases").status_code == 403
    assert client.post("/api/change-password", json={"password": "another-example"}).is_success
    assert sign_in(client, "Manager").is_success
    for action in ("reset", "disable", "enable"):
        response = client.post("/api/admin/manage", json={"username": "Colleague", "action": action})
        assert response.is_success
        if action == "disable":
            assert sign_in(client, "Colleague", previous).status_code == 401
        previous = response.json()["temporary"]
    assert "password_hash" not in client.get("/api/admin/accounts").text
    history = client.get("/api/admin/health").json()["log"]
    assert len(history) == 4 and previous not in str(history)
    assert sign_in(client, "Colleague", previous).json()["must_change"]


def test_sandbox_protects_shared_accounts(workspace, monkeypatch):
    client, _ = workspace
    monkeypatch.setenv("M2_STAGING_DATABASE_URL", "sandbox")
    monkeypatch.setenv("M2_DRIVE_SERVICE_ACCOUNT_JSON", "{}")
    assert sign_in(client, "Manager").is_success
    assert client.get("/api/profile").json()["protected"]
    assert not client.get("/api/admin/health").json()["drive"]
    assert client.post("/api/admin/manage", json={"username": "Tim", "action": "reset"}).status_code == 403
