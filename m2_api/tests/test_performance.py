"""Scoreboards against a private, disposable PostgreSQL schema."""

import os
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest

DSN = os.getenv("M2_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable M2_TEST_DATABASE_URL")
URL = "/api/performance"


@pytest.fixture
def board(monkeypatch):
    import psycopg
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.conninfo import make_conninfo

    from m2_api import auth, db, performance
    from tt_core.passwords import hash_password

    schema = "perf_" + uuid4().hex
    monkeypatch.setenv("M2_DATABASE_URL", make_conninfo(DSN, options=f"-csearch_path={schema}"))
    monkeypatch.setattr(performance, "today_hk", lambda: date(2026, 12, 16))
    app = FastAPI(lifespan=db.lifespan)
    app.include_router(auth.router, prefix="/api")
    app.include_router(performance.router, prefix="/api")
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            with psycopg.connect(db.dsn()) as setup:
                setup.execute(db.SCHEMA.read_text())
                sql = Path(performance.__file__).with_suffix(".sql").read_text()
                setup.execute(sql)
                setup.execute(sql)
                setup.execute("""
                    INSERT INTO m2_users (username,role,active,recruit,password_hash)
                    SELECT *, %s FROM (VALUES ('Tim','Member',true,1),('Mia','Member',true,2),
                        ('Ken','Member',true,0),('ＫＫ','Member',true,1), ('Admin','Leader',true,99),
                        ('Former','Member',false,99), ('Guest','Guest',true,99)) AS users
                """, (hash_password("local-test"),))
                setup.execute("""
                    INSERT INTO m2_fyc VALUES
                        ('Tim','YTD',100),('Tim','MDRT_2027',400),('Tim','2026-01',10),
                        ('Tim','2027-01',10),('Tim','2026-12',80),
                        ('Mia','2026-03',45.25),('Mia','2027-03',45.25),('Mia','2026-04',30),
                        ('Ken','YTD',0),('Ken','2026-12',7),('Mia','2025-12',3000),
                        ('Former','YTD',500),('Admin','2026-12',600),('Guest','2026-01',99);
                    INSERT INTO m2_events (owner,id,act_date,points,note,outcome) SELECT *,
                        'hidden note','hidden outcome' FROM (VALUES
                        ('Tim','1',date '2026-12-16',8), ('Tim','old','2026-01-05',1),
                        ('Mia','1','2026-12-14',5), ('Mia','2','2026-12-15',0),
                        ('Mia','3','2026-12-16',0), ('Mia','4','2026-12-13',1),
                        ('Mia','5','2026-12-07',3), ('Mia','6','2026-12-06',8),
                        ('Ken','1','2026-12-16',5), ('Ken','2','2026-12-14',NULL),
                        ('Ken','3','2026-12-17',30), ('Ken','4','2025-12-31',40),
                        ('ＫＫ','1','2026-12-15',100), ('Guest','1','2026-12-16',50),
                        ('Admin','1','2026-12-16',70), ('Former','1','2026-12-16',80)
                    ) AS events;
                    INSERT INTO m2_cases (owner,case_id,customer_id,name,track,stage,status,next_action,next_date)
                    VALUES ('Mia','hidden id','hidden key','hidden name','做數','hidden stage','open',
                            '致電 hidden phone','2026-12-14'),
                           ('Mia','2','2','hidden','招募','見經理','open','hidden text','2026-12-16'),
                           ('Mia','3','3','hidden','招募','','open','','2026-12-17'),
                           ('Mia','4','4','hidden','招募','','done','','2026-12-10');
                """)
            with TestClient(app, base_url="https://testserver", headers={"X-M2": "workspace"}) as client:
                yield client, db.connection
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def login(client, username):
    assert client.post("/api/login", json={"username": username, "password": "local-test"}).status_code == 200


def test_member_scoreboard_and_permissions(board):
    client, _ = board
    assert client.get(URL).status_code == 401
    login(client, "Tim")
    response = client.get(URL)
    assert response.status_code == 200
    assert not any(x in response.text for x in ["hidden", "Admin", "Former", "Guest", "致電", "password"])
    data = response.json()
    assert data["coach"] is None and data["calculated"] is None and "report" not in data["previous"]
    assert data["team_sc"] == 175.25 and not data["manual"]
    assert data["recruit"] == 4 and data["year_score"] == 131
    members = {m["username"]: m for m in data["members"]}
    assert len(members) == 4 and "ＫＫ" in members
    assert members["Tim"]["mdrt"] == 400 and members["Tim"]["q1"] == 10
    assert members["Mia"]["q1"] == 45.25
    assert data["targets"]["challenge_year"] == 2027
    assert data["targets"]["q1_prize"] == 8800 and data["targets"]["mdrt_prize"] == 20000
    assert data["targets"]["recruit_min_policies"] == 2
    assert data["targets"]["recruit_bonus"][-1] == {"count": 6, "amount": 28000}
    assert data["targets"]["mdrt_prior"] == ["Tim"]
    assert members["Tim"]["mdrt_prior"] and not members["Mia"]["mdrt_prior"]
    assert members["Mia"]["monthly"] == {"2026-03": 45.25, "2026-04": 30}
    week = data["current"]
    assert (week["start"], week["end"]) == ("2026-12-14", "2026-12-16")
    assert [(r["username"], r["wk_count"], r["wk_score"], r["eligible"]) for r in week["rows"]] == [
        ("Tim", 1, 8, False), ("Ken", 1, 5, True), ("Mia", 3, 5, True)]
    assert week["pool"] == 100 and not week["sponsored"] and week["winners"] == ["Ken", "Mia"]
    prev = data["previous"]
    assert (prev["start"], prev["end"]) == ("2026-12-07", "2026-12-13")
    assert prev["rows"][0]["wk_score"] == 4 and prev["pool"] == 200 and prev["winners"] == ["Mia"]
    assert client.put(URL+"/team-sc", json={"year": 2026, "previous": None, "amount": 20}).status_code == 403
    assert client.put(URL+"/members", json=batch("recruit", "Tim", 1, 2)).status_code == 403
    assert client.put(URL+"/mdrt-prior", json={"usernames": ["Mia"]}).status_code == 403


