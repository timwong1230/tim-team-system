"""Private customer workspace. Each mutation and its retry receipt commit together."""

import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from tt_core.constants import (
    RECRUIT_ACTIVITY_TYPES, RECRUIT_STAGES, SALES_ACTIVITY_TYPES, SALES_STAGES,
    TEMPLATE_FACTFIND, TRACK_RECRUIT, TRACK_SALES,
)

from .auth import current_user
from .db import connection


class _CaseRoute(APIRoute):
    """Don't echo private request bodies in FastAPI validation errors."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                field = exc.errors()[0]["loc"][-1]
                message = {
                    "fyc": "FYC 請填寫非負數，最多 14 位整數同兩位小數。",
                    "operation_id": "操作編號無效，請重新整理再試。",
                    "version": "個案版本無效，請重新整理再試。",
                    "year": "請填寫有效年份。",
                    "quarter": "季度請揀 Q1 至 Q4。",
                    "recruit_category": "招募類別請揀 Organic、IRP 或 MCV。",
                }.get(field, "個案資料格式有誤，請檢查後再試。")
                raise HTTPException(422, message) from None

        return handle


router = APIRouter(route_class=_CaseRoute)
User = Annotated[dict, Depends(current_user)]
CaseId = Annotated[str, Path(pattern=r"^[^\x00]+$")]
Version = Annotated[int, Field(strict=True, ge=1)]

STAGES = {TRACK_SALES: SALES_STAGES, TRACK_RECRUIT: RECRUIT_STAGES}
ACTIVITIES = {TRACK_SALES: SALES_ACTIVITY_TYPES, TRACK_RECRUIT: RECRUIT_ACTIVITY_TYPES}
# Same scores as tt_core.data._act_points, without importing the Sheets/Streamlit stack.
POINTS = dict(zip(SALES_ACTIVITY_TYPES, (1, 2, 5), strict=True))
POINTS.update(zip(RECRUIT_ACTIVITY_TYPES, (2, 3, 8), strict=True))
UNSCORED = {"已發送資料", "未能聯絡", "已約下次見面", "改期", "暫停跟進", "完成提醒"}


def _calendar_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise HTTPException(422, "日期請用 YYYY-MM-DD 格式。")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, "請填寫有效日期。") from None


CalendarDate = Annotated[date, BeforeValidator(_calendar_date)]


class Operation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=50_000)
    operation_id: UUID

    @field_validator("*", mode="before")
    @classmethod
    def valid_text(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise HTTPException(422, "資料含有無效字元。")
        return value


class Details(Operation):
    year: Annotated[int, Field(strict=True, ge=1000, le=9999)] | None = None
    quarter: Annotated[int, Field(strict=True, ge=1, le=4)] | None = None
    recruit_category: Literal["", "Organic", "IRP", "MCV"] = ""
    factfind: str = ""
    coverage: str = ""
    proposal_url: str = Field(default="", max_length=4096)
    selling_products: str = ""

    @field_validator("proposal_url")
    @classmethod
    def https_only(cls, value):
        value = value.strip()
        if not value:
            return ""
        try:
            url = urlsplit(value)
            if (url.scheme == "https" and url.hostname and url.port != 0 and url.username is None
                    and not re.search(r"[\s\\\x00-\x1f]", value)):
                return value
        except ValueError:
            pass
        raise HTTPException(422, "請填寫完整 HTTPS 計劃書網址。")


def _number(value):
    if type(value) not in (int, float):
        raise HTTPException(422, "FYC 請填寫數字。")
    return value


Fyc = Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2), BeforeValidator(_number)]


class NewCase(Details):
    name: str = Field(max_length=200)
    customer_id: str | None = None
    track: str
    stage: str
    fyc: Fyc
    next_action: str
    next_date: CalendarDate | None


class EditCase(Details):
    version: Version
    fyc: Fyc = Decimal(0)


class Event(Operation):
    version: Version
    stage: str
    outcome: str
    act_date: CalendarDate
    next_action: str
    next_date: CalendarDate | None
    note: str


def _reserve(db, owner, kind, body, target=None):
    """Claim the owner's key before checking version, including on concurrent retries."""
    payload = [kind, target, body.model_dump(mode="json", exclude_unset=True)]
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    case_id = target or uuid4().hex
    key = (owner, body.operation_id)
    # The deferred FK allows reserving a new case ID before its INSERT.
    receipt = db.execute(
        """INSERT INTO m2_operations (owner, id, fingerprint, case_id) VALUES (%s,%s,%s,%s)
           ON CONFLICT (owner, id) DO NOTHING RETURNING case_id""",
        (*key, fingerprint, case_id),
    ).fetchone()
    if receipt:
        return case_id, False
    receipt = db.execute(
        "SELECT case_id, fingerprint FROM m2_operations WHERE owner=%s AND id=%s", key
    ).fetchone()
    if receipt["fingerprint"] != fingerprint:
        raise HTTPException(409, "操作編號已用喺另一項操作，請重新整理。")
    return receipt["case_id"], True


