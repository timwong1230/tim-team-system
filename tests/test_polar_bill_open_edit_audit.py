"""Reports show when a bill was opened and when it was edited."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_POLAR = _ROOT / "polar-order"
sys.path = [str(_POLAR)] + [p for p in sys.path if Path(p).resolve() != _ROOT]
for _name in list(sys.modules):
    if _name == "app" or _name.startswith("app."):
        del sys.modules[_name]


def test_unedited_bill_shows_opened_and_closed_not_edited():
    tmp = tempfile.mkdtemp(prefix="polar-bill-audit-")
    os.environ["POLAR_DATA_DIR"] = tmp
    os.environ["POLAR_STAFF_PIN"] = "polar2026"
    os.environ["POLAR_BILL_EDIT_PASSWORD"] = "polar2019"

    import importlib

    import app.paths as paths
    import app.db as db
    import app.main as main
    import app.ops_constants as ops
    import app.pricing as pricing
    import app.reports as reports

    importlib.reload(paths)
    importlib.reload(db)
    importlib.reload(ops)
    importlib.reload(pricing)
    importlib.reload(reports)
    importlib.reload(main)

    from fastapi.testclient import TestClient

    pin = "polar2026"
    with TestClient(main.app) as client:
        assert (
            client.post(
                "/api/t/TABLE3/welcome", json={"guest_name": "Audit", "party_size": 2}
            ).status_code
            == 200
        )
        placed = client.post(
            "/api/t/TABLE3/orders",
            json={"items": [{"item_id": "coke", "qty": 1}]},
        )
        assert placed.status_code == 200, placed.text
        closed = client.post(
            "/api/staff/bill/TABLE3/close",
            data={"pin": pin, "discount_percent": 0, "payment_method": "Cash"},
        )
        assert closed.status_code == 200, closed.text
        session_id = closed.json()["session_id"]

        conn = db.connect()
        sess = db.get_session(conn, session_id)
        biz = sess["business_date"]
        assert int(sess["edit_count"] or 0) == 0
        assert sess["first_closed_at"] == sess["closed_at"]
        report = reports.daily_sales_report(
            conn, date.fromisoformat(biz), use_snapshot_fallback=False
        )
        row = next(r for r in report["sessions"] if r["session_id"] == session_id)
        assert row["opened_at"]
        assert row["closed_at"]
        assert row["edit_count"] == 0
        assert row["last_edited_at"] is None
        conn.close()

        page = client.get(f"/staff/reports?pin={pin}&date={biz}")
        assert page.status_code == 200
        assert b"Opened" in page.content
        # Unedited rows should not show Edited stamp.
        assert b"Edited" not in page.content
