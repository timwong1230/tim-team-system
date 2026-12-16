"""Native M+2 sales panels. The home summary uses only supplied rows and local snapshots."""

from __future__ import annotations

from datetime import date
from html import escape
from time import time

import pandas as pd
import streamlit as st

from tt_core import cache_store, data, mobile
from tt_core.db import STALE_MAX_SEC
from tt_core.sales_insights import (
    STALL_DAYS, Evidence, Tip, coaching_prompt, evidence, mdrt_plan, open_cases,
    pipeline, priorities, weekly_counts,
)


def _total(rows: pd.DataFrame) -> str:
    return f"${rows['fyc'].sum():,.0f}" if rows["fyc"].notna().any() else "未填"


def render_pipeline(owner: str | None, on_open) -> None:
    from tt_core.customers import case_index

    rows = pipeline(case_index(owner), owner, date.today())
    team = owner is None
    st.markdown("### 全隊銷售進度" if team else "### 我的銷售進度")
    if rows.empty:
        st.caption("暫時未有進行中嘅做數個案。")
        return
    if team:
        selected = st.selectbox("負責同事", sorted(rows["username"].unique()), index=None,
                                placeholder="全隊", key="pipe_member")
        if selected is not None:
            rows = rows.loc[rows["username"].eq(selected)]

    amounts = rows.groupby("group", observed=True)["fyc"].sum(min_count=1).dropna()
    bars = ""
    if not amounts.empty:
        peak = amounts.max()
        bars = "".join(
            f'<div><span>{escape(stage)}</span><div><i style="width:{amount / peak:.2%}"></i></div>'
            f'<b>${amount:,.0f}</b></div>' for stage, amount in amounts.items()
        )
        bars = f'<div class="tt-stages" aria-label="各階段預計 FYC">{bars}</div>'
    st.html(
        '<div class="tt-pipeline">'
        f'<div class="tt-totals"><div>進行中<b>{len(rows)} 單</b></div>'
        f'<div>預計 FYC<b>{_total(rows)}</b></div>'
        f'<div>可能卡關<b>{rows["stalled"].sum()} 單</b></div></div>{bars}</div>'
    )
    st.caption(
        f"只計已填正數嘅預計 FYC（{rows['fyc'].notna().sum()}/{len(rows)} 單）。"
        f"可能卡關＝有階段記錄而且至少 {STALL_DAYS} 日冇更新，唔代表實際停留日數。"
    )
    if rows["stalled"].any() and st.toggle("只睇可能卡關", key="pipe_stalled"):
        rows = rows.loc[rows["stalled"]]
    for stage, group in rows.groupby("group", observed=True):
        label = f"{stage}　·　{len(group)} 單　·　FYC {_total(group)}"
        if count := group["stalled"].sum():
            label += f"　·　可能卡關 {count}"
        panel = st.expander(label, key=f"pipe_stage_{stage}", on_change="rerun")
        if not panel.open:
            continue
        with panel:
            limit_key = f"pipe_limit_{stage}"
            limit = st.session_state.get(limit_key, 8)
            for row in group.head(limit).itertuples():
                name = f"{row.username} · 個案 #{row.case_id[:6]}"
                if not team:
                    name = str(row.name) if pd.notna(row.name) and row.name else "未填姓名"
                meta = []
                if not team and stage == "其他階段":
                    meta.append(row.stage)
                meta.append(f"預計 ${row.fyc:,.0f}" if pd.notna(row.fyc) else "未有 FYC 估算")
                if row.stalled:
                    meta.append(f"{int(row.idle)} 日冇更新")
                when = "未排日期" if pd.isna(row.next_date) else f"{row.next_date:%Y-%m-%d}"
                if row.due_in < 0:
                    when = f"逾期 {-int(row.due_in)} 日"
                elif row.due_in == 0:
                    when = "今日到期"
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.html(
                        f'<div class="tt-action"><strong>{escape(name)}</strong> · {when}<br>'
                        f'<small style="color:var(--muted)">{escape(" · ".join(meta))}</small></div>'
                    )
                    if st.button("開啟個案", icon=":material/arrow_forward:",
                                 key=f"pipe_open_{row.username}_{row.customer_id}_{row.case_id}"):
                        on_open(row.username, row.customer_id, row.case_id)
            if len(group) > limit and st.button(f"再睇多啲（仲有 {len(group) - limit} 單）", key=f"more_{limit_key}"):
                st.session_state[limit_key] = limit + 8
                st.rerun()


def _weekly(today: date) -> dict[str, int]:
    # Don't trigger a Sheets refresh for a recommendation, or interpret a cache miss as zero.
    users, um = cache_store.load_sheet("users")
    acts, am = cache_store.load_sheet("activities")
    oldest = min(um.get("saved_at") or 0, am.get("saved_at") or 0)
    if users is None or acts is None or time() - oldest >= STALE_MAX_SEC:
        return {}
    if not {"username", "role"} <= set(users) or not {"username", "date"} <= set(acts):
        return {}
    return weekly_counts(users, acts, today)


