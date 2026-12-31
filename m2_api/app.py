"""M+2 API behind the Next.js same-origin /api proxy."""

from dataclasses import asdict
from datetime import datetime, timedelta
import json
from typing import Annotated
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from pydantic import BaseModel, Field

from tt_core import coach_tim, commission, sales_insights as insights
from tt_core.constants import (
    IRIS_YTD_MONTH_KEY, MDRT_PROGRESS_MONTH_KEY, MDRT_TARGET, Q1_TARGET, WEEKLY_MIN_ACTS,
    is_roster_hidden,
)
from tt_core.weekly_report import is_checkin_challenge_skipped

from . import (accounts, auth, calculators, cases, client_book, intelligence,
               performance, proposals, reminders, reports, resources)
from .db import connection, lifespan

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
for feature in (auth, cases, accounts, performance, calculators, proposals,
                intelligence, reminders, reports, resources, client_book):
    app.include_router(feature.router, prefix="/api")
HK = ZoneInfo("Asia/Hong_Kong")


@app.middleware("http")
async def private_api(request: Request, call_next):
    # No CORS. Cross-site forms cannot supply our required custom header.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-m2") != "workspace":
        return JSONResponse({"detail": "請從 M+2 提交。"}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "請核對輸入資料。"}, 422)


@app.exception_handler(OperationalError)
async def unavailable(request, exc):
    return JSONResponse({"detail": "暫時連唔到資料庫，請稍後重試。"}, 503)


@app.get("/healthz")
def healthz():
    with connection() as db:
        db.execute("SELECT 1 FROM m2_users LIMIT 0")
    return {"status": "ok"}


def metrics(db, user, today):
    owner = user["username"]
    amounts = db.execute("""
        SELECT coalesce(max(amount) FILTER (WHERE month=%s),
                        sum(amount) FILTER (WHERE month LIKE %s), 0) AS ytd,
               coalesce(max(amount) FILTER (WHERE month=%s),0) AS mtd,
               coalesce(max(amount) FILTER (WHERE month=%s),0) AS mdrt
        FROM m2_fyc WHERE owner=%s
    """, (IRIS_YTD_MONTH_KEY, f"{today.year}-%", today.strftime("%Y-%m"),
          MDRT_PROGRESS_MONTH_KEY, owner)).fetchone()
    start = today - timedelta(days=today.weekday())
    counts = db.execute("""
        SELECT count(*) AS wk_count, coalesce(sum(points),0) AS wk_score
        FROM m2_events WHERE owner=%s AND points IS NOT NULL AND act_date BETWEEN %s AND %s
    """, (owner, start, today)).fetchone()
    ytd, mdrt = float(amounts["ytd"]), float(amounts["mdrt"])
    recruit = db.execute("SELECT recruit FROM m2_users WHERE username=%s", (owner,)).fetchone()
    return dict(**counts, **recruit, ytd_fyc=ytd, mtd_fyc=float(amounts["mtd"]),
                wk_min=WEEKLY_MIN_ACTS, wk_need=max(0, WEEKLY_MIN_ACTS-counts["wk_count"]),
                extra10_open=ytd >= Q1_TARGET, extra10_remaining=max(0, Q1_TARGET-ytd),
                mdrt_progress=mdrt, mdrt_target=MDRT_TARGET, mdrt_pct=100*mdrt/MDRT_TARGET,
                mdrt_remaining=max(0, MDRT_TARGET-mdrt))


def agenda(db, user, today):
    return db.execute("""
        SELECT owner AS username, name AS person, track, stage, next_action, next_date,
               (updated_at AT TIME ZONE 'Asia/Hong_Kong')::date AS updated_at
        FROM m2_cases WHERE owner=%s AND status='open' AND next_date<=%s
        ORDER BY next_date, updated_at, case_id
    """, (user["username"], today + timedelta(days=7))).fetchall()


Premium = Annotated[float, Field(gt=0, le=999_999_999, strict=True)]


class OtherProduct(BaseModel):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    premium: Premium
    rate: float = Field(gt=0, le=100, strict=True)


class Deal(BaseModel):
    premiums: dict[str, Premium] = Field(default_factory=dict, max_length=len(commission.PRODUCT_CATALOG))
    others: list[OtherProduct] = Field(default_factory=list, max_length=20)


