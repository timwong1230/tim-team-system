"""M+2 customer centre. Do not keep private dataframes in session state."""
from __future__ import annotations

from datetime import date
from html import escape
from urllib.parse import urlsplit

import pandas as pd
import streamlit as st

from tt_core import customers as crm, prospects, mobile
from tt_core.constants import TRACK_SALES
from tt_core.data import is_guest_account
from tt_core.db import track_writes
from tt_core.insights_ui import render_pipeline
from tt_core.privacy import action_label, case_progress

MENU = "👤 客戶中心"
STATUS = {"open": "進行中", "won": "已成交", "paused": "已暫停", "done": "已完成"}


def save(action, message):
    """Only reset a form if Sheets or the local write queue accepted the edit."""
    with track_writes() as receipt:
        result = action()
    status = receipt.status
    if result is False and status == "synced":
        status = "failed"
    return accepted(status, message)


def accepted(status, message):
    if status == "failed":
        st.error("未能完成儲存，請保留輸入並核對同步狀態。")
        return False
    notice = ("已暫存，等候雲端同步，毋須重複提交。", "⏳") if status == "queued" else (
        f"{message} · 已同步至雲端", "✅"
    )
    st.session_state["_write_notice"] = notice
    return True


def open_profile(owner, cid, case):
    mobile.go_menu(MENU, _customer_focus=(owner, cid, case))


def start_checkin(cid, case):
    mobile.go_menu("📝 打卡 Check-in", _ci_case=(cid, case))


def ask_coach(row):
    prompt = f"個案進度：{case_progress(row)}。下一步：{action_label(row.get('next_action'))}。請建議跟進講法及準備事項，唔使用人名。"
    mobile.go_menu("🧠 AI Tim", coach_tim_pending=prompt)


def case_label(row):
    period = f"{row.year} Q{row.quarter}" if row.year else row.track
    return f"{row['name']} · {period} · {row.stage or '未填階段'} · #{row.case_id[:6]}"


def links(row):
    if row is None:
        return {}
    return dict(customer_id=row.customer_id, case_id=row.case_id,
                followup_id=row.followup_id if row.status == "open" else "")


def select_case(owner, track, key, *, prefill=None):
    rows = crm.case_index(owner)
    rows = rows[rows.track.eq(track)]
    options = {r.case_id: r for _, r in rows.iterrows()}
    if prefill:
        if prefill[1] not in options or options[prefill[1]].customer_id != prefill[0]:
            st.error("未能核對原有個案，請返回客戶中心重新選擇。")
            st.stop()
        st.session_state[key] = prefill[1]
    if not options:
        return None
    choice = st.selectbox(
        "選擇個案", ["", *options],
        format_func=lambda k: case_label(options[k]) if k else "＋ 新客戶（同名亦獨立記錄）",
        key=key,
    )
    return options.get(choice)


