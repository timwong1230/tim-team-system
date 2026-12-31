"""Local M+2 pipeline, coaching rules and MDRT planning. No Streamlit or I/O."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import ceil, isfinite

import pandas as pd

from tt_core.constants import (
    GUEST_USERNAMES,
    INACTIVE_MEMBERS,
    ROSTER_HIDDEN,
    SALES_STAGES,
    TRACK_SALES,
    WEEKLY_MIN_ACTS,
)
from tt_core.privacy import case_progress
from tt_core.weekly_report import is_checkin_challenge_skipped

STALL_DAYS = 14
STAGES = [*SALES_STAGES, "其他階段", "未填階段"]


def _scope(frame: pd.DataFrame, owner: str | None) -> pd.DataFrame:
    if "username" not in frame:
        return frame.iloc[:0].copy()
    names = frame["username"].fillna("").astype(str)
    keep = names.str.strip().ne("") & ~names.str.lower().isin(
        [n.lower() for n in GUEST_USERNAMES + INACTIVE_MEMBERS + ROSTER_HIDDEN]
    )
    if owner is not None:
        keep &= names.eq(owner)
    return frame.loc[keep].copy()


def _dates(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, format="mixed", errors="coerce").dt.tz_localize(None).dt.normalize()


def _fyc(values: pd.Series) -> pd.Series:
    amounts = pd.to_numeric(values, errors="coerce")
    return amounts.where((amounts > 0) & (amounts < float("inf")))


def open_cases(frame: pd.DataFrame, owner: str | None, today: date) -> pd.DataFrame:
    """Accept either case_index or home follow-ups; never infer a stage entry date."""
    rows = _scope(frame, owner)
    if rows.empty:
        return rows
    if "status" in rows:
        rows = rows.loc[rows["status"].eq("open")].copy()
    for field in ("stage", "updated_at", "next_date"):
        if field not in rows:
            rows[field] = ""
    stage = rows["stage"].fillna("").astype(str).str.strip()
    rows["stage"] = stage.mask(stage.str.lower().isin(["nan", "none", "<na>"]), "")
    rows["next_date"] = _dates(rows["next_date"])
    rows["due_in"] = (rows["next_date"] - pd.Timestamp(today)).dt.days
    rows["idle"] = (pd.Timestamp(today) - _dates(rows["updated_at"])).dt.days
    rows["stalled"] = rows["stage"].ne("") & rows["idle"].ge(STALL_DAYS)
    return rows.sort_values(["due_in", "idle"], ascending=[True, False]).reset_index(drop=True)


def pipeline(frame: pd.DataFrame, owner: str | None, today: date) -> pd.DataFrame:
    rows = open_cases(frame, owner, today)
    if rows.empty:
        return rows
    rows = rows.loc[rows["track"].eq(TRACK_SALES)].copy()
    rows["fyc"] = _fyc(rows["fyc"])
    stage = rows["stage"].replace("", "未填階段")
    rows["group"] = pd.Categorical(stage.where(stage.isin(STAGES), "其他階段"), STAGES, ordered=True)
    return rows


def weekly_counts(users: pd.DataFrame, activities: pd.DataFrame, today: date) -> dict[str, int]:
    """Count recorded check-ins from Monday through today, including zero for roster members."""
    roster = _scope(users, None)
    members = roster.loc[roster["role"].eq("Member"), "username"]
    days = (pd.Timestamp(today) - _dates(activities["date"])).dt.days
    counts = activities.loc[days.between(0, today.weekday()), "username"].value_counts()
    return {name: int(counts.get(name, 0)) for name in members if not is_checkin_challenge_skipped(name)}


@dataclass(frozen=True)
class Tip:
    subject: str  # local display only
    reason: str
    action: str


_ACTIONS = {
    "3Q": "問清楚最想解決嘅問題，再約時間深入傾。",
    "Fact finding": "核對保障缺口，約下一次傾方案。",
    "落 concept": "問邊個方向最啱，再約時間睇例子。",
    "落 Sales Kit": "確認預算同保障重點，約時間逐項核對。",
    "Handling Rejection": "先問最大顧慮係咩，再約時間拆解。",
    "Closing": "確認仲有咩疑問，同對方落實下一步。",
    "見經理": "確認雙方時間，預備兩條面談問題。",
    "報考試": "核對報名進度，約時間一齊溫習。",
}


def priorities(rows: pd.DataFrame, weekly: dict[str, int], owner: str | None, *, leader: bool) -> list[Tip]:
    """One urgent follow-up, a distinct stale stage, then the biggest weekly gap."""
    tips = []

    def follow(row):
        # No free text from Sheets in either action or reason, including unknown stages.
        reason = []
        if pd.notna(row.due_in):
            days = int(row.due_in)
            when = "今日到期" if days == 0 else f"{days} 日後到期"
            reason.append(f"逾期 {-days} 日" if days < 0 else when)
        if row.stalled:
            reason.append(f"可能卡關，{int(row.idle)} 日冇更新")
        reason.append(case_progress(row))
        action = _ACTIONS.get(row.stage, "聯絡對方，提供兩個跟進時段。")
        if leader:
            action = "同同事預演：" + action
            subject = str(row.username)
        else:
            person = row.get("person", row.get("name"))
            subject = str(person) if pd.notna(person) and person else "未填姓名"
        tips.append(Tip(subject, " · ".join(reason), action))

    if owner is not None and not rows.empty:
        rows = rows.loc[rows["username"].eq(owner)]
    if not rows.empty:
        first = rows.iloc[0]
        if first.due_in <= 0:
            follow(first)
            rows = rows.iloc[1:]
        stale = rows.loc[rows["stalled"]]
        if not stale.empty:
            follow(stale.loc[stale["idle"].idxmax()])
        elif not tips and pd.notna(first.due_in):
            follow(first)

    short = sorted(
        (n, name) for name, n in weekly.items()
        if (owner is None or name == owner) and 0 <= n < WEEKLY_MIN_ACTS
    )
    if short:
        count, member = short[0]
        tips.append(Tip(
            member if leader else "本週活動",
            f"本週打卡 {count}/{WEEKLY_MIN_ACTS} 次，仲欠 {WEEKLY_MIN_ACTS - count} 次",
            "同同事揀兩位可以約見嘅對象，今日對一次進度。" if leader
            else "今日發兩個邀約，見完面記得打卡。",
        ))
    return tips or [Tip(
        "今日部署", "暫時未有足夠記錄排優先次序",
        "同同事揀一單，確認下一步同日期。" if leader else "揀一位準客戶，約實下一次會面。",
    )]


def coaching_prompt(tips: list[Tip], leader: bool) -> str:
    """Only locally generated rules and counts; never include display subjects."""
    role = "經理帶隊" if leader else "個人跟進"
    facts = "；".join(f"{t.reason}：{t.action.rstrip('。')}" for t in tips)
    return f"{role}，今日優先次序：{facts}。請用廣東話逐項俾一句開場白同下一步，唔好用任何人名。"


@dataclass(frozen=True)
class Evidence:
    average: float | None
    won_with_fyc: int
    meetings: int
    signatures: int

    @property
    def rate_pct(self) -> float | None:
        if self.meetings >= 10 and 3 <= self.signatures <= self.meetings:
            return 100 * self.signatures / self.meetings
        return None


def evidence(cases: pd.DataFrame, activities: pd.DataFrame, user: str, today: date) -> Evidence:
    """Won estimates and a 90-day activity ratio, not matched conversions or paid FYC."""
    deals = _scope(cases, user)
    amounts = pd.Series(dtype=float)
    if not deals.empty:
        won = deals["track"].eq(TRACK_SALES) & deals["status"].eq("won")
        amounts = _fyc(deals.loc[won, "fyc"]).dropna()
    acts = _scope(activities, user)
    meetings = signatures = 0
    if not acts.empty:
        days = (pd.Timestamp(today) - _dates(acts["date"])).dt.days
        types = acts.loc[days.between(0, 89), "type"]
        meetings = int(types.isin(["見面", "見面 (1分)"]).sum())
        signatures = int(types.isin(["簽單", "簽單 (5分)"]).sum())
    return Evidence(float(amounts.mean()) if len(amounts) >= 3 else None, len(amounts), meetings, signatures)


@dataclass(frozen=True)
class Plan:
    sales: int
    meetings: int
    weekly: int


def mdrt_plan(gap: float, average: float, rate_pct: float, months: int) -> Plan:
    finite = all(map(isfinite, (gap, average, rate_pct, months)))
    if not finite or average <= 0 or not 0 < rate_pct <= 100 or months <= 0:
        raise ValueError("請核對差額、平均 FYC、成交率同月數。")
    sales = ceil(max(0, gap) / average)
    meetings = ceil(sales * 100 / rate_pct)
    return Plan(sales, meetings, ceil(meetings * 12 / (52 * months)))
