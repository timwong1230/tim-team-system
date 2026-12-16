"""PostgreSQL integration tests for the private customer routes."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

DSN = os.getenv("M2_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Requires M2_TEST_DATABASE_URL")


@pytest.fixture
def workspace(monkeypatch):
    import psycopg
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    from m2_api import cases

    schema = "test_cases_" + uuid4().hex

    def connect():
        return psycopg.connect(DSN, options=f"-csearch_path={schema}", row_factory=dict_row)

    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            with connect() as db:
                db.execute((Path(__file__).parents[1] / "schema.sql").read_text())
                db.execute("""INSERT INTO m2_users (username, password_hash, role)
                              VALUES ('Amy', 'pbkdf2_sha256$test', 'Member'),
                                     ('Tim', 'pbkdf2_sha256$test', 'Leader')""")
            monkeypatch.setattr(cases, "connection", connect)
            app = FastAPI()
            app.include_router(cases.router)
            app.dependency_overrides[cases.current_user] = lambda: {"username": "Tim", "role": "Leader"}
            with TestClient(app) as client:
                yield client, connect
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def operation(**fields):
    return {"operation_id": str(uuid4()), **fields}


def new_case(**fields):
    return operation(name="陳生", track="做數", stage="3Q", fyc=123.45, next_action="", next_date=None) | fields


def event(**fields):
    return operation(version=1, stage="Fact finding", outcome="見面 (1分)", act_date="2025-02-02",
                     next_action="約見", next_date="2025-02-03", note="私人筆記") | fields


def create(client, **fields):
    response = client.post("/cases", json=new_case(**fields))
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"case_id"}
    return "/cases/" + response.json()["case_id"]


def test_create_patch_retry_and_summary(workspace):
    client, connect = workspace
    body = new_case(factfind="背景", coverage="保障", selling_products="產品",
                    proposal_url="https://example.com/plan", next_action="電話", next_date="2025-01-30")
    path = create(client, **body)
    before = client.get(path).json()
    assert before["events"] == [] and before["version"] == 1 and before["owner"] == "Tim"
    assert before["fyc"] == 123.45
    assert client.get("/cases").json() == [{
        key: before[key] for key in ("case_id", "customer_id", "name", "track", "stage", "status",
                                     "fyc", "next_action", "next_date", "updated_at", "version")
    }]
    patch = operation(version=1, fyc=0, factfind="新背景", proposal_url="")
    receipt = {"case_id": before["case_id"]}
    assert client.patch(path, json=patch).json() == receipt
    assert client.patch(path, json=patch).json() == receipt
    assert client.post("/cases", json=body).json() == receipt
    assert client.patch(path, json=patch | {"coverage": ""}).status_code == 409
    assert client.patch(path, json=operation(version=1, factfind="舊背景")).status_code == 409
    assert client.post("/cases", json=body | {"name": "其他人"}).status_code == 409
    after = client.get(path).json()
    assert after == before | {"version": 2, "fyc": 0, "factfind": "新背景", "proposal_url": "",
                              "updated_at": after["updated_at"]}
    assert after["updated_at"] != before["updated_at"]
    with connect() as db:
        assert db.execute("SELECT count(*) FROM m2_operations").fetchone()["count"] == 2


def test_owner_scope_and_cross_case_timeline(workspace):
    client, connect = workspace
    path = create(client)
    first = client.get(path).json()
    sibling = create(client, customer_id=first["customer_id"])
    namesake = create(client)
    assert client.get(namesake).json()["customer_id"] != first["customer_id"]
    assert client.post(sibling + "/events", json=event(act_date="2025-02-03")).status_code == 200
    assert client.post(path + "/events", json=event()).status_code == 200
    assert client.post(namesake + "/events", json=event(note="同名")).status_code == 200
    with connect() as db:
        # Legacy IDs may collide across owners. Even a leader must not see another owner's details.
        db.execute("""INSERT INTO m2_cases (owner, case_id, customer_id, name, track)
                      VALUES ('Amy', %s, %s, '別人', '做數'), ('Amy','legacy','other','別人','做數')""",
                   (first["case_id"], first["customer_id"]))
        db.execute("""INSERT INTO m2_events (owner, id, case_id, act_date, outcome, note)
                      VALUES ('Amy','e',%s,'2025-02-01','改期','別人')""", (first["case_id"],))
    assert len(client.get("/cases").json()) == 3
    timeline = client.get(path).json()["events"]
    assert timeline == client.get(sibling).json()["events"]
    assert [r["case_id"] for r in timeline] == [sibling.split("/")[-1], first["case_id"]]
    assert all(r["note"] == "私人筆記" for r in timeline)
    assert client.get("/cases/legacy").status_code == 404
    assert client.patch("/cases/legacy", json=operation(version=1, fyc=0)).status_code == 404
    assert client.post("/cases/legacy/events", json=event()).status_code == 404
    assert client.post("/cases", json=new_case(customer_id="other")).status_code == 404


@pytest.mark.parametrize(("track", "stage", "scored"), [
    ("做數", "Closing", [("見面 (1分)", 1), ("傾保險 (2分)", 2), ("簽單 (5分)", 5)]),
    ("招募", "出 Code", [("傾招募 (2分)", 2), ("新人報考試 (3分)", 3), ("新人出code (8分)", 8)]),
])
def test_scoring_closure_and_reopening(workspace, track, stage, scored):
    client, _ = workspace
    path = create(client, track=track, stage=stage)
    unscored = ["已發送資料", "未能聯絡", "已約下次見面", "改期", "暫停跟進", "完成提醒"]
    for version, (outcome, points) in enumerate(scored + [(item, None) for item in unscored], 1):
        status = {scored[-1][0]: "won", "暫停跟進": "paused", "完成提醒": "done"}.get(outcome, "open")
        submitted = event(version=version, stage=stage, outcome=outcome)
        assert client.post(path + "/events", json=submitted).json() == {"case_id": path.split("/")[-1]}
        row = client.get(path).json()
        assert row["status"] == status and row["version"] == version + 1
        assert len(row["events"]) == version
        latest = row["events"][0]
        assert latest["outcome"] == outcome and latest["points"] == points
        assert row["next_action"] == latest["next_action"] == ("約見" if status == "open" else "")
        assert row["next_date"] == latest["next_date"] == ("2025-02-03" if status == "open" else None)


def test_concurrent_receipts_and_versions(workspace):
    client, connect = workspace
    body, checkin = new_case(), event()
    with ThreadPoolExecutor(max_workers=4) as pool:
        paths = list(pool.map(lambda _: create(client, **body), range(4)))
        assert len(set(paths)) == 1
        path = paths[0]

        def post(data):
            return client.post(path + "/events", json=data).status_code

        assert list(pool.map(post, [checkin] * 4)) == [200] * 4
        assert sorted(pool.map(post, [event(version=2), event(version=2)])) == [200, 409]
    assert post(checkin) == 200
    assert post(checkin | {"note": "改動"}) == 409
    assert client.post(create(client) + "/events", json=checkin).status_code == 409
    assert client.get(path).json()["version"] == 3
    with connect() as db:
        assert db.execute("SELECT count(*) FROM m2_events").fetchone()["count"] == 2
        assert db.execute("SELECT count(*) FROM m2_operations").fetchone()["count"] == 4


def test_event_insert_failure_rolls_back_receipt_and_case(workspace):
    import psycopg

    client, connect = workspace
    path = create(client)
    before = client.get(path).json()
    with connect() as db:
        db.execute("ALTER TABLE m2_events ADD CONSTRAINT reject_note CHECK (note = '')")
    data = event()
    with pytest.raises(psycopg.errors.CheckViolation):
        client.post(path + "/events", json=data)
    assert client.get(path).json() == before
    with connect() as db:
        assert db.execute("SELECT count(*) FROM m2_operations").fetchone()["count"] == 1
        db.execute("ALTER TABLE m2_events DROP CONSTRAINT reject_note")
    assert client.post(path + "/events", json=data).status_code == 200


def test_validation_and_hk_date_boundary(workspace, monkeypatch):
    from m2_api import cases

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2025, 2, 1, 16, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(cases, "datetime", Clock)
    client, _ = workspace
    for invalid in [
        {"name": "   "}, {"track": "其他"}, {"stage": "見經理"}, {"operation_id": "no"},
        {"owner": "Amy"}, {"next_action": "未安排"}, {"fyc": -1}, {"fyc": 10**14},
        {"fyc": 0.123}, {"fyc": True}, {"fyc": "100"}, {"proposal_url": "http://example.com"},
    ]:
        assert client.post("/cases", json=new_case(**invalid)).status_code == 422
    missing_version = client.patch("/cases/example", json=operation(factfind="私人資料"))
    assert missing_version.status_code == 422
    assert "版本" in missing_version.json()["detail"] and "私人資料" not in missing_version.text
    path = create(client)
    for invalid in [
        {}, {"owner": "Amy"}, {"version": True, "fyc": 1}, {"coverage": None},
        {"proposal_url": "https://"}, {"proposal_url": "https://bad url"},
        {"proposal_url": "https://example.com:99999"}, {"proposal_url": "https://user@example.com"},
        {"factfind": "a\x00b"},
    ]:
        assert client.patch(path, json=operation(version=1) | invalid).status_code == 422
    for invalid in [
        {"stage": "出 Code"}, {"outcome": "傾招募 (2分)"}, {"outcome": "見面"},
        {"points": 8}, {"status": "won"}, {"next_action": " "}, {"next_date": None},
        {"act_date": "2025-02-03"}, {"act_date": "2025-02-29"}, {"next_date": "2025-02-01"},
        {"act_date": "2025-02-02T00:00:00"}, {"act_date": 0}, {"next_date": "20250203"},
    ]:
        assert client.post(path + "/events", json=event(**invalid)).status_code == 422
    assert client.post(path + "/events", json=event(next_date="2025-02-02")).status_code == 200
