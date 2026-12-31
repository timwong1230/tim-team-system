"""Resilient Google Sheets layer with disk cache + stale-while-revalidate."""

from __future__ import annotations

import json
import os
import random
import threading
import time
import uuid
from collections import defaultdict
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials
from gspread.exceptions import APIError, WorksheetNotFound

from tt_core import cache_store, write_queue
from tt_core.constants import SHEET_SCHEMAS

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# Serve cache instantly; refresh in background TTL window
CACHE_TTL_SEC = int(os.environ.get("TIM_TEAM_CACHE_TTL", "180"))  # 3 min
STALE_MAX_SEC = int(os.environ.get("TIM_TEAM_STALE_MAX", "86400"))  # 24h still usable
MAX_RETRIES = 4
SPREADSHEET_NAME = "tim_team_db"

CORE_SHEETS = [
    "users",
    "monthly_fyc",
    "activities",
    "followups",
    "story_ammo",
    "quarterly_offers",
    "iris_agent_map",
    "iris_sync_log",
    "system_settings",
    "common_forms",
    "prospects",
    "coach_knowledge",
    "book_people",
    "book_covers",
    "book_log",
]


@dataclass
class WriteReceipt:
    status: str = "synced"
    ordered: bool = False


_RECEIPTS: ContextVar[tuple[WriteReceipt, ...]] = ContextVar("write_receipts", default=())
_WRITE_LOCKS = defaultdict(threading.RLock)
_UUID_SHEETS = {"activities", "prospects", "followups"}


@contextmanager
def track_writes(*, ordered: bool = False):
    """Collect the worst outcome; ordered groups queue all steps after the first delay."""
    receipt = WriteReceipt(ordered=ordered)
    token = _RECEIPTS.set((*_RECEIPTS.get(), receipt))
    try:
        yield receipt
    finally:
        _RECEIPTS.reset(token)


def _result(status: str) -> bool:
    for receipt in _RECEIPTS.get():
        if receipt.status == "synced" or status == "failed":
            receipt.status = status
    return status == "synced"


def _backoff_sleep(attempt: int) -> None:
    time.sleep(min(8.0, (0.4 * (2**attempt)) + random.uniform(0, 0.3)))


def _credentials_dict() -> dict | None:
    try:
        if "service_account" in st.secrets:
            return json.loads(st.secrets["service_account"]["key_content"])
        if "GSPREAD_KEY" in os.environ:
            return json.loads(os.environ["GSPREAD_KEY"])
    except Exception:
        return None
    return None


# Connect / read timeouts (seconds). Without these, a hung Google API call
# freezes Streamlit on a white spinner forever after reboot.
_GS_CONNECT_TIMEOUT = float(os.environ.get("TIM_TEAM_GS_CONNECT_TIMEOUT", "8"))
_GS_READ_TIMEOUT = float(os.environ.get("TIM_TEAM_GS_READ_TIMEOUT", "25"))


@st.cache_resource(show_spinner=False)
def get_gs_client():
    key_dict = _credentials_dict()
    if not key_dict:
        return None
    try:
        creds = Credentials.from_service_account_info(key_dict, scopes=SCOPES)
        client = gspread.authorize(creds)
        try:
            client.http_client.set_timeout((_GS_CONNECT_TIMEOUT, _GS_READ_TIMEOUT))
        except Exception:
            pass
        return client
    except Exception:
        return None


@st.cache_resource(show_spinner=False)
def get_spreadsheet():
    """Open the workbook once per server process."""
    client = get_gs_client()
    if not client:
        return None
    for attempt in range(MAX_RETRIES):
        try:
            return client.open(SPREADSHEET_NAME)
        except Exception:
            _backoff_sleep(attempt)
    return None