@app.post("/api/commission")
def estimate(body: Deal, user=Depends(auth.current_user)):
    """Preview only: the user explicitly applies a quote to their editable case."""
    if body.premiums.keys() - commission.PRODUCT_BY_KEY.keys():
        raise HTTPException(422, "有產品已不在目錄，請核對後再試。")
    with connection() as db:
        ytd = metrics(db, user, datetime.now(HK).date())["ytd_fyc"]
    others = commission.normalize_others([item.model_dump() for item in body.others])
    products = dict(body.premiums)
    if others:
        products["_other"] = others
    return {
        "products": [{**p, "effective": commission.rate_for(p["key"], ytd_fyc=ytd)}
                     for p in commission.PRODUCT_CATALOG],
        "threshold": commission.QSB_THRESHOLD, "active": commission.qsb_active(ytd), "ytd": ytd,
        "rows": commission.fyc_breakdown(body.premiums, others=others, ytd_fyc=ytd),
        "total": commission.calc_fyc(body.premiums, others=others, ytd_fyc=ytd),
        "encoded": json.dumps(products, ensure_ascii=False, sort_keys=True) if products else "",
    }


def team_summary(db, today):
    # Aggregate independently to avoid multiplying scores by the number of cases.
    rows = db.execute("""
        SELECT username, coalesce(w.activities,0) AS activities, coalesce(c.due,0) AS due,
               coalesce(c.stalled,0) AS stalled, coalesce(c.pipeline,0) AS pipeline,
               coalesce(f.amount,0) AS mdrt
        FROM m2_users u
        LEFT JOIN (SELECT owner, count(*) AS activities FROM m2_events
                   WHERE points IS NOT NULL AND act_date BETWEEN %s AND %s GROUP BY owner) w
          ON w.owner=u.username
        LEFT JOIN (SELECT owner, count(*) FILTER (WHERE next_date<=%s) AS due,
                     count(*) FILTER (WHERE stage<>'' AND
                         (updated_at AT TIME ZONE 'Asia/Hong_Kong')::date<=%s) AS stalled,
                     sum(fyc) FILTER (WHERE track='做數' AND fyc>0) AS pipeline
                   FROM m2_cases WHERE status='open' GROUP BY owner) c ON c.owner=u.username
        LEFT JOIN m2_fyc f ON f.owner=u.username AND f.month=%s
        WHERE u.active AND u.role='Member' ORDER BY due DESC, username
    """, (today-timedelta(days=today.weekday()), today, today,
          today-timedelta(days=insights.STALL_DAYS), MDRT_PROGRESS_MONTH_KEY)).fetchall()
    return [row for row in rows if not is_roster_hidden(row["username"])]


@app.get("/api/overview")
def overview(user=Depends(auth.current_user)):
    today = datetime.now(HK).date()
    owner = user["username"]
    with connection() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        stats = metrics(db, user, today)
        due = agenda(db, user, today)
        sample = db.execute("""
            SELECT count(*) FILTER (WHERE outcome IN ('見面','見面 (1分)')) AS meetings,
                   count(*) FILTER (WHERE outcome IN ('簽單','簽單 (5分)')) AS signatures
            FROM m2_events WHERE owner=%s AND points IS NOT NULL AND act_date BETWEEN %s AND %s
        """, (owner, today-timedelta(days=89), today)).fetchone()
        won = db.execute("""
            SELECT count(*) AS wins, avg(fyc) AS average FROM m2_cases
            WHERE owner=%s AND track='做數' AND status='won' AND fyc>0
        """, (owner,)).fetchone()
        team = team_summary(db, today) if user["role"] == "Leader" else []
    evidence = insights.Evidence(float(won["average"]) if won["wins"] >= 3 else None,
                                 won["wins"], **sample)
    weekly = {} if is_checkin_challenge_skipped(owner) or user["role"] == "Leader" else {owner: stats["wk_count"]}
    tips = insights.priorities(insights.open_cases(pd.DataFrame(due), owner, today),
                               weekly, owner, leader=False)
    return dict(today=today, metrics=stats, team=team, tips=[asdict(t) for t in tips],
                average=evidence.average, rate=evidence.rate_pct, stages=insights.STAGES,
                stall_days=insights.STALL_DAYS)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@app.post("/api/coach")
def coach(body: Question, user=Depends(auth.current_user)):
    """Use the existing local assistant, with PostgreSQL context and no Sheets I/O."""
    today = datetime.now(HK).date()
    with connection() as db:
        ctx = {**user, **metrics(db, user, today)}
        rows = agenda(db, user, today)
        ctx["due"] = [r for r in rows if r["next_date"] <= today]
        ctx["upcoming"] = [r for r in rows if r["next_date"] > today]
        ctx["prospects"] = db.execute("""
            SELECT name, fyc FROM m2_cases WHERE owner=%s AND status='open'
            ORDER BY updated_at DESC NULLS LAST LIMIT 5
        """, (user["username"],)).fetchall()
    if "打卡" in body.question and "幫" in body.question:
        return {"answer": "請按「打卡」選擇個案同跟進結果。教練只提供建議，唔會代你更改資料。"}
    return {"answer": coach_tim.offline_reply(body.question, ctx).replace("**", "")}
