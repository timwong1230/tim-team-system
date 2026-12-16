"""Exercise the real customer projections and queue, never real Sheets."""
import datetime as dt

import pandas as pd
import pytest

from tt_core import cache_store, customers, data, db, prospects, write_queue
from tt_core.constants import SHEET_SCHEMAS, TRACK_SALES


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(cache_store, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(cache_store, "META_PATH", tmp_path / "_meta.json")
    monkeypatch.setattr(db, "get_sheet", lambda _: None)
    cache_store.invalidate_memory()
    for sheet in ("activities", "followups", "users", "prospects"):
        seed(sheet, [])
    yield
    cache_store.invalidate_memory()


def seed(sheet, rows):
    cache_store.save_sheet(sheet, pd.DataFrame(rows).reindex(columns=SHEET_SCHEMAS[sheet], fill_value=""))


def checkin(**extra):
    payload = dict(person="陳先生", act_date="2026-12-16", act_type="見面 (1分)", track=TRACK_SALES,
                   stage="Fact finding", next_action="致電", next_date="2026-12-18",
                   factfind="私人筆記", recorded_at="2026-12-16 11:00:00", operation_id="event-a")
    return data.add_pipeline_checkin("Tim", **{**payload, **extra})


def reminder(rid, owner="Tim"):
    return dict(id=str(rid), username=owner, person="陳先生", track=TRACK_SALES, stage="3Q",
                next_action="約見", status="open", next_date="2026-12-16", updated_at="2026-12-15")


def test_namesakes_and_legacy_history():
    seed("followups", [reminder(1), reminder(2), reminder(3, "Amy")])
    a, b = customers.case_index("Tim").to_dict("records")
    assert a["customer_id"] != b["customer_id"] and a["case_id"] != b["case_id"]
    assert checkin(followup_id="1") == "queued"
    assert set(data.get_followups("Tim").query("status == 'open'").id) == {"2", "event-a"}
    assert data.get_followups("Amy").iloc[0].status == "open"
    assert len(customers.case_index("Tim")) == 2
    assert len(customers.history("Tim", a["customer_id"])["followups"]) == 2
    assert customers.history("Amy", a["customer_id"])["followups"] == []
    assert not customers.case_index(None).name.any()
    with pytest.raises(ValueError):
        checkin(followup_id="3")
    with pytest.raises(ValueError):
        checkin(followup_id="1")


def test_no_guess_and_no_private_feed():
    seed("followups", [reminder(1)])
    seed("activities", [dict(id="old", username="Tim", type="見面", date="2026-12-15",
                            note="私人筆記", timestamp="2026-12-15", points=1)])
    assert checkin() == "queued"
    assert checkin() == "queued"
    assert len(write_queue.pending()) == 2
    assert len(customers.case_index("Tim")) == 2
    assert all("私人筆記" not in str(x) for x in [data.get_all_act(), data._activities_to_plain_rows(
        db.read_data("activities"))])
    assert db.read_data("activities").iloc[-1].note == ""
    assert "私人筆記" in db.read_data("followups").iloc[-1].note


def test_legacy_link_explicit_and_scoped():
    seed("followups", [reminder(1), reminder(2), reminder(3, "Amy")])
    seed("prospects", [dict(id="p", username="Tim", list_type="sales", name="陳先生", fyc=4000)])
    p = customers.case_index("Tim").iloc[0]
    args = (p.customer_id, p.case_id)
    with pytest.raises(ValueError):
        customers.link_legacy("Tim", "followups", "3", *args)
    customers.link_legacy("Tim", "followups", "2", *args)
    selected = customers.find_case("Tim", *args)
    assert selected.followup_id == "2" and selected.fyc == 4000
    assert len(customers.case_index("Tim")) == 2
    with pytest.raises(ValueError):
        customers.link_legacy("Tim", "followups", "1", *args)
    with pytest.raises(ValueError):
        customers.find_case("Amy", *args)


def test_two_cases_one_customer_and_non_scoring_followup():
    prospects.add_sales_prospect("Tim", year=2026, quarter=4, name="陳先生", fyc=1500)
    first = customers.case_index("Tim").iloc[0]
    prospects.add_sales_prospect("Tim", year=2026, quarter=4, name="陳先生", customer_id=first.customer_id)
    assert checkin(customer_id=first.customer_id, case_id=first.case_id, act_type="",
                   outcome="未能聯絡") == "queued"
    assert data.get_all_act().empty
    assert checkin(customer_id=first.customer_id, case_id=first.case_id, followup_id="event-a",
                   status="won", act_type="簽單 (5分)", next_date=None, next_action="",
                   operation_id="event-b", recorded_at="2026-12-17 11:00:00") == "queued"
    rows = customers.case_index("Tim")
    assert len(rows) == 2 and rows.customer_id.nunique() == 1
    assert set(rows.status) == {"won", "open"}
    assert data.get_due_followups("Tim", on_or_before=dt.date(2026, 12, 30)).empty
    assert list(data.get_all_act().points) == ["5"]


def test_partial_failure_keeps_previous_reminder_and_retries_once(monkeypatch):
    seed("followups", [reminder(1)])
    enqueue = write_queue.enqueue
    with monkeypatch.context() as patch:
        patch.setattr(write_queue, "enqueue", lambda action, sheet, *args, **kw:
                      False if sheet == "followups" else enqueue(action, sheet, *args, **kw))
        assert checkin(followup_id="1") == "failed"
        assert data.get_followups().iloc[0].status == "open"
    assert checkin(followup_id="1") == "queued"
    assert len(data.get_all_act()) == 1
    assert len(write_queue.pending()) == 3


def test_backdated_non_scoring_result_and_owner_only_completion():
    seed("followups", [reminder(1), reminder(2, "Amy")])
    assert checkin(followup_id="1", act_date="2026-12-15", act_type="", outcome="改期") == "queued"
    case = customers.case_index("Tim").iloc[0]
    events = customers.history("Tim", case.customer_id)["followups"]
    assert events[-1]["act_date"] == "2026-12-15"
    assert events[-1]["outcome"] == "改期"
    assert data.get_all_act().empty
    for owner in ("Amy", None, ""):
        with pytest.raises(ValueError):
            data.mark_followup_done("event-a", username=owner)
    with pytest.raises(ValueError):
        customers.history(None, case.customer_id)
    with db.track_writes() as receipt:
        data.mark_followup_done("event-a", username="Tim")
    assert receipt.status == "queued"
    assert data.get_due_followups("Tim", on_or_before=dt.date(2026, 12, 30)).empty
    assert data.get_followups("Amy").iloc[0].status == "open"


def test_unconfirmed_insert_never_retires_previous_reminder(monkeypatch):
    seed("followups", [reminder(1)])
    calls = []
    def reject(action, *args, **kwargs):
        calls.append(action)
        return False
    monkeypatch.setattr(data, "run_query_gs", reject)
    assert checkin(followup_id="1", act_type="", outcome="改期") == "failed"
    assert calls == ["INSERT"]


def test_only_owner_can_update_or_delete_prospect():
    seed("prospects", [dict(id="p", username="Tim", list_type="sales", name="陳先生")])
    with pytest.raises(ValueError):
        prospects.update_prospect("p", {"coverage": "私人資料"}, username="Amy")
    with pytest.raises(ValueError):
        prospects.delete_prospect("p", username="Amy")
    assert not write_queue.pending()
    with db.track_writes() as receipt:
        prospects.update_prospect("p", {"coverage": "本人保障"}, username="Tim")
    assert receipt.status == "queued"
    assert customers.owned_row("Tim", "prospects", "p").coverage == "本人保障"