def render_customers():
    user = st.session_state["user"]
    role = st.session_state.get("role")
    if is_guest_account(user, role):
        return
    leader = role == "Leader"
    st.markdown("## 客戶中心")
    focus = st.session_state.get("_customer_focus")
    if focus:
        owner, cid, case = focus
        if st.button("返回清單", icon=":material/arrow_back:", key="crm_back"):
            st.session_state.pop("_customer_focus")
            st.rerun()
        if owner != user and not leader:
            st.warning("請重新選擇你嘅個案。")
            return
        try:
            row = crm.find_case(owner, cid, case)
        except ValueError:
            st.warning("未能開啟呢個個案，請返回清單重新選擇。")
            return
        if owner != user:
            st.markdown(f"### {owner} · 個案 {case[:6]}")
            st.write(case_progress(row), STATUS.get(row.status, "未分類"))
            st.caption(f"預計 FYC ${row.fyc:,.0f} · {_date(row.next_date)}")
            st.info("詳細客戶資料只供負責同事查閱。")
            if st.button("問 AI Tim 點樣協助同事"):
                ask_coach(row)
            return
        _profile(user, row)
        return

    directory, pipe = st.tabs(["客戶檔案", "銷售進度"], key="crm_tabs", on_change="rerun")
    if pipe.open:
        with pipe:
            team = leader and st.toggle("全隊個案", key="crm_team", value=True)
            render_pipeline(None if team else user, open_profile)
        return
    with directory:
        rows = crm.case_index(user)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"我的客戶 {rows.customer_id.nunique()} 位 · {len(rows)} 宗個案")
            if st.button("準客戶名單", icon=":material/person_add:", key="crm_add"):
                mobile.go_menu("📋 準客戶名單")
        query = st.text_input("搜尋客戶或個案編號", placeholder="姓名或編號", icon=":material/search:")
        choice = st.segmented_control("狀態", ["全部", *STATUS.values()], default="全部",
                                      key="crm_status", label_visibility="collapsed")
        if query.strip():
            identifier = query.strip().lstrip("#")
            rows = rows[rows.name.str.contains(query.strip(), regex=False, case=False) |
                        rows.case_id.str.contains(identifier, regex=False, case=False) |
                        rows.customer_id.str.contains(identifier, regex=False, case=False)]
        if choice and choice != "全部":
            rows = rows[rows.status.map(STATUS).eq(choice)]
        if rows.empty:
            st.info("未有符合條件嘅個案。可以喺準客戶名單新增，或直接打卡。")
            return
        rows = rows.sort_values(["next_date", "name"], na_position="last")
        size = 12
        page = 1
        if len(rows) > size:
            page = st.selectbox("頁數", range(1, (len(rows) - 1) // size + 2))
        for _, r in rows.iloc[(page - 1) * size:page * size].iterrows():
            with st.container(key=f"crm_card_{r.case_id}", border=True, horizontal=True,
                              vertical_alignment="center", gap="small"):
                info = STATUS.get(r.status, "未分類")
                if r.status == "open":
                    info += f" · {_date(r.next_date)}"
                if r.fyc:
                    info += f" · FYC ${r.fyc:,.0f}"
                st.html(f'<div class="tt-case"><strong>{escape(r["name"])}</strong>'
                        f'<small>#{escape(r.case_id[:6])}</small>'
                        f'<span>{escape(case_progress(r))}</span>'
                        f'<small>{escape(info)}</small></div>')
                if st.button("開啟", key=f"crm_open_{r.case_id}", icon=":material/arrow_forward:"):
                    open_profile(user, r.customer_id, r.case_id)


def _date(value):
    return f"{value:%Y-%m-%d}" if pd.notna(value) else "未排日期"


def _profile(user, row):
    cid, case = row.customer_id, row.case_id
    dossier = crm.history(user, cid)
    event = next((r for r in dossier["followups"] if str(r["id"]) == row.followup_id), {})
    prospect = next((r for r in dossier["prospects"] if r["case_id"] == case), None)
    st.caption(f"Customer 360 · 客戶 #{cid[:6]} ／ 個案 #{case[:6]} · 只供本人查閱")
    with st.container(border=True, key="crm_overview"):
        st.html(f'<div class="tt-task"><div><strong>{escape(row["name"])}</strong>'
                f'<small>{escape(case_progress(row))}</small></div>'
                f'<div class="tt-due today">{STATUS.get(row.status, "未分類")}</div></div>')
        if row.status == "open":
            st.caption(f"下次跟進 · {_date(row.next_date)}")
            st.write(event.get("next_action") or "未安排下一步")
        if row.track == TRACK_SALES:
            st.metric("預計 FYC", f"${row.fyc:,.0f}" if row.fyc else "未填")
        with st.container(horizontal=True, gap="xsmall"):
            if st.button("記錄結果" if row.status == "open" else "新增跟進", type="primary"):
                start_checkin(cid, case)
            if st.button("問 AI Tim"):
                ask_coach(event or row)
            if row.track == TRACK_SALES and st.button("製作計劃書"):
                mobile.go_menu("🧰 客戶工具", _client_tool="📋 計劃書", _client_tool_force=True,
                               _proposal_prefill=row["name"])
    if row.track != TRACK_SALES:
        st.selectbox("新增名單用嘅招募類別", prospects.RECRUIT_CATEGORIES, key="crm_category")
    if prospect:
        _details(user, prospect)
    else:
        st.caption("呢個個案由跟進建立。連到準客戶名單後可補充產品、保障同計劃書。")
        if st.button("加入準客戶名單", key="crm_join"):
            _create_prospect(user, row, case)
    with st.popover("同一客戶新增另一宗個案", icon=":material/add:"):
        st.caption("會以同一客戶資料開一宗獨立嘅本季個案，現有提醒唔會更改。")
        if st.button("確認新增", key="crm_another"):
            _create_prospect(user, row, "")
    other = crm.case_index(user)
    for _, r in other[other.customer_id.eq(cid) & other.case_id.ne(case)].iterrows():
        if st.button(case_label(r), key=f"crm_related_{r.case_id}"):
            open_profile(user, cid, r.case_id)

    st.markdown("### 客戶時間線")
    activity = {str(r["id"]): r for r in dossier["activities"]}
    timeline = []
    for r in dossier["followups"]:
        act = activity.pop(crm.text(r.get("activity_id")), {})
        when = act.get("date") or r.get("act_date") or r.get("created_at") or r.get("updated_at")
        title = r.get("outcome") or r.get("act_type") or case_progress(r)
        timeline.append((crm.text(when), title, r))
    timeline.extend((crm.text(a["date"]), a["type"], a) for a in activity.values())
    if not timeline:
        st.caption("未有連結嘅活動。舊紀錄唔會按姓名自動合併。")
    for when, title, r in sorted(timeline, key=lambda item: item[0], reverse=True):
        with st.expander(f"{when[:10] or '未填日期'}　{title} · #{r['case_id'][:6]}"):
            st.text(r.get("note") or r.get("next_action") or title)
    panel = st.expander("配對舊紀錄", key=f"crm_link_{case}", on_change="rerun")
    if panel.open:
        with panel:
            _link(user, row)


def _create_prospect(user, row, case):
    today = date.today()
    extra = dict(year=today.year, quarter=(today.month - 1) // 3 + 1, name=row["name"],
                 customer_id=row.customer_id, case_id=case)
    def create():
        if row.track == TRACK_SALES:
            return prospects.add_sales_prospect(user, **extra)
        return prospects.add_recruit_prospect(user, category=st.session_state["crm_category"], **extra)
    if save(create, "已加入本季準客戶名單"):
        st.rerun()


def _details(user, p):
    if p.get("selling_products"):
        st.caption(prospects.display_products(p["selling_products"]))
    with st.expander("客戶背景、現有保障及計劃書"):
        url = crm.text(p.get("proposal_url"))
        if url.startswith("https://"):
            st.link_button("開啟已存計劃書", url)
        with st.form(f"crm_details_{p['id']}"):
            notes = st.text_area("Fact Find", value=crm.text(p.get("factfind")), height=240)
            coverage = st.text_area("現有保障", value=crm.text(p.get("coverage")))
            link = st.text_input("私人計劃書／PDF 連結（HTTPS）", value=url).strip()
            if st.form_submit_button("儲存客戶資料", type="primary"):
                try:
                    host = urlsplit(link).hostname
                except ValueError:
                    host = None
                if link and (not link.startswith("https://") or not host):
                    st.error("請填寫完整 HTTPS 網址。")
                    return
                fields = dict(coverage=coverage, proposal_url=link, factfind=notes)
                if save(lambda: prospects.update_prospect(p["id"], fields, username=user), "客戶資料已更新"):
                    st.rerun()


def _link(user, row):
    st.caption("請核對姓名、日期同內容。每次只會連結你揀嘅一筆紀錄。")
    sheet = st.radio("來源", ["activities", "followups"] if row.prospect_id else ["activities"],
                     format_func=lambda k: "打卡" if k == "activities" else "跟進", horizontal=True)
    records = {r["id"]: r for r in crm.unlinked(user, sheet)}
    if not records:
        st.caption("暫時冇未配對紀錄。")
        return
    def label(key):
        r = records[key]
        return f"{r.get('date') or r.get('next_date')} · {r.get('person') or r.get('type')} · #{key}"
    rid = st.selectbox("選擇紀錄", list(records), format_func=label, index=None)
    if rid is not None:
        st.text(records[rid].get("note") or records[rid].get("next_action") or "—")
        if st.button(f"確認連結到 {row['name']} · #{row.case_id[:6]}", key=f"link_{sheet}_{rid}"):
            try:
                if save(lambda: crm.link_legacy(user, sheet, rid, row.customer_id, row.case_id), "已配對"):
                    st.rerun()
            except ValueError as e:
                st.error(str(e))
