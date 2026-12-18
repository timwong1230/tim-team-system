"""In-force client book from FWD portal uploads. Members own their book."""

from __future__ import annotations

import base64
import json
from datetime import date, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictBool

from tt_core import client_book as book
from tt_core.client_pdf import build_lifesaver_pdf
from tt_core.whatsapp_share import wa_me_url

from .auth import current_user
from .db import connection

router = APIRouter(prefix="/book", dependencies=[Depends(current_user)])
HK = ZoneInfo("Asia/Hong_Kong")
MAX_BYTES = 8 * 1024 * 1024
STALE = "預覽已過期，請重新上傳。"


class PreviewBody(BaseModel, extra="forbid"):
    filename: str = Field(default="", max_length=255)
    content: str = Field(min_length=1, max_length=4 * ((MAX_BYTES + 2) // 3))


class ConfirmBody(BaseModel, extra="forbid"):
    token: UUID
    confirm: StrictBool


def today() -> date:
    return datetime.now(HK).date()


def member(user=Depends(current_user)):
    if user["role"] == "Guest":
        raise HTTPException(403, "訪客唔可以使用客戶保單冊。")
    return user


Member = Annotated[dict, Depends(member)]


def decode_upload(content: str, filename: str) -> bytes:
    try:
        raw = base64.b64decode(content, validate=True)
    except Exception as exc:
        raise HTTPException(422, "檔案讀取失敗，請重新選擇。") from exc
    if not 0 < len(raw) <= MAX_BYTES:
        raise HTTPException(422, "請使用非空白、8 MB 以內嘅 CSV。")
    if filename and not filename.lower().endswith(".csv"):
        raise HTTPException(422, "請上傳 portal 匯出嘅 CSV。")
    return raw


def load_person(db, owner: str, person_key: str):
    person = db.execute(
        "SELECT * FROM m2_book_people WHERE owner=%s AND person_key=%s",
        (owner, person_key),
    ).fetchone()
    if not person:
        raise HTTPException(404, "搵唔到呢位客戶。")
    covers = db.execute(
        """SELECT * FROM m2_book_covers
           WHERE owner=%s AND person_key=%s
           ORDER BY policy_no, benefit_seq""",
        (owner, person_key),
    ).fetchall()
    return person, covers


def serialize_person(row) -> dict:
    dob = row["dob"].isoformat() if row.get("dob") else None
    name_zh = row.get("name_zh") or ""
    name_en = row.get("name_en") or ""
    return {
        "person_key": row["person_key"],
        "name_zh": name_zh,
        "name_en": name_en,
        "display_name": name_zh or name_en,
        "gender": row.get("gender") or "",
        "dob": dob,
        "phone": row.get("phone") or "",
        "email": row.get("email") or "",
    }


def serialize_cover(row) -> dict:
    def d(key):
        value = row.get(key)
        return value.isoformat() if value else None

    return {
        "cover_id": row["cover_id"],
        "person_key": row["person_key"],
        "agent_code": row.get("agent_code") or "",
        "agent_name": row.get("agent_name") or "",
        "relation": row.get("relation") or "",
        "policy_no": row["policy_no"],
        "old_policy_no": row.get("old_policy_no") or "",
        "policy_status": row.get("policy_status") or "",
        "benefit_status": row.get("benefit_status") or "",
        "benefit_seq": row.get("benefit_seq") or "1",
        "benefit_name": row["benefit_name"],
        "pillar": row.get("pillar") or "其他",
        "insured_name": row.get("insured_name") or "",
        "currency": row.get("currency") or "",
        "premium": float(row.get("premium") or 0),
        "premium_due": d("premium_due"),
        "anniversary": d("anniversary"),
        "maturity": d("maturity"),
        "payment_cycle": row.get("payment_cycle") or "",
        "effective_date": d("effective_date"),
        "issue_date": d("issue_date"),
        "cool_off": d("cool_off"),
        "premium_holiday": row.get("premium_holiday") or "",
        "apl": row.get("apl") or "",
        "loading": row.get("loading") or "",
        "direct_sell": row.get("direct_sell") or "",
        "company": row.get("company") or "FWD",
    }


@router.get("")
def overview(user: Member):
    owner = user["username"]
    with connection() as db:
        people = [serialize_person(r) for r in db.execute(
            "SELECT * FROM m2_book_people WHERE owner=%s ORDER BY name_zh, name_en",
            (owner,),
        ).fetchall()]
        covers = [serialize_cover(r) for r in db.execute(
            "SELECT * FROM m2_book_covers WHERE owner=%s", (owner,),
        ).fetchall()]
        history = db.execute(
            """SELECT id, imported_at, filename, person_count, cover_count, policy_count
               FROM m2_book_log WHERE owner=%s ORDER BY imported_at DESC LIMIT 8""",
            (owner,),
        ).fetchall()
    summary = book.summarize_book(people, covers, today())
    return {
        "today": today().isoformat(),
        "people": [
            {
                **p,
                "policy_count": len({c["policy_no"] for c in covers if c["person_key"] == p["person_key"]}),
                "upsell": book.upsell_opportunities(
                    [c for c in covers if c["person_key"] == p["person_key"]]
                ),
                "birthday_today": book.birthday_today(p, today()),
            }
            for p in people
        ],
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
                    "whatsapp": book.whatsapp_birthday(p, agent=owner),
                    "wa_url": wa_me_url(book.whatsapp_birthday(p, agent=owner)),
                }
                for p in summary["birthdays_today"]
            ],
            "renewals": [
                {
                    **item,
                    "display_name": item["person"]["display_name"],
                    "person_key": item["person"]["person_key"],
                    "phone": item["person"].get("phone") or "",
                    "whatsapp": book.whatsapp_renewal(item["person"], item, agent=owner),
                    "wa_url": wa_me_url(
                        book.whatsapp_renewal(item["person"], item, agent=owner)
                    ),
                }
                for item in summary["renewals_30d"]
            ],
        },
        "history": [
            {
                "id": r["id"],
                "imported_at": r["imported_at"].astimezone(HK).isoformat(),
                "filename": r["filename"],
                "person_count": r["person_count"],
                "cover_count": r["cover_count"],
                "policy_count": r["policy_count"],
            }
            for r in history
        ],
    }


