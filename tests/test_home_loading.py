"""Bound initial data loading independently of team size and hidden forms."""
import datetime as dt

import pandas as pd

from tt_core import cache_store, data, db


def test_home_batches_only_cold_sheets(monkeypatch):
    calls = []
    saved = []

    class Book:
        def values_batch_get(self, ranges):
            calls.append(ranges)
            return {"valueRanges": [{"values": [["id"], ["5"]]} for _ in ranges]}

    monkeypatch.setattr(db, "get_spreadsheet", Book)
    monkeypatch.setattr(cache_store, "get_status", lambda: {
        "sheets": {"activities": {"saved_at": db.time.time(), "source": "optimistic"}}
    })
    monkeypatch.setattr(cache_store, "save_sheet", lambda name, df, source: saved.append(name))
    monkeypatch.setattr(cache_store, "touch_status", lambda *_: None)
    db.warm_home_cache(leader=False)
    assert calls == [["'followups'", "'monthly_fyc'", "'iris_sync_log'"]]
    assert saved == ["followups", "monthly_fyc", "iris_sync_log"]


def test_team_summary_reads_followups_once(monkeypatch):
    users = pd.DataFrame({"username": ["Ana", "Ben", "Cat"], "role": "Member"})
    monkeypatch.setattr(data, "get_team_users", lambda: users)
    monkeypatch.setattr(data, "get_weekly_data", lambda: (pd.DataFrame(), None, None))
    monkeypatch.setattr(data, "get_data", lambda _: pd.DataFrame())
    reads = []

    def read(name):
        reads.append(name)
        return pd.DataFrame({
            "username": ["Ana", "Ana", "Ben", "Cat"],
            "next_date": ["2026-12-01", "2026-12-04", "2026-12-05", "2026-12-02"],
            "status": ["open", "open", "open", "done"],
        })

    monkeypatch.setattr(data, "read_data", read)
    result = data.get_team_coach_overview(today=dt.date(2026, 12, 4))
    assert reads == ["followups"]
    assert result["stuck_count"].tolist() == [2, 0, 0]
    assert result["max_overdue"].tolist() == [3, 0, 0]