def _lock_case(db, owner, case_id, version):
    row = db.execute(
        "SELECT track, version FROM m2_cases WHERE owner=%s AND case_id=%s FOR UPDATE",
        (owner, case_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "搵唔到個案。")
    if row["version"] != version:
        raise HTTPException(409, "個案已更新，請重新整理再試。")
    return row["track"]


def _check_stage(track, stage):
    if stage not in STAGES.get(track, ()):
        raise HTTPException(422, "請選擇同軌道相符嘅階段。")


def _check_category(track, category):
    if category and track != TRACK_RECRUIT:
        raise HTTPException(422, "只有招募個案可以填寫招募類別。")


@router.get("/factfind-template")
def factfind_template(user: User):
    return {"template": TEMPLATE_FACTFIND}


@router.get("/checkins")
def checkins(user: User, year: Annotated[int | None, Query(ge=1, le=9999)] = None,
             quarter: Annotated[int | None, Query(ge=1, le=4)] = None,
             offset: Annotated[int, Query(ge=0, le=2147483647)] = 0):
    """Private scored activity feed, including historic rows without a case."""
    owner = user["username"]
    with connection() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        periods = db.execute(
            """SELECT extract(year FROM act_date)::int AS year,
                      extract(quarter FROM act_date)::int AS quarter,
                      count(*) AS total, sum(points) AS points
               FROM m2_events WHERE owner=%s AND points IS NOT NULL GROUP BY 1, 2""",
            (owner,),
        ).fetchall()
        items = db.execute(
            """SELECT e.id, e.case_id, c.name, e.act_date, e.outcome, e.points, e.note
               FROM m2_events e LEFT JOIN m2_cases c USING (owner, case_id)
               WHERE e.owner=%(owner)s AND e.points IS NOT NULL
                 AND (%(year)s::int IS NULL OR extract(year FROM e.act_date)=%(year)s)
                 AND (%(quarter)s::int IS NULL OR extract(quarter FROM e.act_date)=%(quarter)s)
               ORDER BY e.act_date DESC, e.created_at DESC, e.id DESC LIMIT 20 OFFSET %(offset)s""",
            {"owner": owner, "year": year, "quarter": quarter, "offset": offset},
        ).fetchall()
        selected = [p for p in periods if (not year or p["year"] == year)
                    and (not quarter or p["quarter"] == quarter)]
        return {
            "years": sorted({p["year"] for p in periods}, reverse=True),
            "total": sum(p["total"] for p in selected),
            "points": sum(p["points"] for p in selected),
            "items": items,
        }


@router.get("/cases")
def list_cases(user: User):
    with connection() as db:
        rows = db.execute(
            """SELECT case_id, customer_id, name, track, stage, status, fyc, next_action,
                      next_date, updated_at, version, year, quarter, recruit_category
               FROM m2_cases WHERE owner=%s ORDER BY updated_at DESC NULLS LAST, case_id""",
            (user["username"],),
        ).fetchall()
        # Keep the existing summary shape for cases without prospect metadata.
        for row in rows:
            if not (row["year"] or row["quarter"] or row["recruit_category"]):
                del row["year"], row["quarter"], row["recruit_category"]
        return rows


@router.get("/cases/{case_id}")
def get_case(case_id: CaseId, user: User):
    with connection() as db:
        # Fetch details and the cross-case timeline from the same snapshot.
        row = db.execute(
            """SELECT c.*, COALESCE((
                   SELECT jsonb_agg(e ORDER BY e.act_date DESC, e.created_at DESC, e.id DESC)
                   FROM m2_cases sibling JOIN m2_events e USING (owner, case_id)
                   WHERE sibling.owner=c.owner AND sibling.customer_id=c.customer_id
               ), '[]'::jsonb) AS events
               FROM m2_cases c WHERE c.owner=%s AND c.case_id=%s""",
            (user["username"], case_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "搵唔到個案。")
        if row["selling_products"].lstrip().startswith("{"):
            from tt_core.commission import PRODUCT_BY_KEY, normalize_others, products_summary
            try:
                data = json.loads(row["selling_products"])
                others = data.pop("_other", [])
                if (data.keys() <= PRODUCT_BY_KEY.keys() and isinstance(others, list)
                        and len(normalize_others(others)) == len(others)):
                    row["product_summary"] = products_summary(data, others=others)
            except (TypeError, ValueError):
                pass  # Free-text notes remain editable as originally entered.
        return row


@router.post("/cases")
def create_case(body: NewCase, user: User):
    owner = user["username"]
    _check_stage(body.track, body.stage)
    _check_category(body.track, body.recruit_category)
    if not body.name.strip():
        raise HTTPException(422, "請填寫客戶名稱。")
    if bool(body.next_action.strip()) != bool(body.next_date):
        raise HTTPException(422, "請一併填寫下一步同跟進日期。")
    with connection() as db:
        case_id, replay = _reserve(db, owner, "create", body)
        if replay:
            return {"case_id": case_id}
        if body.customer_id is not None and not db.execute(
            "SELECT 1 FROM m2_cases WHERE owner=%s AND customer_id=%s LIMIT 1",
            (owner, body.customer_id),
        ).fetchone():
            raise HTTPException(404, "搵唔到客戶。")
        db.execute(
            """INSERT INTO m2_cases (owner, case_id, customer_id, name, track, stage, fyc,
                                     next_action, next_date, factfind, coverage, proposal_url, selling_products,
                                     year, quarter, recruit_category)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (owner, case_id, body.customer_id or uuid4().hex, body.name.strip(), body.track,
             body.stage, body.fyc, body.next_action.strip(), body.next_date, body.factfind,
             body.coverage, body.proposal_url, body.selling_products,
             body.year, body.quarter, body.recruit_category),
        )
        return {"case_id": case_id}


@router.patch("/cases/{case_id}")
def edit_case(case_id: CaseId, body: EditCase, user: User):
    owner = user["username"]
    changes = body.model_dump(exclude_unset=True, exclude={"operation_id", "version"})
    if not changes:
        raise HTTPException(422, "請填寫要更新嘅資料。")
    with connection() as db:
        _, replay = _reserve(db, owner, "edit", body, case_id)
        if not replay:
            track = _lock_case(db, owner, case_id, body.version)
            _check_category(track, body.recruit_category)
            db.execute(
                """UPDATE m2_cases SET version=version+1, updated_at=now(),
                       fyc=COALESCE(%s, fyc), factfind=COALESCE(%s, factfind),
                       coverage=COALESCE(%s, coverage), proposal_url=COALESCE(%s, proposal_url),
                       selling_products=COALESCE(%s, selling_products),
                       year=CASE WHEN %s THEN %s ELSE year END,
                       quarter=CASE WHEN %s THEN %s ELSE quarter END,
                       recruit_category=COALESCE(%s, recruit_category)
                   WHERE owner=%s AND case_id=%s""",
                (changes.get("fyc"), changes.get("factfind"), changes.get("coverage"),
                 changes.get("proposal_url"), changes.get("selling_products"),
                 "year" in changes, body.year, "quarter" in changes, body.quarter,
                 changes.get("recruit_category"), owner, case_id),
            )
        return {"case_id": case_id}


@router.post("/cases/{case_id}/events")
def add_event(case_id: CaseId, body: Event, user: User):
    owner = user["username"]
    with connection() as db:
        _, replay = _reserve(db, owner, "event", body, case_id)
        if replay:
            return {"case_id": case_id}
        track = _lock_case(db, owner, case_id, body.version)
        _check_stage(track, body.stage)
        types = ACTIVITIES[track]
        if body.outcome not in types and body.outcome not in UNSCORED:
            raise HTTPException(422, "請選擇同軌道相符嘅跟進結果。")
        if body.act_date > datetime.now(ZoneInfo("Asia/Hong_Kong")).date():
            raise HTTPException(422, "活動日期唔可以遲過香港今日。")
        status = {"暫停跟進": "paused", "完成提醒": "done", types[-1]: "won"}.get(body.outcome, "open")
        action, due = "", None
        if status == "open":
            action, due = body.next_action.strip(), body.next_date
            if not action or not due:
                raise HTTPException(422, "請填寫下一步同跟進日期。")
            if due < body.act_date:
                raise HTTPException(422, "跟進日期唔可以早過活動日期。")
        db.execute(
            """UPDATE m2_cases SET stage=%s, status=%s, next_action=%s, next_date=%s,
                                   version=version+1, updated_at=now()
               WHERE owner=%s AND case_id=%s""",
            (body.stage, status, action, due, owner, case_id),
        )
        db.execute(
            """INSERT INTO m2_events (owner, id, case_id, act_date, outcome, points, stage,
                                      next_action, next_date, note)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (owner, uuid4().hex, case_id, body.act_date, body.outcome, POINTS.get(body.outcome),
             body.stage, action, due, body.note),
        )
        return {"case_id": case_id}