def get_sheet(sheet_name: str):
    sh = get_spreadsheet()
    if not sh:
        return None
    for attempt in range(MAX_RETRIES):
        try:
            try:
                return sh.worksheet(sheet_name)
            except WorksheetNotFound:
                cols = max(len(SHEET_SCHEMAS.get(sheet_name, [])), 11)
                return sh.add_worksheet(title=sheet_name, rows=2000, cols=cols)
        except Exception:
            _backoff_sleep(attempt)
    return None


def _normalize_df(df: pd.DataFrame, sheet_name: str) -> pd.DataFrame:
    expected_cols = SHEET_SCHEMAS.get(sheet_name, [])
    for col in expected_cols:
        if col not in df.columns:
            df[col] = ""
    if expected_cols:
        ordered = expected_cols + [c for c in df.columns if c not in expected_cols]
        df = df[ordered]
    if "id" in df.columns and not df.empty:
        df = df.copy()
        df["id"] = df["id"].map(cache_store.normalize_id)
    return df


def _values_to_df(values: list[list], sheet_name: str) -> pd.DataFrame:
    if not values:
        return _normalize_df(pd.DataFrame(), sheet_name)
    headers = [str(h).strip() if h is not None else "" for h in values[0]]
    # Deduplicate empty / duplicate headers
    seen = {}
    clean_headers = []
    for h in headers:
        name = h or "col"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 0
        clean_headers.append(name)
    rows = values[1:]
    records = []
    for row in rows:
        if not any(str(c).strip() for c in row):
            continue
        padded = list(row) + [""] * (len(clean_headers) - len(row))
        records.append(dict(zip(clean_headers, padded[: len(clean_headers)])))
    return _normalize_df(pd.DataFrame(records), sheet_name)


def _fetch_sheet_from_gs(sheet_name: str) -> pd.DataFrame | None:
    ws = get_sheet(sheet_name)
    if not ws:
        return None
    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            # get_all_values is usually more reliable than get_all_records
            values = ws.get_all_values()
            return _values_to_df(values, sheet_name)
        except APIError as e:
            last_err = e
            # Rate limit / backend error → backoff
            _backoff_sleep(attempt)
        except Exception as e:
            last_err = e
            _backoff_sleep(attempt)
    if last_err:
        cache_store.touch_status(False, str(last_err)[:200])
    return None


def _cache_age(meta: dict) -> float | None:
    saved = meta.get("saved_at")
    if not saved:
        return None
    return time.time() - float(saved)


def _set_read_meta(sheet_name: str, *, from_cache: bool, stale: bool = False):
    st.session_state["_data_status"] = {
        "sheet": sheet_name,
        "from_cache": from_cache,
        "stale": stale,
        "at": time.time(),
    }


def _save_snapshot(sheet_name: str, df: pd.DataFrame) -> pd.DataFrame:
    """Keep accepted local edits visible across force refreshes and cache warmups."""
    pending = []
    if "id" in df:
        try:
            pending = [item for item in write_queue.pending() if item["sheet"] == sheet_name]
        except (OSError, ValueError) as exc:
            st.error(f"未能讀取本機待同步資料：{exc}")
            return df
    if pending:
        records = df.to_dict("records")
        by_id = {r["id"]: r for r in records}
        conflicts = set()
        for item in pending:
            data = item["data"]
            rid = write_queue.target_id(item)
            if not rid or rid in conflicts:
                continue
            if item["action"] == "INSERT":
                if rid in by_id:
                    # An ambiguous append may already be present; never mask a collision.
                    if any(str(by_id[rid].get(k, "")) != v for k, v in data.items() if k != "id"):
                        conflicts.add(rid)
                else:
                    by_id[rid] = {**dict.fromkeys(df.columns, ""), **data, "id": rid}
                    records.append(by_id[rid])
            elif item["action"] == "UPDATE" and rid in by_id:
                by_id[rid].update(data)
            elif item["action"] == "DELETE" and rid in by_id:
                by_id.pop(rid).clear()
        df = pd.DataFrame([r for r in records if r], columns=df.columns)
    cache_store.save_sheet(sheet_name, df, source="optimistic" if pending else "sheets")
    return df


