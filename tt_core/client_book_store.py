"""Streamlit Sheets persistence for the FWD portal client book.

Each advisor owns their rows (username). Import replaces that owner's book.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from tt_core import cache_store
from tt_core.db import ensure_headers, get_sheet, read_data, soft_invalidate
from tt_core.whatsapp_share import wa_me_url
from tt_core.client_book import (
    birthday_today,
    group_policies,
    pillars_for_covers,
    renewals_due,
    summarize_book,
    upsell_opportunities,
    whatsapp_birthday,
    whatsapp_renewal,
    whatsapp_upsell,
)

HK = ZoneInfo("Asia/Hong_Kong")
PEOPLE = "book_people"
COVERS = "book_covers"
LOG = "book_log"


def _today() -> dt.date:
    return dt.datetime.now(HK).date()


def _as_str(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def people_df(username: str | None = None) -> pd.DataFrame:
    df = read_data(PEOPLE)
    if df is None or df.empty:
        return pd.DataFrame()
    if username:
        df = df[df["username"].astype(str) == str(username)]
    return df.copy()


def covers_df(username: str | None = None) -> pd.DataFrame:
    df = read_data(COVERS)
    if df is None or df.empty:
        return pd.DataFrame()
    if username:
        df = df[df["username"].astype(str) == str(username)]
    return df.copy()


def log_df(username: str | None = None) -> pd.DataFrame:
    df = read_data(LOG)
    if df is None or df.empty:
        return pd.DataFrame()
    if username:
        df = df[df["username"].astype(str) == str(username)]
    return df.copy()


def _row_to_person(row: pd.Series) -> dict[str, Any]:
    name_zh = _as_str(row.get("name_zh"))
    name_en = _as_str(row.get("name_en"))
    dob = _as_str(row.get("dob"))[:10] or None
    return {
        "person_key": _as_str(row.get("person_key")),
        "name_zh": name_zh,
        "name_en": name_en,
        "display_name": name_zh or name_en,
        "gender": _as_str(row.get("gender")),
        "dob": dob,
        "phone": _as_str(row.get("phone")),
        "email": _as_str(row.get("email")),
    }


def _row_to_cover(row: pd.Series) -> dict[str, Any]:
    def d(key: str) -> str | None:
        text = _as_str(row.get(key))[:10]
        return text or None

    try:
        premium = float(row.get("premium") or 0)
    except (TypeError, ValueError):
        premium = 0.0
    return {
        "cover_id": _as_str(row.get("cover_id")),
        "person_key": _as_str(row.get("person_key")),
        "agent_code": _as_str(row.get("agent_code")),
        "agent_name": _as_str(row.get("agent_name")),
        "relation": _as_str(row.get("relation")),
        "policy_no": _as_str(row.get("policy_no")),
        "old_policy_no": _as_str(row.get("old_policy_no")),
        "policy_status": _as_str(row.get("policy_status")),
        "benefit_status": _as_str(row.get("benefit_status")),
        "benefit_seq": _as_str(row.get("benefit_seq")) or "1",
        "benefit_name": _as_str(row.get("benefit_name")),
        "pillar": _as_str(row.get("pillar")) or "其他",
        "insured_name": _as_str(row.get("insured_name")),
        "currency": _as_str(row.get("currency")),
        "premium": premium,
        "premium_due": d("premium_due"),
        "anniversary": d("anniversary"),
        "maturity": d("maturity"),
        "payment_cycle": _as_str(row.get("payment_cycle")),
        "effective_date": d("effective_date"),
        "issue_date": d("issue_date"),
        "cool_off": d("cool_off"),
        "premium_holiday": _as_str(row.get("premium_holiday")),
        "apl": _as_str(row.get("apl")),
        "loading": _as_str(row.get("loading")),
        "direct_sell": _as_str(row.get("direct_sell")),
        "company": _as_str(row.get("company")) or "FWD",
    }


def load_book(username: str) -> tuple[list[dict], list[dict]]:
    people = [_row_to_person(r) for _, r in people_df(username).iterrows()]
    covers = [_row_to_cover(r) for _, r in covers_df(username).iterrows()]
    return people, covers


def overview(username: str) -> dict[str, Any]:
    people, covers = load_book(username)
    summary = summarize_book(people, covers, _today())
    by_person = {}
    for c in covers:
        by_person.setdefault(c["person_key"], []).append(c)
    listed = []
    for p in people:
        own = by_person.get(p["person_key"]) or []
        listed.append({
            **p,
            "policy_count": len({c["policy_no"] for c in own}),
            "upsell": upsell_opportunities(own),
            "birthday_today": birthday_today(p, _today()),
        })
    history = []
    logs = log_df(username)
    if not logs.empty:
        logs = logs.sort_values("imported_at", ascending=False).head(8)
        for _, row in logs.iterrows():
            history.append({
                "imported_at": _as_str(row.get("imported_at")),
                "filename": _as_str(row.get("filename")),
                "person_count": int(float(row.get("person_count") or 0)),
                "cover_count": int(float(row.get("cover_count") or 0)),
                "policy_count": int(float(row.get("policy_count") or 0)),
            })
    return {
        "today": _today().isoformat(),
        "people": listed,
        "summary": {
            "person_count": summary["person_count"],
            "cover_count": summary["cover_count"],
            "policy_count": summary["policy_count"],
            "birthdays_today": len(summary["birthdays_today"]),
            "renewals_30d": len(summary["renewals_30d"]),
            "upsell_count": summary["upsell_count"],
        },
        "reminders": {
            "birthdays": [
                {
                    **p,
                    "whatsapp": whatsapp_birthday(p, agent=username),
                    "wa_url": wa_me_url(whatsapp_birthday(p, agent=username)),
                }
                for p in summary["birthdays_today"]
            ],
            "renewals": [
                {
                    **item,
                    "display_name": item["person"]["display_name"],
                    "person_key": item["person"]["person_key"],
                    "phone": item["person"].get("phone") or "",
                    "whatsapp": whatsapp_renewal(item["person"], item, agent=username),
                    "wa_url": wa_me_url(
                        whatsapp_renewal(item["person"], item, agent=username)
                    ),
                }
                for item in summary["renewals_30d"]
            ],
        },
        "history": history,
    }


def person_detail(username: str, person_key: str) -> dict[str, Any] | None:
    people, covers = load_book(username)
    person = next((p for p in people if p["person_key"] == person_key), None)
    if not person:
        return None
    own = [c for c in covers if c["person_key"] == person_key]
    missing = upsell_opportunities(own)
    renewals = renewals_due(own, _today())
    return {
        "person": person,
        "covers": own,
        "policies": group_policies(own),
        "pillars": pillars_for_covers(own),
        "upsell": missing,
        "renewals": renewals,
        "birthday_today": birthday_today(person, _today()),
        "whatsapp": {
            "birthday": {
                "text": whatsapp_birthday(person, agent=username),
                "url": wa_me_url(whatsapp_birthday(person, agent=username)),
            },
            "upsell": {
                "text": whatsapp_upsell(person, missing, agent=username),
                "url": wa_me_url(whatsapp_upsell(person, missing, agent=username)),
            } if missing else None,
            "renewals": [
                {
                    "policy_no": r["policy_no"],
                    "text": whatsapp_renewal(person, r, agent=username),
                    "url": wa_me_url(whatsapp_renewal(person, r, agent=username)),
                }
                for r in renewals
            ],
        },
    }


def _rewrite_owner_sheet(sheet_name: str, username: str, rows: list[dict[str, Any]], columns: list[str]) -> None:
    """Keep other advisors' rows; replace this owner's block. Process-local lock via sheet writes."""
    ws = get_sheet(sheet_name)
    if not ws:
        raise RuntimeError("Sheets 連線失敗，未能寫入在保客戶。")
    ensure_headers(ws, sheet_name)
    values = ws.get_all_values() or []
    headers = list(values[0]) if values else list(columns)
    for col in columns:
        if col not in headers:
            headers.append(col)
            ws.update_cell(1, len(headers), col)
    owner_idx = headers.index("username") if "username" in headers else None
    kept: list[list[str]] = []
    for raw in values[1:]:
        padded = list(raw) + [""] * max(0, len(headers) - len(raw))
        padded = padded[: len(headers)]
        if owner_idx is not None and _as_str(padded[owner_idx]) == str(username):
            continue
        kept.append(padded)
    for row in rows:
        kept.append([_as_str(row.get(col)) for col in headers])
    # Clear body then write header + rows in one update.
    if ws.row_count > 1:
        ws.delete_rows(2, ws.row_count)
    payload = [headers] + kept
    ws.update(payload, "A1", value_input_option="RAW")
    soft_invalidate(sheet_name)
    cache_store.save_sheet(
        sheet_name,
        pd.DataFrame(kept, columns=headers) if kept else pd.DataFrame(columns=headers),
        source="sheets",
    )


def replace_book(
    username: str,
    *,
    people: list[dict[str, Any]],
    covers: list[dict[str, Any]],
    filename: str = "",
) -> dict[str, Any]:
    from tt_core.constants import SHEET_SCHEMAS

    now = dt.datetime.now(HK).strftime("%Y-%m-%d %H:%M:%S")
    people_rows = []
    for p in people:
        people_rows.append({
            "id": f"{username}:{p['person_key']}",
            "username": username,
            "person_key": p["person_key"],
            "name_zh": p.get("name_zh") or "",
            "name_en": p.get("name_en") or "",
            "gender": p.get("gender") or "",
            "dob": p.get("dob") or "",
            "phone": p.get("phone") or "",
            "email": p.get("email") or "",
            "updated_at": now,
        })
    cover_rows = []
    for c in covers:
        cover_rows.append({
            "id": f"{username}:{c['cover_id']}",
            "username": username,
            "cover_id": c["cover_id"],
            "person_key": c["person_key"],
            "agent_code": c.get("agent_code") or "",
            "agent_name": c.get("agent_name") or "",
            "relation": c.get("relation") or "",
            "policy_no": c["policy_no"],
            "old_policy_no": c.get("old_policy_no") or "",
            "policy_status": c.get("policy_status") or "",
            "benefit_status": c.get("benefit_status") or "",
            "benefit_seq": c.get("benefit_seq") or "1",
            "benefit_name": c["benefit_name"],
            "pillar": c.get("pillar") or "其他",
            "insured_name": c.get("insured_name") or "",
            "currency": c.get("currency") or "",
            "premium": f"{float(c.get('premium') or 0):.2f}",
            "premium_due": c.get("premium_due") or "",
            "anniversary": c.get("anniversary") or "",
            "maturity": c.get("maturity") or "",
            "payment_cycle": c.get("payment_cycle") or "",
            "effective_date": c.get("effective_date") or "",
            "issue_date": c.get("issue_date") or "",
            "cool_off": c.get("cool_off") or "",
            "premium_holiday": c.get("premium_holiday") or "",
            "apl": c.get("apl") or "",
            "loading": c.get("loading") or "",
            "direct_sell": c.get("direct_sell") or "",
            "company": c.get("company") or "FWD",
        })
    _rewrite_owner_sheet(PEOPLE, username, people_rows, SHEET_SCHEMAS[PEOPLE])
    _rewrite_owner_sheet(COVERS, username, cover_rows, SHEET_SCHEMAS[COVERS])

    policy_count = len({c["policy_no"] for c in covers})
    log_row = {
        "id": f"{username}:{now}",
        "username": username,
        "imported_at": now,
        "filename": filename or "",
        "person_count": str(len(people)),
        "cover_count": str(len(covers)),
        "policy_count": str(policy_count),
    }
    # Append-only log (don't wipe others).
    from tt_core.db import run_query_gs

    run_query_gs("INSERT", LOG, log_row)
    return {
        "imported_at": now,
        "filename": filename or "",
        "person_count": len(people),
        "cover_count": len(covers),
        "policy_count": policy_count,
    }
