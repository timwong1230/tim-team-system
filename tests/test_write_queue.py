"""Failed Sheets writes are queued, surfaced and replayed in order."""

from __future__ import annotations

import sys
from contextvars import Context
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

    def get_all_values(self):
        return [list(r) for r in self.rows]

    def update_cell(self, row, col, value):
        target = self.rows[row - 1]
        target.extend([""] * (col - len(target)))
        target[col - 1] = value

    def update_cells(self, cells, value_input_option=None):
        for cell in cells:
            self.update_cell(cell.row, cell.col, cell.value)


@pytest.fixture
def sheet(monkeypatch):
    monkeypatch.setitem(db.SHEET_SCHEMAS, "activities", ["id", "username", "points", "note"])
    ws = FakeWS(db.SHEET_SCHEMAS["activities"])
    monkeypatch.setattr(db, "get_sheet", lambda name: ws)
    monkeypatch.setattr(db, "_backoff_sleep", lambda attempt: None)
    return ws


def test_receipts_aggregate_nested_and_mixed_results(sheet):
    with db.track_writes() as checkin:
        assert not Context().run(db.run_query_gs, "DELETE", "activities", row_id="missing")
        assert checkin.status == "synced"
        with db.track_writes() as first:
            sheet.fail = True
            assert db.run_query_gs("INSERT", "activities", {"id": "offline"}) is False
        assert first.status == checkin.status == "queued"
        sheet.fail = False
        assert db.run_query_gs("INSERT", "activities", {"id": "online"}) is True
        assert checkin.status == "queued"
        with db.track_writes() as missing:
            assert db.run_query_gs("UPDATE", "activities", {"points": 2}, "missing") is False
        assert missing.status == "failed"
        assert db.run_query_gs("INSERT", "activities", {"id": "other"}) is True
    assert checkin.status == "failed"
    with db.track_writes() as next_checkin:
        assert db.run_query_gs("DELETE", "activities", row_id="other") is True
    assert next_checkin.status == "synced"
    assert db.read_data("activities").id.tolist() == ["online", "offline"]


def test_ordered_checkin_cannot_retire_reminder_before_replacement(monkeypatch):
    ws = FakeWS(["id", "status"], [["old", "open"]])
    with db.track_writes(ordered=True) as receipt:
        monkeypatch.setattr(db, "get_sheet", lambda _: None)
        db.run_query_gs("INSERT", "followups", {"id": "new", "status": "open"})
        monkeypatch.setattr(db, "get_sheet", lambda _: ws)
        db.run_query_gs("UPDATE", "followups", {"status": "done"}, row_id="old")
    assert receipt.status == "queued"
    assert ws.rows[1] == ["old", "open"]
    assert db.flush_pending_writes(force=True)["done"] == 2
    assert ws.rows[1][:2] == ["old", "done"]
    assert ws.rows[2][:2] == ["new", "open"]


@pytest.mark.parametrize("replay", [False, True])
def test_append_committed_before_timeout_is_not_repeated(sheet, monkeypatch, replay):
    append = sheet.append_row

    def lost_response(row, **kwargs):
        append(row[:-1], **kwargs)  # Sheets drops trailing empty cells.
        if replay:
            sheet.fail = True
        raise TimeoutError("lost acknowledgement")

    def read_col(col):
        if sheet.fail:
            raise TimeoutError("still offline")
        return FakeWS.col_values(sheet, col)

    monkeypatch.setattr(sheet, "append_row", lost_response)
    monkeypatch.setattr(sheet, "col_values", read_col)
    with db.track_writes() as result:
        ok = db.run_query_gs("INSERT", "activities", {"username": "Tim", "points": 5})
        assert ok is (not replay)
    assert result.status == ("queued" if replay else "synced")
    if replay:
        sheet.fail = False
        assert db.flush_pending_writes(force=True) == {"done": 1, "left": 0, "failed": None}
    assert len(sheet.appended) == 1
    assert sheet.appended[0][1:] == ["Tim", "5"]


def test_replay_survives_failure_to_remove_confirmed_item(sheet, monkeypatch):
    write_queue.enqueue("INSERT", "activities", {"id": "first", "points": 1})
    write_queue.enqueue("INSERT", "activities", {"id": "second", "points": 2})
    remove = write_queue.remove

    def fail_second(qid):
        if len(sheet.appended) == 2:
            raise OSError("no space left")
        remove(qid)

    with monkeypatch.context() as patch:
        patch.setattr(write_queue, "remove", fail_second)
        res = db.flush_pending_writes(force=True)
        assert res["done"] == res["left"] == 1 and res["failed"]
    assert db.flush_pending_writes(force=True)["left"] == 0
    assert len(sheet.appended) == 2


def test_same_id_conflict_fails_directly_and_stays_visible_on_replay(sheet):
    sheet.rows.append(["7.0", "KK", "2"])
    assert db.run_query_gs("INSERT", "activities", {"id": 7, "username": "KK", "points": 2})
    other = {"id": 7, "username": "Tim", "points": 5}
    with db.track_writes() as result:
        assert db.run_query_gs("INSERT", "activities", other) is False
    assert result.status == "failed" and not write_queue.count()
    write_queue.enqueue("INSERT", "activities", other)
    res = db.flush_pending_writes(force=True)
    assert res["failed"] and res["left"] == 1
    assert write_queue.pending()[0]["data"]["username"] == "Tim"
    assert sheet.rows[1:] == [["7.0", "KK", "2"]]
    assert db.read_data("activities", force=True).username.tolist() == ["KK"]