def read_data(sheet_name: str, *, force: bool = False) -> pd.DataFrame:
    """
    Read with stale-while-revalidate:
    1) fresh disk/memory cache → instant return
    2) else try Google Sheets (retries)
    3) on failure → return stale cache up to 24h rather than empty
    """
    expected_cols = SHEET_SCHEMAS.get(sheet_name, [])
    cached_df, meta = cache_store.load_sheet(sheet_name)
    age = _cache_age(meta)

    if (
        not force
        and cached_df is not None
        and age is not None
        and age < CACHE_TTL_SEC
    ):
        _set_read_meta(sheet_name, from_cache=True, stale=False)
        return _normalize_df(cached_df, sheet_name)

    fresh = _fetch_sheet_from_gs(sheet_name)
    if fresh is not None:
        fresh = _save_snapshot(sheet_name, fresh)
        cache_store.touch_status(True, "ok")
        # Never put DataFrames in session_state — Cloud OOM / sticky Oh-no
        st.session_state.pop(f"backup_{sheet_name}", None)
        _set_read_meta(sheet_name, from_cache=False, stale=False)
        return fresh

    # Sheets failed — prefer stale disk/memory cache (not session_state)
    if cached_df is not None and (age is None or age < STALE_MAX_SEC):
        _set_read_meta(sheet_name, from_cache=True, stale=True)
        st.session_state.pop(f"backup_{sheet_name}", None)
        return _normalize_df(cached_df, sheet_name)

    _set_read_meta(sheet_name, from_cache=False, stale=True)
    return pd.DataFrame(columns=expected_cols)


def warm_home_cache(*, leader: bool) -> None:
    """Prime only cold home data in one request. Normal page reads handle misses."""
    names = ["activities", "followups", "monthly_fyc", "iris_sync_log"]
    if leader:
        names.append("system_settings")
    try:
        meta = cache_store.get_status()["sheets"]
        cold = [
            name for name in names
            if (age := _cache_age(meta.get(name, {}))) is None or age >= CACHE_TTL_SEC
        ]
        if not cold:
            return
        book = get_spreadsheet()
        if not book:
            return
        # Quoted worksheet names select the whole sheet, even with named ranges.
        response = book.values_batch_get([f"'{name}'" for name in cold])
        for name, result in zip(cold, response["valueRanges"], strict=True):
            df = _values_to_df(result.get("values", []), name)
            _save_snapshot(name, df)
        cache_store.touch_status(True, "home_ok")
    except Exception:
        # e.g. a missing worksheet: let read_data use its normal retry/stale path.
        return


def warm_cache(force: bool = False) -> dict:
    """Full refresh for the sidebar and the Leader health page."""
    results = {}
    started = time.time()
    budget = float(os.environ.get("TIM_TEAM_WARM_BUDGET_SEC", "45"))
    for name in CORE_SHEETS:
        if time.time() - started > budget:
            results[name] = {"ok": False, "error": "warm_budget_exceeded"}
            continue
        try:
            df = read_data(name, force=force)
            results[name] = {"ok": True, "rows": len(df)}
        except Exception as e:
            results[name] = {"ok": False, "error": str(e)[:120]}
    st.session_state["_warmed_at"] = time.time()
    return results


def clear_cache():
    """Invalidate Streamlit + memory cache (disk kept as safety net)."""
    cache_store.invalidate_memory()
    try:
        st.cache_data.clear()
    except Exception:
        pass
    # Force spreadsheet handle refresh on next hard failure path
    try:
        get_spreadsheet.clear()
        get_gs_client.clear()
    except Exception:
        pass


def soft_invalidate(sheet_name: str | None = None):
    """Drop memory TTL so next read refreshes, keep disk fallback."""
    cache_store.invalidate_memory(sheet_name)


