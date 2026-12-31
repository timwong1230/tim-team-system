"""M+2 team scoreboards. Read only scored events and completion amounts."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from tt_core import weekly_report
from tt_core.constants import (
    CHALLENGE_YEAR, CHECKIN_CHALLENGE_SKIP, IRIS_YTD_MONTH_KEY, MDRT_FIRST_PRIZE,
    MDRT_CHALLENGE_PRIOR_DEFAULT, MDRT_PRIOR_SETTING_KEY, MDRT_PROGRESS_MONTH_KEY,
    MDRT_TARGET, Q1_TARGET, Q1_VA_PRIZE, RECRUIT_BONUS_TABLE,
    RECRUIT_NEW_JOINER_MIN_POLICIES, RECRUIT_YEAR_TARGET, WEEKLY_MIN_ACTS,
    WEEKLY_PENALTY, encode_prior_mdrt, is_prior_mdrt, is_roster_hidden,
    parse_prior_mdrt, q1_challenge_months,
)
from tt_core.privacy import action_label, case_progress

from .auth import current_user
from .db import connection

router = APIRouter(prefix="/performance")
HK = ZoneInfo("Asia/Hong_Kong")


def today_hk():
    return datetime.now(HK).date()


def leader(user=Depends(current_user)):
    if user["role"] != "Leader":
        raise HTTPException(403, "只限團隊經理使用。")
    return user


def team_rows(db, today, monday):
    # Aggregate independently: joining individual events to monthly rows would
    # multiply both. A missing YTD falls back per member, just like /overview.
    months = [f"{today.year}-{m:02}" for m in range(1, 13)]
    rows = db.execute("""
        WITH scores AS (
            SELECT owner,
                sum(points) FILTER (WHERE act_date >= %(jan)s) AS year_score,
                count(*) FILTER (WHERE act_date >= %(mon)s) AS wk_count,
                sum(points) FILTER (WHERE act_date >= %(mon)s) AS wk_score,
                count(*) FILTER (WHERE act_date >= %(prev)s AND act_date < %(mon)s) AS prev_count,
                sum(points) FILTER (WHERE act_date >= %(prev)s AND act_date < %(mon)s) AS prev_score
            FROM m2_events
            WHERE points IS NOT NULL AND act_date BETWEEN least(%(jan)s, %(prev)s) AND %(today)s
            GROUP BY owner
        ), amounts AS (
            SELECT owner,
                max(amount) FILTER (WHERE month=%(mdrt)s) AS mdrt,
                coalesce(max(amount) FILTER (WHERE month=%(ytd)s),
                         sum(amount) FILTER (WHERE month=ANY(%(months)s))) AS ytd,
                sum(amount) FILTER (WHERE month=ANY(%(q1)s)) AS q1,
                jsonb_object_agg(month, amount) FILTER (WHERE month=ANY(%(months)s)) AS monthly
            FROM m2_fyc GROUP BY owner
        )
        SELECT username, recruit, coalesce(year_score,0) AS year_score,
               coalesce(wk_count,0) AS wk_count, coalesce(wk_score,0) AS wk_score,
               coalesce(prev_count,0) AS prev_count, coalesce(prev_score,0) AS prev_score,
               coalesce(mdrt,0) AS mdrt, coalesce(ytd,0) AS ytd,
               coalesce(q1,0) AS q1, coalesce(monthly,'{}') AS monthly
        FROM m2_users u
        LEFT JOIN scores s ON s.owner=u.username
        LEFT JOIN amounts a ON a.owner=u.username
        WHERE u.active AND u.role='Member'
        ORDER BY lower(username), username
    """, dict(jan=today.replace(month=1, day=1), mon=monday, prev=monday-timedelta(days=7),
              today=today, months=months, q1=q1_challenge_months(CHALLENGE_YEAR), mdrt=MDRT_PROGRESS_MONTH_KEY,
              ytd=IRIS_YTD_MONTH_KEY)).fetchall()
    return [row for row in rows if not is_roster_hidden(row["username"])]


def weekly(rows, start, end, prefix, *, report=False):
    frame = pd.DataFrame([
        (r["username"], r[f"{prefix}_count"], r[f"{prefix}_score"]) for r in rows
    ], columns=["username", "wk_count", "wk_score"])
    board = weekly_report.filter_checkin_challenge(frame).sort_values("wk_score", ascending=False, kind="stable")
    eligible = set(weekly_report.eligible_frame(board).get("username", []))
    winners = list(weekly_report.pick_mvp_winners(board).get("username", []))
    fines = len(weekly_report.pick_losers(board)) * WEEKLY_PENALTY
    result = dict(start=start, end=end, winners=winners, pool=fines or (WEEKLY_PENALTY if eligible else 0),
                  sponsored=bool(eligible and not fines),
                  rows=[dict(**row, eligible=row["username"] in eligible)
                        for row in board.to_dict("records")])
    if report:
        result["report"] = weekly_report.build_weekly_settlement_report(board, start, end)
    return result


def coaching(db, rows, today):
    """Never return case identifiers, names, free text or individual case values."""
    members = {
        r["username"]: dict(username=r["username"], ytd=r["ytd"], wk_count=r["wk_count"],
                            wk_score=r["wk_score"], open_count=0, due=[])
        for r in rows
    }
    for row in db.execute("""
        SELECT owner, count(*) AS n FROM m2_cases WHERE status='open' GROUP BY owner
    """):
        if row["owner"] in members:
            members[row["owner"]]["open_count"] = row["n"]
    for row in db.execute("""
        SELECT c.owner, c.track, c.stage, c.next_action, c.next_date
        FROM m2_cases c JOIN m2_users u ON u.username=c.owner
        WHERE u.role='Member' AND u.active AND c.status='open' AND c.next_date<=%s
        ORDER BY c.next_date, c.owner
    """, (today,)):
        members[row["owner"]]["due"].append(dict(
            progress=case_progress(row), action=action_label(row["next_action"]),
            date=row["next_date"], overdue=(today-row["next_date"]).days,
        ))
    return sorted(members.values(), key=lambda m: (
        -len(m["due"]), -m["due"][0]["overdue"] if m["due"] else 0, m["wk_score"],
    ))


@router.get("")
def performance(user=Depends(current_user)):
    today = today_hk()
    monday = today - timedelta(days=today.weekday())
    manager = user["role"] == "Leader"
    with connection() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        rows = team_rows(db, today, monday)
        sc = db.execute("SELECT amount FROM m2_team_sc WHERE year=%s", (today.year,)).fetchone()
        coach = coaching(db, rows, today) if manager else None
        prior = prior_mdrt_names(db)
    calculated = sum(r["ytd"] for r in rows)
    return dict(
        today=today, team_sc=sc["amount"] if sc else calculated, manual=sc is not None,
        calculated=calculated if manager else None,
        recruit=sum(r["recruit"] for r in rows), year_score=sum(r["year_score"] for r in rows),
        targets=dict(mdrt=MDRT_TARGET, mdrt_year=MDRT_PROGRESS_MONTH_KEY.split("_")[-1],
                     recruit=RECRUIT_YEAR_TARGET, q1=Q1_TARGET, minimum=WEEKLY_MIN_ACTS,
                     penalty=WEEKLY_PENALTY, skipped=CHECKIN_CHALLENGE_SKIP,
                     challenge_year=CHALLENGE_YEAR, q1_prize=Q1_VA_PRIZE,
                     mdrt_prize=MDRT_FIRST_PRIZE, mdrt_prior=prior,
                     recruit_min_policies=RECRUIT_NEW_JOINER_MIN_POLICIES,
                     recruit_bonus=[{"count": n, "amount": amt} for n, amt in RECRUIT_BONUS_TABLE]),
        members=[{**{k: r[k] for k in ("username", "recruit", "year_score", "mdrt", "q1", "monthly")},
                  "mdrt_prior": is_prior_mdrt(r["username"], prior)}
                 for r in rows],
        current=weekly(rows, monday, today, "wk"),
        previous=weekly(rows, monday-timedelta(days=7), monday-timedelta(days=1), "prev", report=manager),
        coach=coach,
    )


Amount = Annotated[Decimal, Field(max_digits=16, decimal_places=2, allow_inf_nan=False)]
NonNegative = Annotated[Amount, Field(ge=0)]


class TeamSC(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int
    previous: NonNegative | None
    amount: NonNegative | None


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=128, pattern=r"^[^\x00]+$")
    previous: Amount
    amount: Amount


class Adjustments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int
    field: Literal["mdrt", "monthly", "recruit"]
    month: str | None = Field(default=None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    changes: list[Change] = Field(min_length=1, max_length=500)


def prior_mdrt_names(db):
    row = db.execute(
        "SELECT value FROM m2_challenge_settings WHERE key=%s", (MDRT_PRIOR_SETTING_KEY,)
    ).fetchone()
    if not row:
        return list(MDRT_CHALLENGE_PRIOR_DEFAULT)
    return parse_prior_mdrt(row["value"])


class PriorMDRT(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usernames: list[str] = Field(default_factory=list, max_length=500)


@router.put("/mdrt-prior", dependencies=[Depends(leader)])
def set_mdrt_prior(body: PriorMDRT):
    names = parse_prior_mdrt(encode_prior_mdrt(body.usernames))
    with connection() as db:
        known = {
            row["username"].lower()
            for row in db.execute(
                "SELECT username FROM m2_users WHERE active AND role='Member'"
            ).fetchall()
            if not is_roster_hidden(row["username"])
        }
        if any(name.lower() not in known for name in names):
            raise HTTPException(422, "請只選擇在職團隊成員。")
        db.execute(
            """INSERT INTO m2_challenge_settings (key, value) VALUES (%s, %s)
               ON CONFLICT (key) DO UPDATE SET value=excluded.value""",
            (MDRT_PRIOR_SETTING_KEY, encode_prior_mdrt(names)),
        )
    return {"ok": True, "usernames": names}


def check_current(matches):
    if not matches:
        raise HTTPException(409, "資料已更新，請重新整理再試。")


@router.put("/team-sc", dependencies=[Depends(leader)])
def set_team_sc(body: TeamSC):
    check_current(body.year == today_hk().year)
    with connection() as db:
        if body.previous is None:
            if body.amount is None:
                raise HTTPException(422, "未有手動設定。")
            result = db.execute("INSERT INTO m2_team_sc (year,amount) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                                (body.year, body.amount))
        elif body.amount is None:
            result = db.execute("DELETE FROM m2_team_sc WHERE year=%s AND amount=%s",
                                (body.year, body.previous))
        else:
            result = db.execute("UPDATE m2_team_sc SET amount=%s WHERE year=%s AND amount=%s",
                                (body.amount, body.year, body.previous))
        check_current(result.rowcount == 1)
    return {"ok": True}


@router.put("/members", dependencies=[Depends(leader)])
def adjust(body: Adjustments):
    """Apply the changed cells atomically, rejecting stale forms and non-members."""
    check_current(body.year == today_hk().year)
    if (body.field == "monthly") != bool(body.month) or (body.month and not body.month.startswith(f"{body.year}-")):
        raise HTTPException(422, "請核對業績月份。")
    if len({c.username for c in body.changes}) != len(body.changes):
        raise HTTPException(422, "同事名稱重複。")
    with connection() as db:
        for c in sorted(body.changes, key=lambda change: change.username):
            member = db.execute("""
                SELECT recruit FROM m2_users WHERE username=%s AND role='Member' AND active FOR UPDATE
            """, (c.username,)).fetchone()
            if not member:
                raise HTTPException(404, "搵唔到在職同事。")
            if body.field == "recruit":
                if not 0 <= c.amount <= 2_147_483_647 or c.amount != int(c.amount):
                    raise HTTPException(422, "請輸入有效招募人數。")
                check_current(member["recruit"] == c.previous)
                db.execute("UPDATE m2_users SET recruit=%s WHERE username=%s", (int(c.amount), c.username))
            else:
                if body.field == "mdrt" and c.amount < 0:
                    raise HTTPException(422, "MDRT 進度唔可以係負數。")
                month = body.month or MDRT_PROGRESS_MONTH_KEY
                old = db.execute("SELECT amount FROM m2_fyc WHERE owner=%s AND month=%s FOR UPDATE",
                                 (c.username, month)).fetchone()
                check_current((old["amount"] if old else 0) == c.previous)
                db.execute("""
                    INSERT INTO m2_fyc (owner,month,amount,source,updated_at) VALUES (%s,%s,%s,'manual',now())
                    ON CONFLICT (owner,month) DO UPDATE
                    SET amount=excluded.amount, source=excluded.source, updated_at=excluded.updated_at
                """, (c.username, month, c.amount))
    return {"ok": True}