def test_edit_behind_pending_insert_survives_refresh_and_replays_in_order(sheet):
    rid = "06eea276-28a9-4b51-be89-abe69d3954e6"
    row = {"id": rid, "username": "KK", "points": 1}
    sheet.fail = True
    assert not db.run_query_gs("INSERT", "activities", row)
    sheet.fail = False
    with db.track_writes() as edit:
        assert not db.run_query_gs("UPDATE", "activities", {"points": 3}, rid)
    assert edit.status == "queued"
    assert not db.run_query_gs("INSERT", "activities", row)
    with db.track_writes() as conflict:
        assert not db.run_query_gs("INSERT", "activities", {**row, "points": 4})
    assert conflict.status == "failed"
    assert db.read_data("activities", force=True).points.tolist() == ["3"]
    assert not sheet.appended
    assert db.flush_pending_writes(force=True) == {"done": 2, "left": 0, "failed": None}
    assert sheet.rows[1:] == [[rid, "KK", "3", ""]]


def test_missing_queued_update_is_not_discarded(sheet):
    write_queue.enqueue("UPDATE", "activities", {"points": 3}, "missing")
    result = db.flush_pending_writes(force=True)
    assert result["failed"] and result["left"] == 1


def test_later_update_does_not_overtake_queued_update(sheet):
    sheet.rows.append(["7", "KK", "2"])
    write_queue.enqueue("UPDATE", "activities", {"points": 3}, "7.0")
    with db.track_writes() as result:
        assert not db.run_query_gs("UPDATE", "activities", {"points": 5}, row_id=7)
    assert result.status == "queued"
    assert sheet.rows[1][2] == "2"
    assert db.flush_pending_writes(force=True)["done"] == 2
    assert sheet.rows[1][2] == "5"


@pytest.mark.parametrize("action", ["INSERT", "UPDATE"])
def test_schema_growth_on_existing_sheet(sheet, monkeypatch, action):
    sheet.rows = [["name", "id", "extra"], ["A", "1e3", "keep"]]
    sheet.col_count = 3
    monkeypatch.setattr(sheet, "add_cols", lambda n: setattr(sheet, "col_count", sheet.col_count + n), raising=False)
    monkeypatch.setitem(db.SHEET_SCHEMAS, "prospects", ["id", "name", "new_field"])
    if action == "INSERT":
        assert db.run_query_gs(action, "prospects", {"id": "abc-def", "name": "B", "new_field": "new"})
        assert sheet.rows[2] == ["B", "abc-def", "", "new"]
    else:
        assert db.run_query_gs(action, "prospects", {"new_field": "new"}, row_id="1e3")
        assert sheet.rows[1] == ["A", "1e3", "keep", "new"]
    assert sheet.col_count == 4
    assert sheet.rows[0] == ["name", "id", "extra", "new_field"]


@pytest.mark.parametrize("failure", ["disk", "full", "corrupt"])
def test_queue_failure_does_not_claim_saved_or_lose_older_writes(monkeypatch, failure):
    monkeypatch.setattr(db, "get_sheet", lambda name: None)
    warnings, errors = [], []
    monkeypatch.setattr(db.st, "warning", warnings.append)
    monkeypatch.setattr(db.st, "error", errors.append)
    write_queue.enqueue("INSERT", "activities", {"id": "old"})
    if failure == "disk":
        def disk_full(*args):
            raise OSError("no space left")
        monkeypatch.setattr(write_queue, "_write", disk_full)
        monkeypatch.setattr(cache_store, "touch_status", disk_full)
    elif failure == "full":
        monkeypatch.setattr(write_queue, "MAX_ITEMS", 1)
    else:
        write_queue._path().write_text("{", encoding="utf-8")
    before = write_queue._path().read_bytes()
    with db.track_writes() as receipt:
        assert not db.run_query_gs("INSERT", "activities", {"id": "new", "points": 5})
    assert receipt.status == "failed" and errors and not warnings
    assert write_queue._path().read_bytes() == before
    assert cache_store.load_sheet("activities")[0] is None


def test_ambiguous_delete_retry_does_not_delete_next_row(sheet, monkeypatch):
    sheet.rows.extend([["a"], ["b"]])

    def remove_and_timeout(i):
        del sheet.rows[i - 1]
        raise TimeoutError()

    monkeypatch.setattr(sheet, "delete_rows", remove_and_timeout)
    assert db.run_query_gs("DELETE", "activities", row_id="a")
    assert sheet.rows[1:] == [["b"]]


def test_user_field_write_distinguishes_queue_success_and_failure(monkeypatch):
    monkeypatch.setattr(db, "get_sheet", lambda name: None)
    monkeypatch.setattr(write_queue, "MAX_ITEMS", 1)
    with db.track_writes() as queued:
        assert not db.update_user_field("Tim", "recruit", 1)
    with db.track_writes() as failed:
        assert not db.update_user_field("Tim", "recruit", 2)
    assert queued.status == "queued" and failed.status == "failed"
    assert write_queue.pending()[0]["data"]["value"] == "1"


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