def ensure_headers(ws, sheet_name: str):
    schema = SHEET_SCHEMAS.get(sheet_name, [])
    headers = list(ws.row_values(1) or [])
    missing = [col for col in schema if col not in headers]
    width = getattr(ws, "col_count", None)
    if missing and isinstance(width, int) and width < len(headers) + len(missing):
        ws.add_cols(len(headers) + len(missing) - width)
    if not headers:
        if schema:
            ws.append_row(schema, value_input_option="USER_ENTERED")
        return list(schema)
    # Append any new schema columns missing from an existing sheet
    for col in missing:
        ws.update_cell(1, len(headers) + 1, col)
        headers.append(col)
    return headers


class _WriteConflict(Exception):
    """Retrying this write cannot resolve it without changing the data."""


def _with_sheet_retry(fn, retries: int = MAX_RETRIES):
    last = None
    for attempt in range(retries):
        try:
            return fn()
        except _WriteConflict:
            raise
        except Exception as e:
            last = e
            if attempt + 1 < retries:
                _backoff_sleep(attempt)
    if last:
        raise last


def _find_sheet_row_by_id(ws, row_id, headers=None, *, key="id") -> int | None:
    """Return the unique 1-based sheet row; never match quarter/year/etc."""
    normalize = cache_store.normalize_id if key == "id" else lambda v: str(v).strip().casefold()
    target = normalize(row_id)
    if not target:
        return None
    if headers is None:
        headers = list(ws.row_values(1) or [])
    if key not in headers:
        return None
    values = ws.col_values(headers.index(key) + 1) or []
    matches = [i for i, raw in enumerate(values[1:], 2) if normalize(raw) == target]
    if len(matches) > 1:
        raise _WriteConflict(f"重複 {key}: {target}")
    return matches[0] if matches else None


def _restore_sheet_cache(sheet_name: str) -> None:
    """Refresh a stale cache after a missing row or ID conflict."""
    fresh = _fetch_sheet_from_gs(sheet_name)
    if fresh is not None:
        _save_snapshot(sheet_name, fresh)
    else:
        soft_invalidate(sheet_name)


def _write_health(ok: bool, detail: str) -> None:
    # A full/unwritable cache disk must not change the actual write outcome.
    with suppress(OSError):
        cache_store.touch_status(ok, detail[:200])


def _failed(message: str) -> bool:
    _write_health(False, message)
    st.error(message)
    return _result("failed")


def _pending_for_row(sheet_name: str, rid: str) -> dict | None:
    for item in write_queue.pending():
        if item["sheet"] == sheet_name and write_queue.target_id(item) == rid:
            return item
    return None


