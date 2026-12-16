"""Personal prospect lists and scored activity history, in disposable PostgreSQL schemas."""

from m2_api.tests.test_cases import (
    create, event, new_case, operation, pytestmark, workspace,
)
from tt_core.constants import TEMPLATE_FACTFIND


def test_prospect_fields_and_partial_edits(workspace):
    client, _ = workspace
    template = client.get("/factfind-template").json()["template"]
    assert template == TEMPLATE_FACTFIND
    fields = dict(year=2027, quarter=1, recruit_category="Organic")
    path = create(client, track="招募", stage="見經理", factfind=template, **fields)
    summary = client.get("/cases").json()[0]
    assert fields.items() <= summary.items() and "factfind" not in summary
    patch = operation(version=1, quarter=3, recruit_category="IRP")
    assert client.patch(path, json=patch).status_code == 200
    assert client.patch(path, json=patch).status_code == 200
    assert client.patch(path, json=patch | {"quarter": 4}).status_code == 409
    row = client.get(path).json()
    assert (row["version"], row["year"], row["quarter"], row["recruit_category"]) == (2, 2027, 3, "IRP")
    clear = operation(version=2, year=None, quarter=None, recruit_category="")
    assert client.patch(path, json=clear).status_code == 200
    row = client.get(path).json()
    assert row["year"] is row["quarter"] is None and row["recruit_category"] == ""
    assert row["factfind"] == template


def test_prospect_validation_and_sales_edits(workspace):
    client, _ = workspace
    path = create(client, year=2026, quarter=2)
    for invalid in [
        {"quarter": 0}, {"quarter": 5}, {"quarter": True}, {"year": "2027"}, {"year": 0},
        {"year": 10000}, {"recruit_category": "MCV"}, {"recruit_category": "其他"},
    ]:
        assert client.post("/cases", json=new_case(**invalid)).status_code == 422
        assert client.patch(path, json=operation(version=1, **invalid)).status_code == 422
    assert client.patch(path, json=operation(version=1, fyc=456)).status_code == 200
    row, = client.get("/cases").json()
    assert (row["year"], row["quarter"], row["fyc"]) == (2026, 2, 456)


def test_checkins_by_activity_period_include_unlinked_and_exclude_other_owners(workspace):
    client, connect = workspace
    path = create(client, year=2027, quarter=4)
    assert client.post(path + "/events", json=event()).status_code == 200
    assert client.post(path + "/events", json=event(version=2, outcome="改期")).status_code == 200
    with connect() as db:
        db.execute("""INSERT INTO m2_cases (owner, case_id, customer_id, name, track)
                      VALUES ('Amy', %s, 'other', '別人', '做數')""", (path.split("/")[-1],))
        db.execute("""INSERT INTO m2_events (owner,id,act_date,outcome,points,note) VALUES
                      ('Tim','past','2024-12-31','簽單',5,'舊紀錄'),
                      ('Tim','q1','2025-03-31','見面',1,'未連結'),
                      ('Tim','q2','2025-04-01','其他',0,'零分'),
                      ('Amy','q1','2025-03-31','簽單',5,'別人'),
                      ('Amy','private','2023-03-31','簽單',5,'別人')""")
    all_rows = client.get("/checkins?owner=Amy").json()
    assert all_rows["years"] == [2025, 2024]
    assert (all_rows["total"], all_rows["points"]) == (4, 7)
    assert [r["note"] for r in all_rows["items"]] == ["零分", "未連結", "私人筆記", "舊紀錄"]
    period = client.get("/checkins?year=2025&quarter=1").json()
    assert (period["total"], period["points"]) == (2, 2)
    legacy, linked = period["items"]
    assert legacy["case_id"] is legacy["name"] is None
    assert linked["name"] == "陳生" and linked["case_id"] == path.split("/")[-1]
    assert client.get("/checkins?year=2027").json()["items"] == []
    for query in ("quarter=5", "year=0", "offset=-1"):
        assert client.get("/checkins?" + query).status_code == 422


def test_history_pagination_preserves_totals(workspace):
    client, connect = workspace
    with connect() as db:
        db.execute("""INSERT INTO m2_events (owner,id,act_date,outcome,points)
                      SELECT 'Tim', i::text, '2025-01-01', '見面', 1 FROM generate_series(1,21) AS i""")
    first = client.get("/checkins").json()
    last = client.get("/checkins?offset=20").json()
    assert first["points"] == last["points"] == 21
    assert len(first["items"]) == 20 and len(last["items"]) == 1
    assert len({r["id"] for r in first["items"] + last["items"]}) == 21
