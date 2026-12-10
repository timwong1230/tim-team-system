"""Morning Daily_Sales check: compare the sheet with the system and alert."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_ROOT = Path(__file__).resolve().parents[1]
_POLAR = _ROOT / "polar-order"
if str(_POLAR) not in sys.path:
    sys.path.insert(0, str(_POLAR))

HK = ZoneInfo("Asia/Hong_Kong")
PIN = "polar2026"
BIZ = date(2026, 12, 9)


def _fresh(tmp: str):
    os.environ["POLAR_DATA_DIR"] = tmp
    os.environ["POLAR_STAFF_PIN"] = PIN

    import importlib

    import app.paths as paths
    import app.db as db
    import app.sheet_check as sheet_check
    import app.main as main

    importlib.reload(paths)
    importlib.reload(db)
    importlib.reload(sheet_check)
    importlib.reload(main)
    db.init_db()
    return sheet_check, main


def _row(**over):
    row = {
        "business_date": BIZ.isoformat(),
        "Cash": 500.0, "Visa": 0, "Master": 0, "AE": 0, "Alipay": 0,
        "UnionPay": 0, "WeChat pay": 0, "Deposit": 0, "Claim": 0,
        "Daily Sales": 500.0, "Cash Tilt": 0, "Monthly Total": 500.0,
        "synced_at": "2026-12-09T18:00:00Z",
    }
    row.update(over)
    return row


def test_day_to_check_and_due_window():
    sc, _ = _fresh(tempfile.mkdtemp(prefix="polar-sc-"))
    assert sc.day_to_check(datetime(2026, 12, 10, 6, 0, tzinfo=HK)) == BIZ
    assert sc.day_to_check(datetime(2026, 12, 10, 13, 59, tzinfo=HK)) == BIZ
    assert not sc.sheet_check_due(datetime(2026, 12, 10, 5, 59, tzinfo=HK))
    assert sc.sheet_check_due(datetime(2026, 12, 10, 6, 0, tzinfo=HK))
    assert not sc.sheet_check_due(datetime(2026, 12, 10, 15, 0, tzinfo=HK))


def test_statuses_and_alert_once(monkeypatch):
    sc, _ = _fresh(tempfile.mkdtemp(prefix="polar-sc-"))
    sent = []
    monkeypatch.setattr(sc, "send_alert", lambda s, b: (sent.append((s, b)), (True, None))[1])
    monkeypatch.setattr(sc, "expected_daily_sales_row", lambda biz: (_row(), 3))

    monkeypatch.setattr(sc, "read_daily_sales_row", lambda biz: {**_row(Cash="500"), "sheet_row": 12})
    assert sc.run_sheet_check(BIZ)["status"] == "ok"
    assert sent == []

    monkeypatch.setattr(
        sc, "read_daily_sales_row", lambda biz: {**_row(Cash=300, **{"Daily Sales": 300}), "sheet_row": 12}
    )
    res = sc.run_sheet_check(BIZ)
    assert res["status"] == "mismatch"
    assert {d["field"] for d in res["diffs"]} == {"Cash", "Daily Sales"}
    assert len(sent) == 1 and "does not match" in sent[0][0]
    assert "Cash: sheet $300, system $500" in sent[0][1]
    assert not sc.sheet_check_due(datetime(2026, 12, 10, 9, 0, tzinfo=HK))

    written = []
    monkeypatch.setattr(sc, "read_daily_sales_row", lambda biz: None)
    monkeypatch.setattr(sc, "upsert_daily_sales_row", lambda row: (written.append(row), {"sheet_row": 13})[1])
    res = sc.run_sheet_check(BIZ)
    assert res["status"] == "fixed" and written and written[0]["Daily Sales"] == 500.0
    assert "added automatically" in sent[-1][0]

    def boom(biz):
        raise RuntimeError("quota")

    monkeypatch.setattr(sc, "read_daily_sales_row", boom)
    before = len(sent)
    assert sc.run_sheet_check(BIZ)["status"] == "error"
    assert sc.run_sheet_check(BIZ)["status"] == "error"
    assert len(sent) == before + 1
    assert sc.sheet_check_due(datetime(2026, 12, 10, 9, 0, tzinfo=HK))

    monkeypatch.setattr(sc, "expected_daily_sales_row", lambda biz: (_row(Cash=0, **{"Daily Sales": 0}), 0))
    monkeypatch.setattr(sc, "read_daily_sales_row", lambda biz: None)
    assert sc.run_sheet_check(BIZ)["status"] == "closed"


def test_reports_page_and_endpoint(monkeypatch):
    sc, main = _fresh(tempfile.mkdtemp(prefix="polar-sc-"))
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        page = client.get(f"/staff/reports?pin={PIN}").text
        assert "Sheet check" in page
        assert "POLAR_ALERT_EMAIL_TO is not set" in page
        assert client.post("/api/staff/sheet-check", data={"pin": "bad"}).status_code == 401
        assert client.post("/api/staff/sheet-check", data={"pin": PIN}).status_code == 503

        monkeypatch.setattr(main, "sheets_configured", lambda: True)
        monkeypatch.setattr(
            sc, "read_daily_sales_row", lambda biz: {**_row(Cash=1), "sheet_row": 7}
        )
        monkeypatch.setattr(sc, "expected_daily_sales_row", lambda biz: (_row(), 2))
        res = client.post("/api/staff/sheet-check", data={"pin": PIN, "day": BIZ.isoformat()})
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "mismatch"
        assert res.json()["email_sent"] is False
        page = client.get(f"/staff/reports?pin={PIN}").text
        assert "Use system numbers" in page