def _tips(tips: list[Tip], leader: bool, key: str) -> None:
    cards = "".join(
        f'<div style="overflow-wrap:anywhere"><strong>{i} · {escape(t.subject)}</strong>'
        f'<small>{escape(t.reason)}</small><div class="tt-action">{escape(t.action)}</div></div>'
        for i, t in enumerate(tips, 1)
    )
    st.html(
        '<div class="tt-score" style="display:grid;gap:14px;border-left:4px solid var(--gold);'
        'grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr))">'
        f'{cards}</div>'
    )
    if st.button("問 AI Tim 點樣講", icon=":material/auto_awesome:", key=key,
                 help="只傳送建議同原因，問題唔包括姓名、個案編號或筆記。"):
        mobile.go_menu("🧠 AI Tim", coach_tim_pending=coaching_prompt(tips, leader))


def render_coaching(user: str, leader: bool, due: pd.DataFrame, upcoming: pd.DataFrame) -> None:
    today = date.today()
    owner = None if leader else user
    rows = open_cases(pd.concat([due, upcoming], ignore_index=True), owner, today)
    weekly = _weekly(today)
    st.markdown("### AI Tim · 經理今日帶隊重點" if leader else "### AI Tim · 今日優先做")
    _tips(priorities(rows, weekly, owner, leader=leader), leader, "insights_ask")
    if leader:
        panel = st.expander("逐位同事睇跟進重點", icon=":material/groups:",
                            key="insights_team", on_change="rerun")
        if panel.open:
            with panel:
                names = sorted(set(weekly) | set(rows.get("username", [])))
                if not names:
                    st.caption("暫時未有團隊跟進或打卡資料。")
                    return
                member = st.selectbox("揀同事", names, key="insights_member")
                _tips(priorities(rows, weekly, member, leader=True), True, "insights_member_ask")
        return

    panel = st.expander("MDRT 試算 · 每星期要見幾多人？", icon=":material/calculate:",
                        key="insights_mdrt", on_change="rerun")
    if panel.open:
        with panel:
            _planner(user, today)


def _planner(user: str, today: date) -> None:
    from tt_core.customers import case_index

    m = data.member_home_metrics(user)
    gap = m["mdrt_remaining"]
    st.caption(f"MDRT 進度 HKD {m['mdrt_progress']:,.0f} ／ 目標 HKD {m['mdrt_target']:,.0f}")
    if m["mdrt_met"]:
        st.success("已達標，差額 $0，唔需要額外會面。")
        return
    st.markdown(f"#### 仲差 ${gap:,.0f}")
    sample = evidence(case_index(user), data.get_all_act(), user, today)
    _assumptions(user, gap, sample)


@st.fragment
def _assumptions(user: str, gap: float, sample: Evidence) -> None:
    st.caption("以下係可改假設，按 FYC 同 MDRT credit 1:1 試算。實際認可額以業績報告為準。")
    if sample.average:
        st.caption(f"參考：{sample.won_with_fyc} 單已成交個案，平均預計 FYC ${sample.average:,.0f}，唔係實收。")
    else:
        st.caption("有預計 FYC 嘅已成交個案少過 3 單，平均 FYC 用示例。")
    average = st.number_input("平均每單 FYC（$）", min_value=0.01, step=500.0,
                              value=sample.average or 10000.0, key=f"plan_avg_{user}")
    if sample.rate_pct:
        st.caption(f"近 90 日打卡：簽單 {sample.signatures} ／ 見面 {sample.meetings} 次"
                   f"（{sample.rate_pct:.1f}%）。只係同期比例，未逐單配對。")
    else:
        st.caption("未有可靠比例，成交率用示例。參考最少要 10 次見面、3 次簽單，比例唔超過 100%。")
    rate = st.number_input("見面到成交率（%）", min_value=0.1, max_value=100.0, step=1.0,
                           value=round(sample.rate_pct or 20.0, 1), key=f"plan_rate_{user}")
    months = st.number_input("預計用幾多個月達標", 1, 12, 3, key=f"plan_months_{user}")
    plan = mdrt_plan(gap, average, rate, months)
    st.html(
        f'<div class="tt-totals"><div>要成交<b>{plan.sales} 單</b></div>'
        f'<div>總會面<b>{plan.meetings} 次</b></div><div>每星期見面<b>{plan.weekly} 次</b></div></div>'
    )
    st.caption("差額 ÷ 平均 FYC → 所需單數 ÷ 成交率 → 會面次數。每月計 52/12 星期，每步向上取整。")