def run_query_gs(action: str, sheet_name: str, data_dict: dict | None = None, row_id=None) -> bool:
    """True only for confirmed writes. Use track_writes() to distinguish queued from failed."""
    data = {k: "" if v is None else str(v) for k, v in (data_dict or {}).items()}
    row_id = cache_store.normalize_id(row_id) or None
    if action not in {"INSERT", "UPDATE", "DELETE"} or (action != "INSERT" and not row_id):
        return _failed("操作或資料 ID 無效。")
    if action == "UPDATE" and "id" in data and cache_store.normalize_id(data["id"]) != row_id:
        return _failed("不能更改資料 ID。")
    with _WRITE_LOCKS[sheet_name]:
        if action == "INSERT" and "id" in SHEET_SCHEMAS.get(sheet_name, []):
            data["id"] = cache_store.normalize_id(data.get("id")) or str(
                uuid.uuid4() if sheet_name in _UUID_SHEETS else cache_store.next_id(sheet_name)
            )
        rid = data.get("id") if action == "INSERT" else row_id
        try:
            prior = _pending_for_row(sheet_name, rid) if rid else None
        except (OSError, ValueError) as exc:
            return _failed(f"未能讀取本機待同步資料，未寫入：{exc}")
        if prior and action == "INSERT":
            if prior["action"] == "INSERT" and prior["data"] == data:
                return _result("queued")  # Don't undo a subsequent pending edit.
            return _failed(f"{sheet_name} ID {rid} 已有不同嘅待同步資料，未有覆寫。")

        try:
            if prior:  # Never send a newer edit ahead of its queued insert/update.
                raise RuntimeError("等候同一筆資料嘅較早操作同步")
            if any(r.ordered and r.status == "queued" for r in _RECEIPTS.get()):
                raise RuntimeError("等候同一項操作嘅較早步驟同步")
            ws = get_sheet(sheet_name)
            if not ws:
                raise RuntimeError("Sheets 連線失敗")
            if _write_to_sheet(ws, action, sheet_name, data, row_id) == "missing":
                raise _WriteConflict(f"搵唔到資料 ID {row_id}，請重新整理後再試。")
        except _WriteConflict as exc:
            with suppress(OSError):
                _restore_sheet_cache(sheet_name)
            return _failed(f"{sheet_name}：{exc}")
        except Exception as exc:
            if not _queue_failed_write(action, sheet_name, data, row_id, str(exc)):
                return False
            status = "queued"
        else:
            _write_health(True, "write_ok")
            status = "synced"

        # Publish only accepted edits: a failed enqueue must never create phantom scores.
        try:
            if action == "DELETE":
                cache_store.delete_row_cache(sheet_name, row_id)
            else:
                row = data if action == "INSERT" else {**data, "id": row_id}
                cache_store.upsert_row_cache(sheet_name, row)
        except Exception as exc:
            st.warning(f"本機快取更新失敗，請重新整理：{exc}")
            soft_invalidate(sheet_name)
        return _result(status)


def _write_to_sheet(
    ws, action: str, sheet_name: str, data_dict: dict, row_id=None, *, replay: bool = False
) -> str:
    """Apply one write to the worksheet. Returns ``"ok"`` or ``"missing"``; raises on API errors."""
    delete_attempted = False
    # Keep check-in timestamps and links stable across Sheets locale conversions.
    input_mode = "RAW" if sheet_name in _UUID_SHEETS else "USER_ENTERED"

    def _apply():
        nonlocal delete_attempted
        headers = ws.row_values(1) if action == "DELETE" else ensure_headers(ws, sheet_name)
        unknown = data_dict.keys() - set(headers)
        if unknown:
            raise _WriteConflict(f"缺少欄位：{', '.join(sorted(unknown))}")
        if action == "INSERT":
            key = "id"
            if sheet_name == "users":
                key = "username"
            elif sheet_name == "iris_agent_map":
                key = "iris_code" if data_dict.get("iris_code") else "iris_name"
            if not data_dict.get(key):
                raise _WriteConflict(f"缺少 {key}")
            row_to_add = [str(data_dict.get(h, "")) for h in headers]
            # Check every attempt: the previous append may have landed before a timeout.
            existing = _find_sheet_row_by_id(ws, data_dict[key], headers, key=key)
            if existing:
                actual = [str(v) if v is not None else "" for v in ws.row_values(existing)]
                actual += [""] * (len(headers) - len(actual))  # Sheets omits trailing blanks.
                if key == "id":
                    i = headers.index(key)
                    actual[i] = cache_store.normalize_id(actual[i])
                    row_to_add[i] = cache_store.normalize_id(row_to_add[i])
                if actual != row_to_add:
                    raise _WriteConflict(f"{key} {data_dict[key]} 已有不同資料，未有覆寫。")
            else:
                ws.append_row(row_to_add, value_input_option=input_mode)
            return "ok"

        # Re-resolve the ID on retries; deleting twice by position deletes the next row.
        sheet_row = _find_sheet_row_by_id(ws, row_id, headers)
        if not sheet_row:
            if action == "DELETE" and (replay or delete_attempted):
                return "ok"
            return "missing"
        if action == "UPDATE":
            cells = [gspread.Cell(sheet_row, headers.index(k) + 1, str(v)) for k, v in data_dict.items()]
            if cells:
                ws.update_cells(cells, value_input_option=input_mode)
        elif action == "DELETE":
            delete_attempted = True
            ws.delete_rows(sheet_row)
        else:
            raise _WriteConflict(f"unknown action {action}")
        return "ok"

    return _with_sheet_retry(_apply)


