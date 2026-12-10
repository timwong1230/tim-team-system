"""Failed Sheets writes are queued, surfaced and replayed in order."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tt_core import cache_store, db, health, write_queue  # noqa: E402


@pytest.fixture(autouse=True)
def _tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(cache_store, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(cache_store, "META_PATH", tmp_path / "_meta.json")
    cache_store.invalidate_memory()
    db._FLUSH_STATE["at"] = 0.0
    yield
    cache_store.invalidate_memory()


class FakeWS:
    def __init__(self, headers, rows=None, fail=False):
        self.rows = [list(headers)] + [list(r) for r in (rows or [])]
        self.fail = fail
        self.appended = []

    def row_values(self, i):
        return list(self.rows[i - 1]) if i - 1 < len(self.rows) else []

    def col_values(self, c):
        return [r[c - 1] if c - 1 < len(r) else "" for r in self.rows]

    def append_row(self, row, value_input_option=None):
        if self.fail:
            raise RuntimeError("quota exceeded")
        self.rows.append(list(row))
        self.appended.append(list(row))

    def delete_rows(self, i):
        del self.rows[i - 1]


def test_flush_replays_in_order_and_stops_on_failure():
    write_queue.enqueue("INSERT", "activities", {"id": 1})
    write_queue.enqueue("INSERT", "activities", {"id": 2})
    write_queue.enqueue("INSERT", "activities", {"id": 3})
    seen = []

    def apply(item):
        seen.append(item["data"]["id"])
        return item["data"]["id"] != "2"

    res = write_queue.flush(apply)
    assert seen == ["1", "2"]
    assert res == {"done": 1, "failed": "write returned False", "left": 2}
    left = write_queue.pending()
    assert [i["data"]["id"] for i in left] == ["2", "3"]
    assert left[0]["attempts"] == 1


def test_run_query_queues_when_sheets_offline(monkeypatch):
    monkeypatch.setattr(db, "get_sheet", lambda name: None)
    ok = db.run_query_gs("INSERT", "activities", {"username": "Tim", "type": "見客"})
    assert ok is False
    items = write_queue.pending()
    assert len(items) == 1
    assert items[0]["action"] == "INSERT" and items[0]["sheet"] == "activities"
    assert items[0]["data"]["username"] == "Tim"
    assert items[0]["data"]["id"]  # optimistic id assigned before queuing


def test_run_query_queues_on_api_error(monkeypatch):
    ws = FakeWS(["id", "username"], fail=True)
    monkeypatch.setattr(db, "get_sheet", lambda name: ws)
    monkeypatch.setattr(db, "_backoff_sleep", lambda attempt: None)
    monkeypatch.setattr(db, "ensure_headers", lambda w, n: w.row_values(1))
    assert db.run_query_gs("INSERT", "activities", {"id": 7, "username": "KK"}) is False
    assert write_queue.pending()[0]["error"] == "quota exceeded"


def test_replay_insert_is_idempotent(monkeypatch):
    ws = FakeWS(["id", "username"], rows=[["7", "KK"]])
    monkeypatch.setattr(db, "get_sheet", lambda name: ws)
    monkeypatch.setattr(db, "ensure_headers", lambda w, n: w.row_values(1))
    write_queue.enqueue("INSERT", "activities", {"id": 7, "username": "KK"})
    res = db.flush_pending_writes(force=True)
    assert res["done"] == 1 and res["left"] == 0
    assert ws.appended == []  # already landed; not duplicated


def test_replay_insert_appends_when_missing(monkeypatch):
    ws = FakeWS(["id", "username"])
    monkeypatch.setattr(db, "get_sheet", lambda name: ws)
    monkeypatch.setattr(db, "ensure_headers", lambda w, n: w.row_values(1))
    write_queue.enqueue("INSERT", "activities", {"id": 8, "username": "Oscar"})
    db.flush_pending_writes(force=True)
    assert ws.appended == [["8", "Oscar"]]


def test_replay_delete_of_missing_row_counts_as_done(monkeypatch):
    ws = FakeWS(["id", "username"])
    monkeypatch.setattr(db, "get_sheet", lambda name: ws)
    write_queue.enqueue("DELETE", "activities", row_id=99)
    assert db.flush_pending_writes(force=True)["left"] == 0


def test_flush_is_throttled():
    write_queue.enqueue("INSERT", "activities", {"id": 1})
    db._FLUSH_STATE["at"] = 10**12
    assert db.flush_pending_writes(min_interval_sec=60) is None
    assert write_queue.count() == 1


def test_describe():
    item = write_queue.enqueue("UPDATE", "prospects", {"name": "x"}, row_id=5, user="Tim")
    assert write_queue.describe(item) == "修改 prospects #5 （Tim）"


def test_cache_freshness_levels():
    import pandas as pd

    cache_store.save_sheet("users", pd.DataFrame({"username": ["Tim"]}))
    cache_store.save_sheet("activities", pd.DataFrame({"id": [1]}), source="optimistic")
    rows = {r["sheet"]: r for r in health.cache_freshness(["users", "activities", "followups"])}
    assert rows["users"]["level"] == "ok" and rows["users"]["rows"] == 1
    assert rows["activities"]["level"] == "warn"
    assert rows["followups"]["level"] == "missing"


def test_app_wires_health_page_and_banner():
    import _app_src

    src = _app_src.app_source()
    assert 'menu_items.append("🩺 系統狀態")' in src
    assert "page_system_health" in src
    assert "flush_pending_writes(min_interval_sec=60)" in src
    assert "筆資料未寫入雲端" in src