def test_coach_redaction_and_sponsorship(board):
    client, connect = board
    login(client, "Admin")
    with connect() as db:
        db.execute("""INSERT INTO m2_events (owner,id,act_date,points,outcome) VALUES
                      ('Ken','5','2026-12-16',1,'hidden'), ('Ken','6','2026-12-16',1,'hidden')""")
    response = client.get(URL)
    assert "hidden" not in response.text
    data = response.json()
    assert data["current"]["pool"] == 100 and data["current"]["sponsored"]
    assert data["current"]["winners"] == ["Ken"]
    report = data["previous"]["report"]
    assert "❌ Tim" not in report and "ＫＫ" not in report and "Tim: 0分" in report and "Mia* (4分)" in report
    mia = data["coach"][0]
    assert mia["username"] == "Mia" and mia["open_count"] == 3 and mia["ytd"] == 75.25
    assert mia["due"] == [
        {"progress": "做數", "action": "致電", "date": "2026-12-14", "overdue": 2},
        {"progress": "招募｜見經理", "action": "其他跟進", "date": "2026-12-16", "overdue": 0},
    ]


def batch(field, name, previous, amount, **extra):
    return dict(year=2026, field=field, changes=[dict(username=name, previous=previous, amount=amount)], **extra)


def test_leader_edits_are_atomic_and_guarded(board):
    client, _ = board
    login(client, "Admin")
    sc = {"year": 2026, "previous": None, "amount": 0}
    assert client.put(URL+"/team-sc", json=sc).status_code == 200
    assert client.get(URL).json()["team_sc"] == 0
    assert client.put(URL+"/team-sc", json=sc).status_code == 409
    assert client.put(URL+"/team-sc", json={**sc, "previous": 0, "amount": None}).status_code == 200
    for invalid in [-1, 0.001, "NaN", "100000000000000"]:
        assert client.put(URL+"/team-sc", json={**sc, "amount": invalid}).status_code == 422
    path = URL+"/members"
    for invalid in [batch("recruit", "Tim", 1, 2.5), batch("mdrt", "Tim", 400, -1),
                    batch("monthly", "Tim", 80, 600, month="YTD"), batch("monthly", "Tim", 80, 20),
                    batch("mdrt", "Tim", 400, 900, month="2026-12")]:
        assert client.put(path, json=invalid).status_code == 422
    for name in ("Guest", "Former", "Admin"):
        assert client.put(path, json=batch("recruit", name, 99, 1)).status_code == 404
    edit = batch("mdrt", "Ken", 0, 100)
    edit["changes"].extend(batch("mdrt", "Tim", 399, 500)["changes"])
    assert client.put(path, json=edit).status_code == 409
    edit["changes"][1]["previous"] = 400
    assert client.put(path, json=edit).status_code == 200
    assert client.put(path, json=batch("recruit", "Tim", 1, 2)).status_code == 200
    assert client.put(path, json=batch("monthly", "Mia", 45.25, 55.25, month="2026-03")).status_code == 200
    data = client.get(URL).json()
    assert data["team_sc"] == data["calculated"] == 185.25 and data["recruit"] == 5
    assert {r["username"]: r["mdrt"] for r in data["members"]} == {"Tim": 500, "Ken": 100, "Mia": 0, "ＫＫ": 0}
    assert client.put(URL+"/mdrt-prior", json={"usernames": ["Mia", "Nobody"]}).status_code == 422
    assert client.put(URL+"/mdrt-prior", json={"usernames": ["Mia"]}).status_code == 200
    saved = client.get(URL).json()
    assert saved["targets"]["mdrt_prior"] == ["Mia"]
    assert {r["username"]: r["mdrt_prior"] for r in saved["members"]}["Mia"]


def test_week_crosses_year_and_empty_team(board, monkeypatch):
    from m2_api import performance

    client, connect = board
    login(client, "Admin")
    monkeypatch.setattr(performance, "today_hk", lambda: date(2026, 1, 1))
    data = client.get(URL).json()
    assert data["current"]["start"] == "2025-12-29" and data["current"]["rows"][0]["wk_score"] == 40
    assert data["year_score"] == 0
    with connect() as db:
        db.execute("UPDATE m2_users SET active=false WHERE role='Member'")
    data = client.get(URL).json()
    assert data["current"]["pool"] == 0 and data["current"]["winners"] == []
    assert data["members"] == data["current"]["rows"] == data["coach"] == []
