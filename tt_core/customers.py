"""Customer / case identities shared by check-in, prospects and the pipeline.

Legacy rows get *different* stable references, never a guess based on a name.
Only the owner can deliberately associate an unlinked row with a known case.
"""
from __future__ import annotations

from uuid import NAMESPACE_URL, uuid4, uuid5

import pandas as pd

from tt_core.cache_store import normalize_id
from tt_core.constants import TRACK_RECRUIT, TRACK_SALES
from tt_core.db import read_data, run_query_gs


def new_id() -> str:
    return uuid4().hex


def text(value) -> str:
    return "" if pd.isna(value) else str(value).strip()


def identity(row, sheet="followups") -> tuple[str, str]:
    rid = normalize_id(row.get("id"))
    if not rid or not text(row.get("username")):
        raise ValueError("紀錄缺少編號或負責同事，請先核對資料。")
    seed = f"m2/{sheet}/{row['username']}/{rid}"
    return tuple(text(row.get(k)) or uuid5(NAMESPACE_URL, f"{seed}/{k}").hex
                 for k in ("customer_id", "case_id"))


def _owned(sheet, owner):
    frame = read_data(sheet)
    if frame.empty:
        return frame
    if owner is not None:
        frame = frame[frame["username"].eq(owner)]
    valid = frame["id"].map(normalize_id).astype(bool) & frame["username"].map(text).ne("")
    return frame[valid].copy()


def owned_row(owner, sheet, rid):
    if not owner:
        raise ValueError("請先登入。")
    rows = _owned(sheet, owner)
    if not rows.empty:
        found = rows[rows["id"].map(normalize_id).eq(normalize_id(rid))]
        if len(found) == 1:
            return found.iloc[0]
    raise ValueError("搵唔到唯一一筆屬於你嘅紀錄，請重新整理。")


def case_index(owner: str | None) -> pd.DataFrame:
    """A projection without private notes. None is for the Leader pipeline only."""
    cols = ["username", "customer_id", "case_id", "name", "track", "stage", "fyc",
            "next_date", "updated_at", "status", "prospect_id", "followup_id", "year", "quarter"]
    cases = {}
    for sheet in ("prospects", "followups"):
        frame = _owned(sheet, owner)
        if frame.empty:
            continue
        if sheet == "followups":
            frame["_at"] = pd.to_datetime(frame["updated_at"].replace("", pd.NA).fillna(frame["created_at"]),
                                          errors="coerce", format="mixed")
            # Prefer an outstanding action over older or superseded history.
            frame["_open"] = frame["status"].map(text).str.lower().eq("open")
            frame = frame.sort_values(["_open", "_at"], na_position="first", kind="stable")
        for r in frame.to_dict("records"):
            cid, case = identity(r, sheet)
            username = text(r["username"])
            key = (username, cid, case)
            entry = cases.setdefault(key, dict.fromkeys(cols, ""))
            entry.update(username=username, customer_id=cid, case_id=case,
                         updated_at=text(r.get("updated_at")) or text(r.get("created_at")))
            if sheet == "prospects":
                entry.update(name=text(r["name"]), prospect_id=normalize_id(r["id"]),
                             year=text(r.get("year")), quarter=text(r.get("quarter")),
                             track=TRACK_SALES if r.get("list_type") == "sales" else TRACK_RECRUIT,
                             fyc=r.get("fyc"), status="open")
            else:
                entry.update(name=entry["name"] or text(r["person"]), track=text(r["track"]),
                             stage=text(r["stage"]), next_date=r.get("next_date"),
                             status=text(r["status"]).lower(), followup_id=normalize_id(r["id"]))
    result = pd.DataFrame(cases.values(), columns=cols)
    for col in ("next_date", "updated_at"):
        result[col] = pd.to_datetime(result[col], errors="coerce", format="mixed")
    result["fyc"] = pd.to_numeric(result["fyc"], errors="coerce").fillna(0.0)
    if owner is None:
        result["name"] = ""
    return result


def find_case(owner, customer_id, case_id):
    rows = case_index(owner)
    found = rows[rows["customer_id"].eq(customer_id) & rows["case_id"].eq(case_id)]
    if not owner or len(found) != 1:
        raise ValueError("個案不存在或唔屬於你。")
    return found.iloc[0]


def history(owner, customer_id):
    """Owner-only: include every case under the customer, not namesakes."""
    if not owner or not customer_id:
        raise ValueError("請選擇個人客戶。")
    result = {}
    for sheet in ("prospects", "followups", "activities"):
        rows = _owned(sheet, owner)
        if not rows.empty:
            linked = rows["customer_id"].map(text)
            keep = linked.eq(customer_id)
            if sheet != "activities":
                keep |= linked.eq("")
            rows = rows[keep]
        records = []
        for row in rows.to_dict("records"):
            cid, case = identity(row, sheet)
            if cid == customer_id:
                records.append({**row, "case_id": case})
        result[sheet] = records
    return result


def unlinked(owner, sheet):
    if not owner or sheet not in ("activities", "followups"):
        raise ValueError("唔支援呢類紀錄。")
    return [r for r in _owned(sheet, owner).to_dict("records")
            if not text(r.get("customer_id")) and not text(r.get("case_id"))]


def link_legacy(owner, sheet, rid, customer_id, case_id):
    target = find_case(owner, customer_id, case_id)
    if sheet not in ("activities", "followups"):
        raise ValueError("唔支援呢類紀錄。")
    row = owned_row(owner, sheet, rid)
    if text(row.get("customer_id")) or text(row.get("case_id")):
        raise ValueError("已配對嘅紀錄不可重複連結。")
    if sheet == "followups":
        if not target.prospect_id or row["track"] != target.track:
            raise ValueError("請選擇同一軌道嘅準客戶個案。")
        if target.followup_id and row["status"] == "open":
            raise ValueError("目標個案已有跟進紀錄，請另開個案。")
    return run_query_gs("UPDATE", sheet, {"customer_id": customer_id, "case_id": case_id}, row_id=rid)


def resolve_checkin(owner, track, *, customer_id="", case_id="", followup_id="", operation_id=""):
    """Resolve a single selected reminder. No link = a new, independent case."""
    if followup_id:
        row = owned_row(owner, "followups", followup_id)
        if text(row["status"]).lower() != "open" or row["track"] != track:
            raise ValueError("跟進已更新或軌道不符，請重新選擇。")
        ids = identity(row)
        if case_id and ids != (customer_id, case_id):
            raise ValueError("個案編號不符。")
        return ids
    if case_id:
        selected = find_case(owner, customer_id, case_id)
        if selected.track != track or (selected.status == "open" and selected.followup_id):
            raise ValueError("請從原有跟進事項記錄結果。")
    elif customer_id and not case_index(owner)["customer_id"].eq(customer_id).any():
        raise ValueError("未能確認客戶。")
    seed = operation_id or new_id()
    return (customer_id or uuid5(NAMESPACE_URL, f"customer/{seed}").hex,
            case_id or uuid5(NAMESPACE_URL, f"case/{seed}").hex)