def _queue_failed_write(action: str, sheet_name: str, data_dict, row_id, error: str) -> bool:
    user = ""
    with suppress(Exception):
        user = str(st.session_state.get("user") or "")
    try:
        if not write_queue.enqueue(action, sheet_name, data_dict, row_id, error=error, user=user):
            raise RuntimeError("未收到本機排隊確認")
    except Exception as exc:
        return _failed(f"雲端未確認寫入，本機排隊失敗，請保留資料：{exc}")
    _write_health(False, error)
    st.warning("雲端未同步，已先存在本機並排隊；連線恢復後會自動補寫。")
    return True


def _replay_item(item: dict) -> bool:
    sheet_name = str(item.get("sheet") or "")
    action = str(item.get("action") or "")
    data = dict(item.get("data") or {})
    with _WRITE_LOCKS[sheet_name]:
        if action == "USER_FIELD":
            if not _set_user_field_on_sheet(data["username"], data["field"], data["value"]):
                raise _WriteConflict("搵唔到用戶或欄位")
        else:
            ws = get_sheet(sheet_name)
            if not ws:
                raise RuntimeError("Sheets 連線失敗")
            if _write_to_sheet(ws, action, sheet_name, data, item.get("row_id"), replay=True) == "missing":
                raise _WriteConflict(f"搵唔到資料 ID {item.get('row_id')}")
        soft_invalidate(sheet_name)
    return True


_FLUSH_STATE = {"at": 0.0}


def flush_pending_writes(*, force: bool = False, min_interval_sec: float = 30.0) -> dict | None:
    """Retry queued writes. Throttled so normal reruns stay fast."""
    now = time.time()
    if not force and now - _FLUSH_STATE["at"] < min_interval_sec:
        return None
    try:
        if not write_queue.count():
            return None
        _FLUSH_STATE["at"] = now
        res = write_queue.flush(_replay_item)
    except (OSError, ValueError) as exc:
        message = f"本機待同步資料讀寫失敗：{exc}"
        st.error(message)
        res = {"done": 0, "failed": message, "left": None}
    _write_health(res["failed"] is None, "flush_ok" if res["failed"] is None else f"flush:{res['failed']}")
    return res


