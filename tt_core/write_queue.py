"""Disk-backed queue of Sheets writes that failed and still need syncing.

Without this, a write made while Sheets was unreachable only lived in the
local cache and was silently overwritten by the next refresh from Sheets.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from tt_core import cache_store

_LOCK = threading.Lock()
_FLUSH_LOCK = threading.Lock()
MAX_ITEMS = 500


def _path() -> Path:
    return cache_store.CACHE_DIR / "_pending_writes.json"


def _read() -> list[dict]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    # Never replace an unreadable queue with a new, almost empty one.
    if not isinstance(data, list) or any(
        not isinstance(item, dict) or not item.get("qid") or not item.get("sheet")
        or not item.get("action") or not isinstance(item.get("data"), dict)
        for item in data
    ):
        raise ValueError("Invalid pending writes file")
    return data


def _write(items: list[dict]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(p)


def enqueue(
    action: str,
    sheet: str,
    data: dict | None = None,
    row_id: Any = None,
    *,
    error: str = "",
    user: str = "",
) -> dict:
    item = {
        "qid": uuid.uuid4().hex[:12],
        "action": action,
        "sheet": sheet,
        "data": {k: ("" if v is None else str(v)) for k, v in dict(data or {}).items()},
        "row_id": None if row_id is None else str(row_id),
        "at": time.time(),
        "attempts": 0,
        "error": str(error)[:300],
        "user": str(user or ""),
    }
    with _LOCK:
        items = _read()
        if len(items) >= MAX_ITEMS:
            raise RuntimeError("Pending writes queue is full")
        items.append(item)
        _write(items)
    return item


def pending() -> list[dict]:
    with _LOCK:
        return _read()


def count() -> int:
    return len(pending())


def target_id(item: dict) -> str:
    rid = item["data"].get("id") if item["action"] == "INSERT" else item.get("row_id")
    return cache_store.normalize_id(rid)


def remove(qid: str) -> None:
    with _LOCK:
        _write([i for i in _read() if i.get("qid") != qid])


def clear() -> None:
    with _LOCK:
        _write([])


def mark_failed(qid: str, error: str) -> None:
    with _LOCK:
        items = _read()
        for i in items:
            if i.get("qid") == qid:
                i["attempts"] = int(i.get("attempts") or 0) + 1
                i["error"] = str(error)[:300]
                i["last_try"] = time.time()
        _write(items)


def flush(apply_fn) -> dict:
    """Replay queued writes in order via ``apply_fn(item) -> bool``.

    Stops at the first failure so later edits never land before earlier ones.
    """
    # Only one Streamlit session may replay a snapshot. Keep enqueue available
    # while waiting for Sheets, including edits to the row being replayed.
    with _FLUSH_LOCK:
        return _flush(apply_fn)


def _flush(apply_fn) -> dict:
    done = 0
    failed = None
    for item in pending():
        try:
            ok = bool(apply_fn(item))
            err = "" if ok else "write returned False"
        except Exception as e:  # noqa: BLE001
            ok, err = False, str(e) or type(e).__name__
        try:
            if not ok:
                mark_failed(item["qid"], err)
                failed = err
                break
            remove(item["qid"])
            done += 1
        except OSError as exc:
            failed = f"本機待同步資料更新失敗：{exc}"
            break
    return {"done": done, "failed": failed, "left": count()}


def describe(item: dict) -> str:
    action = {"INSERT": "新增", "UPDATE": "修改", "DELETE": "刪除", "USER_FIELD": "個人設定"}.get(
        str(item.get("action")), str(item.get("action"))
    )
    who = item.get("user") or (item.get("data") or {}).get("username") or ""
    rid = item.get("row_id") or (item.get("data") or {}).get("id") or ""
    bits = [action, str(item.get("sheet") or "")]
    if rid:
        bits.append(f"#{rid}")
    if who:
        bits.append(f"（{who}）")
    return " ".join(bits)