@router.post("/preview")
def preview(body: PreviewBody, user: Member):
    raw = decode_upload(body.content, body.filename)
    try:
        parsed = book.parse_portal_csv(raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    token = uuid4()
    expires = datetime.now(HK) + timedelta(minutes=20)
    with connection() as db:
        db.execute(
            """INSERT INTO m2_book_previews(owner, token, expires_at, filename, payload)
               VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT (owner) DO UPDATE SET
                 token=excluded.token, expires_at=excluded.expires_at,
                 filename=excluded.filename, payload=excluded.payload""",
            (user["username"], token, expires, body.filename[:255], Jsonb(parsed)),
        )
    return {
        "token": str(token),
        "filename": body.filename,
        "person_count": parsed["person_count"],
        "cover_count": parsed["cover_count"],
        "policy_count": parsed["policy_count"],
        "skipped": parsed["skipped"],
        "agent_codes": parsed["agent_codes"],
        "sample": parsed["people"][:5],
    }


@router.post("/confirm")
def confirm(body: ConfirmBody, user: Member):
    if not body.confirm:
        raise HTTPException(422, "請確認後再匯入。")
    owner = user["username"]
    with connection() as db:
        row = db.execute(
            "SELECT * FROM m2_book_previews WHERE owner=%s AND token=%s",
            (owner, body.token),
        ).fetchone()
        if not row or row["expires_at"] < datetime.now(HK):
            raise HTTPException(409, STALE)
        payload = row["payload"]
        if isinstance(payload, str):
            payload = json.loads(payload)
        batch = uuid4()
        db.execute("DELETE FROM m2_book_covers WHERE owner=%s", (owner,))
        db.execute("DELETE FROM m2_book_people WHERE owner=%s", (owner,))
        for person in payload["people"]:
            dob = person.get("dob")
            db.execute(
                """INSERT INTO m2_book_people
                   (owner, person_key, name_zh, name_en, gender, dob, phone, email)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    owner, person["person_key"], person.get("name_zh") or "",
                    person.get("name_en") or "", person.get("gender") or "",
                    dob, person.get("phone") or "", person.get("email") or "",
                ),
            )
        for cover in payload["covers"]:
            db.execute(
                """INSERT INTO m2_book_covers (
                    owner, cover_id, person_key, agent_code, agent_name, relation,
                    policy_no, old_policy_no, policy_status, benefit_status, benefit_seq,
                    benefit_name, pillar, insured_name, currency, premium, premium_due,
                    anniversary, maturity, payment_cycle, effective_date, issue_date,
                    cool_off, premium_holiday, apl, loading, direct_sell, company, batch_id
                ) VALUES (
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                )""",
                (
                    owner, cover["cover_id"], cover["person_key"],
                    cover.get("agent_code") or "", cover.get("agent_name") or "",
                    cover.get("relation") or "", cover["policy_no"],
                    cover.get("old_policy_no") or "", cover.get("policy_status") or "",
                    cover.get("benefit_status") or "", cover.get("benefit_seq") or "1",
                    cover["benefit_name"], cover.get("pillar") or "其他",
                    cover.get("insured_name") or "", cover.get("currency") or "",
                    cover.get("premium") or 0, cover.get("premium_due"),
                    cover.get("anniversary"), cover.get("maturity"),
                    cover.get("payment_cycle") or "", cover.get("effective_date"),
                    cover.get("issue_date"), cover.get("cool_off"),
                    cover.get("premium_holiday") or "", cover.get("apl") or "",
                    cover.get("loading") or "", cover.get("direct_sell") or "",
                    cover.get("company") or "FWD", batch,
                ),
            )
        db.execute(
            """INSERT INTO m2_book_log
               (owner, batch_id, filename, person_count, cover_count, policy_count)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (
                owner, batch, row["filename"], payload["person_count"],
                payload["cover_count"], payload["policy_count"],
            ),
        )
        db.execute("DELETE FROM m2_book_previews WHERE owner=%s", (owner,))
        entry = db.execute(
            """SELECT id, imported_at, filename, person_count, cover_count, policy_count
               FROM m2_book_log WHERE owner=%s ORDER BY id DESC LIMIT 1""",
            (owner,),
        ).fetchone()
    return {
        "id": entry["id"],
        "imported_at": entry["imported_at"].astimezone(HK).isoformat(),
        "filename": entry["filename"],
        "person_count": entry["person_count"],
        "cover_count": entry["cover_count"],
        "policy_count": entry["policy_count"],
    }


@router.get("/people/{person_key}")
def person_detail(person_key: str, user: Member):
    with connection() as db:
        person, covers = load_person(db, user["username"], person_key)
    person_s = serialize_person(person)
    covers_s = [serialize_cover(c) for c in covers]
    missing = book.upsell_opportunities(covers_s)
    renewals = book.renewals_due(covers_s, today())
    return {
        "person": person_s,
        "covers": covers_s,
        "policies": book.group_policies(covers_s),
        "pillars": book.pillars_for_covers(covers_s),
        "upsell": missing,
        "renewals": renewals,
        "birthday_today": book.birthday_today(person_s, today()),
        "whatsapp": {
            "birthday": {
                "text": book.whatsapp_birthday(person_s, agent=user["username"]),
                "url": wa_me_url(book.whatsapp_birthday(person_s, agent=user["username"])),
            },
            "upsell": {
                "text": book.whatsapp_upsell(person_s, missing, agent=user["username"]),
                "url": wa_me_url(book.whatsapp_upsell(person_s, missing, agent=user["username"])),
            } if missing else None,
            "renewals": [
                {
                    "policy_no": r["policy_no"],
                    "text": book.whatsapp_renewal(person_s, r, agent=user["username"]),
                    "url": wa_me_url(book.whatsapp_renewal(person_s, r, agent=user["username"])),
                }
                for r in renewals
            ],
        },
    }


@router.post("/people/{person_key}/lifesaver.pdf")
def lifesaver_pdf(person_key: str, user: Member):
    with connection() as db:
        person, covers = load_person(db, user["username"], person_key)
    person_s = serialize_person(person)
    covers_s = [serialize_cover(c) for c in covers]
    missing = book.upsell_opportunities(covers_s)
    pdf = build_lifesaver_pdf(
        person=person_s,
        policies=book.group_policies(covers_s),
        pillars=book.pillars_for_covers(covers_s),
        upsell=missing,
        agent=user["username"],
    )
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="lifesaver.pdf"',
            "Cache-Control": "private, no-store",
        },
    )