@st.cache_resource(show_spinner=False)
def init_db_gs():
    """Light schema bootstrap once per process — do NOT block boot on full sheet pulls.

    Only check headers here. ``warm_cache`` remains available for manual refresh.
    """
    started = time.time()
    budget = float(os.environ.get("TIM_TEAM_INIT_BUDGET_SEC", "35"))
    try:
        ws = get_sheet("users")
        if ws:
            try:
                existing = ws.col_values(1)
            except Exception:
                existing = []
            if not existing:
                ws.append_row(SHEET_SCHEMAS["users"], value_input_option="USER_ENTERED")
                existing = ["username"]
            try:
                from tt_core.constants import SEED_USERS

                defaults = list(SEED_USERS)
            except Exception:
                defaults = [
                    ("Admin", "admin123", "Leader"),
                    ("Tim", "1234", "Member"),
                    ("Oscar", "1234", "Member"),
                    ("KK", "1234", "Member"),
                    ("Royce", "1234", "Member"),
                    ("Bella", "1234", "Member"),
                    ("guest", "1234", "Guest"),
                ]
            existing_l = {str(x).strip().lower() for x in existing}
            for u in defaults:
                if time.time() - started > budget:
                    break
                if u[0].lower() not in existing_l:
                    url = (
                        f"https://ui-avatars.com/api/?name={u[0]}"
                        f"&background=d4af37&color=fff&size=128"
                    )
                    ws.append_row(
                        [u[0], u[1], u[2], "Tim Team", 0, url, ""],
                        value_input_option="USER_ENTERED",
                    )
                    existing_l.add(u[0].lower())

        book = get_spreadsheet()
        if not book:
            return False
        # One metadata read + one header read instead of two calls per sheet.
        sheets = {s.title: s for s in book.worksheets()}
        names = [sn for sn in CORE_SHEETS if sn != "users" and sn in sheets]
        headers_by_sheet = {}
        if names:
            ranges = book.values_batch_get([f"'{sn}'!1:1" for sn in names])
            for sn, result in zip(names, ranges["valueRanges"], strict=True):
                headers_by_sheet[sn] = (result.get("values") or [[]])[0]
        for sn in CORE_SHEETS:
            if time.time() - started > budget:
                break
            if sn == "users":
                continue
            ws_tmp = sheets.get(sn) or get_sheet(sn)
            if not ws_tmp:
                continue
            try:
                headers = headers_by_sheet[sn] if sn in headers_by_sheet else ws_tmp.row_values(1)
                if not headers:
                    ws_tmp.append_row(SHEET_SCHEMAS[sn], value_input_option="USER_ENTERED")
                elif sn == "monthly_fyc":
                    for col in ["source", "updated_at"]:
                        if col not in headers:
                            ws_tmp.update_cell(1, len(headers) + 1, col)
                            headers.append(col)
            except Exception:
                pass

        # Ensure headers only — warm_cache after login fills disk cache
        cache_store.touch_status(True, "init_ok")
        return True
    except Exception as e:
        cache_store.touch_status(False, f"init:{e}"[:200])
        return False


def update_user_field(username: str, field: str, value: Any) -> bool:
    try:
        ok = _set_user_field_on_sheet(username, field, value)
    except Exception as exc:
        data = {"username": username, "field": field, "value": value}
        if not _queue_failed_write("USER_FIELD", "users", data, None, str(exc)):
            return False
        status = "queued"
    else:
        if not ok:
            return _failed("搵唔到用戶或欄位。")
        status = "synced"

    with suppress(OSError):
        df, _ = cache_store.load_sheet("users")
        if df is not None and not df.empty and "username" in df.columns:
            mask = df["username"].astype(str) == str(username)
            if mask.any():
                df.loc[mask, field] = str(value)
                cache_store.save_sheet("users", df, source="optimistic")
    return _result(status)


def _set_user_field_on_sheet(username: str, field: str, value: Any) -> bool:
    ws = get_sheet("users")
    if not ws:
        raise RuntimeError("Sheets 連線失敗")

    def _upd():
        cell = ws.find(username)
        if not cell:
            return False
        headers = ws.row_values(1)
        if field not in headers and field in SHEET_SCHEMAS.get("users", []):
            headers = ensure_headers(ws, "users")
        if field not in headers:
            return False
        ws.update_cell(cell.row, headers.index(field) + 1, value)
        return True

    return bool(_with_sheet_retry(_upd))


def connection_banner_state() -> dict:
    """UI helper: overall connection health."""
    status = cache_store.get_status()
    sess = st.session_state.get("_data_status", {})
    age = status.get("age_sec")
    if age is None:
        level = "unknown"
        label = "尚未載入數據"
    elif sess.get("stale") or (status.get("ok") is False):
        level = "degraded"
        label = f"使用離線快取（約 {int(age // 60)} 分鐘前）"
    elif age < CACHE_TTL_SEC:
        level = "ok"
        label = f"數據暢通（快取 {int(age)}s）"
    else:
        level = "ok"
        label = f"數據就緒（{int(age // 60)} 分鐘前更新）"
    return {"level": level, "label": label, "age": age, "raw": status}
