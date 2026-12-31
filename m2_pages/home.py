"""M+2 page section: home.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

# ─── Pages ───────────────────────────────────────────────────────────────────
def _render_admin_ops_desk(*, due_count: int = 0) -> None:
    """Leader/Admin home: weekly shortfall, Iris CTA, weekly settlement."""
    st.markdown("### 團隊概覽")
    overview = pd.DataFrame()
    try:
        overview = get_team_coach_overview()
    except Exception:
        overview = pd.DataFrame()

    try:
        short = weekly_activity_shortfall(overview)
    except Exception:
        short = pd.DataFrame()
    stuck_n = (
        int((overview["stuck_count"] > 0).sum())
        if not overview.empty and "stuck_count" in overview.columns
        else 0
    )

    team = get_data("Yearly")
    calc = float(team["fyc"].sum()) if not team.empty else 0.0
    recruits = int(team["recruit"].sum()) if not team.empty else 0
    st.html(
        f'<div class="tt-team"><div>Team SC<b>${get_team_sc(calc):,.0f}</b></div>'
        f'<div>團隊招募<b>{recruits}</b></div><div>今日要跟<b>{due_count}</b></div>'
        f'<div>有卡案同事<b>{stuck_n}</b></div></div>'
    )

    # Iris new-file CTA
    new_iris = None
    try:
        if get_daily_folder_id() or get_mdrt_folder_id():
            new_iris = has_new_inbox_file()
    except Exception:
        new_iris = None
    if new_iris:
        kind = new_iris.get("report_kind") or "daily"
        kind_label = "MDRT Progress" if kind == "mdrt" else "Daily Production"
        st.warning(
            f"Drive **{kind_label}** 有新檔：`{new_iris.get('name')}`",
            icon="📥",
        )
        if st.button(
            "去同步最新業績檔",
            type="primary",
            use_container_width=True,
            key="home_ops_iris_sync",
        ):
            go_menu("🔄 業績報告同步")
    else:
        sync = last_iris_sync()
        if sync:
            st.caption(f"Iris 上次同步：{str(sync.get('synced_at', ''))[:16]}")
        else:
            st.caption("Iris 尚未同步業績")

    st.markdown("#### 本週欠活動")
    if overview.empty:
        st.caption("暫未有團隊活動數據。")
    elif short.empty:
        st.success(f"全隊都達標（≥ {WEEKLY_MIN_ACTS} 次）— 保持！")
    else:
        st.caption(f"少於 {WEEKLY_MIN_ACTS} 次 · 結算前要追")
        for _, r in short.iterrows():
            need = max(0, WEEKLY_MIN_ACTS - int(r.get("wk_count") or 0))
            stuck_bit = (
                f" · 卡案 {int(r['stuck_count'])}"
                if int(r.get("stuck_count") or 0) > 0
                else ""
            )
            st.markdown(
                f"- **{r['username']}**：{int(r['wk_count'])}/{WEEKLY_MIN_ACTS}"
                f"（仲欠 {need}）{stuck_bit}"
            )
        if st.button("去龍虎榜經理視圖", use_container_width=True, key="home_ops_coach"):
            go_menu("🏅 龍虎榜")

    with st.expander("每週戰報（WhatsApp）", expanded=False):
        st.caption(
            "獎罰唔包 Tim（分數照顯示）；暫時唔計 Bella、Royce。"
            "無人罰款時 Tim 獎 $100 俾最高分同事；若 Tim 最高分則獎第 2 高。"
        )
        if st.button("生成上週結算戰報", key="home_ops_weekly_report"):
            from tt_core.weekly_report import build_weekly_settlement_report

            wk_df, start, end = get_last_week_data()
            report = build_weekly_settlement_report(wk_df, start, end)
            st.session_state["_home_weekly_report"] = report
        from tt_core.weekly_report import report_mentions_skipped

        report = st.session_state.get("_home_weekly_report")
        # Drop stale cached message that still lists KK / other skips
        if report and report_mentions_skipped(report):
            st.session_state.pop("_home_weekly_report", None)
            report = None
            st.info("舊戰報仍含暫時唔計嘅同事，請再撳「生成上週結算戰報」。")
        if report:
            st.code(report)
            st.link_button(
                "Send to WhatsApp",
                f"https://wa.me/?text={urllib.parse.quote(report)}",
            )


def _render_followup_item(row, *, key_prefix: str, show_owner: bool = False) -> None:
    """One follow-up card with shortcuts to record a result or open a case.

    When ``show_owner`` is True (Admin / Leader home), show which colleague owns the case.
    """
    # Both follow-up queries exclude missing dates and return timestamps.
    due_date = row["next_date"].date()
    nd_str = due_date.isoformat()
    today = datetime.date.today()
    if due_date < today:
        status, flag = "late", "已逾期"
    elif due_date == today:
        status, flag = "today", "今日到期"
    else:
        status, flag = "soon", "即將到期"
    short_date = nd_str[5:] if due_date.year == today.year else nd_str
    person = str(row.get("person") or "")
    action = str(row.get("next_action") or "")
    owner = str(row.get("username") or "").strip()
    from tt_core.customer_ui import open_profile, start_checkin, ask_coach
    from tt_core.customers import identity
    from tt_core.privacy import case_progress, action_label

    mine = owner == st.session_state["user"]
    progress = case_progress(row)
    meta = " · ".join(filter(None, [owner if show_owner else "", progress]))
    rid = row.get("id")
    try:
        cid, case = identity(row)
    except ValueError:
        st.caption("一項跟進缺少編號或負責同事，請先核對試算表。")
        return
    if not mine:
        person = f"個案 {case[:6]}"
        action = action_label(action)
    with st.container(key=f"task_{key_prefix}_{rid}", border=True):
        st.html(
            f'<div class="tt-task"><div><strong>{_esc_html(person)}</strong>'
            f'<small>{_esc_html(meta)}</small></div>'
            f'<div class="tt-due {status}">{flag} · {short_date}</div></div>'
            f'<div class="tt-action">{_esc_html(action) or "未填寫下一步"}</div>'
        )
        with st.container(horizontal=True, gap="xsmall"):
            if mine and st.button("記錄結果", icon=":material/edit_calendar:", key=f"{key_prefix}_go_{rid}"):
                start_checkin(cid, case)
            if st.button("客戶檔案" if mine else "睇進度", key=f"{key_prefix}_profile_{rid}"):
                open_profile(owner, cid, case)
            if st.button("問 AI Tim", icon=":material/auto_awesome:", key=f"{key_prefix}_coach_{rid}"):
                ask_coach(row)


def _render_member_home_scorecard(user: str) -> None:
    st.markdown("### 我的業績")
    try:
        m = member_home_metrics(user)
    except Exception:
        st.info("業績數據暫時未能載入。")
        return
    pct = float(m["mdrt_pct"])
    remaining = "已達標" if m["mdrt_met"] else f'尚欠 ${m["mdrt_remaining"]:,.0f}'
    count = m["wk_count"]
    bars = "".join(f'<i class="{"complete" if i < count else ""}"></i>' for i in range(WEEKLY_MIN_ACTS))
    recruit_hint = f'尚欠 {m["recruit_remaining"]} 人' if m["recruit_remaining"] else "已達標"
    st.html(f"""
        <div class="tt-score">
          <div class="tt-pair">
            <div>本月完成 · FYC<b>${m['mtd_fyc']:,.0f}</b></div>
            <div>全年完成 · FYC<b>${m['ytd_fyc']:,.0f}</b></div>
          </div>
          <div class="tt-mdrt">
            <div class="tt-ring" style="--pct:{min(100,max(0,pct)):.2f}%"><b>{pct:.0f}%</b></div>
            <div><strong>MDRT 進度</strong>
            <small>${m['mdrt_progress']:,.0f} / ${m['mdrt_target']:,.0f}</small>
            <em>{remaining}</em></div>
          </div>
          <div class="tt-row"><strong>本週活動</strong><b>{count} / {WEEKLY_MIN_ACTS} 次</b></div>
          <div class="tt-steps">{bars}</div>
          <small>累積 {m['wk_score']} 分</small>
          <div class="tt-row"><strong>今年招募</strong><b>{m['recruit']} / {m['recruit_target']} 人</b></div>
          <small>{recruit_hint}</small>
        </div>
    """)


def _followup_list(frame, prefix: str, team: bool) -> None:
    limit_key = f"{prefix}_limit"
    limit = st.session_state.get(limit_key, 6)
    for _, row in frame.head(limit).iterrows():
        _render_followup_item(row, key_prefix=prefix, show_owner=team)
    if len(frame) > limit and st.button(f"顯示更多（尚有 {len(frame) - limit} 項）", key=f"{prefix}_more"):
        st.session_state[limit_key] = limit + 6
        st.rerun()


def page_home():
    from tt_core.coach_writes import is_admin as _is_admin_home

    user = st.session_state["user"]
    role = st.session_state.get("role") or "Member"
    is_guest_home = is_guest_account(user, role)
    is_admin_home = _is_admin_home(role, user)
    today = datetime.date.today()
    day = f"{today.month} 月 {today.day} 日　星期{'一二三四五六日'[today.weekday()]}"
    if is_guest_home:
        subtitle = "試用主頁 · 探索客戶工具、常用表格同季度優惠"
        pending = "介紹吓你可以幫我做咩？"
    else:
        owner = None if is_admin_home else user
        due = get_due_followups(owner)
        upcoming = get_upcoming_followups(owner, days=7)
        late = int((due["next_date"] < pd.Timestamp(today)).sum()) if not due.empty else 0
        scope = "全隊 · " if is_admin_home else ""
        subtitle = f"{scope}逾期 {late}　今日到期 {len(due) - late}　未來 7 日 {len(upcoming)}"
        pending = "根據我而家嘅 M+2 數據，今日最應該做咩？"
    with st.container(key="home_banner"):
        st.html(
            f'<div class="tt-day">{day}</div><h1>你好，{_esc_html(user)}</h1>'
            f'<div class="tt-sub">{subtitle}</div>'
        )
        with st.container(horizontal=True, gap="small"):
            if is_guest_home:
                if st.button("客戶工具", type="primary", icon=":material/work:", key="guest_go_client"):
                    go_menu(CLIENT_TOOLS_MENU)
            else:
                if st.button("去打卡", type="primary", icon=":material/add:", key="home_go_checkin"):
                    go_menu("📝 打卡 Check-in")
                if st.button("客戶中心", icon=":material/contacts:", key="home_go_prospects"):
                    go_menu("👤 客戶中心")
            if st.button("問 AI Tim", icon=":material/auto_awesome:", key="home_go_coach"):
                go_menu("🧠 AI Tim", coach_tim_pending=pending)
            if is_admin_home and MOBILE and st.button("客戶工具", key="home_go_client_tools"):
                go_menu(CLIENT_TOOLS_MENU)

    if is_guest_home:
        st.info("試用帳戶不會出現喺打卡、業績同招募團隊名單。")
        if st.button("登出", key="guest_home_logout"):
            _do_logout()
        return

    from tt_core.insights_ui import render_coaching

    agenda, summary = st.columns([1.48, 1], gap="medium")
    with agenda:
        st.markdown("### 今日跟進事項" + ("（全隊）" if is_admin_home else ""))
        if due.empty:
            st.success("今日同逾期嘅項目都已經跟進完。")
        else:
            _followup_list(due, "home_due", is_admin_home)
        future = st.expander(f"未來 7 日 · {len(upcoming)} 項", key="home_future", on_change="rerun")
        if future.open:
            with future:
                if upcoming.empty:
                    st.caption("未有跟進安排。打卡時填上下一步同日期，提醒就會喺呢度出現。")
                else:
                    _followup_list(upcoming, "home_up", is_admin_home)
    with summary:
        render_coaching(user, is_admin_home, due, upcoming)
        if is_admin_home:
            _render_admin_ops_desk(due_count=len(due))
        else:
            _render_member_home_scorecard(user)

        news = st.expander("今日重點新聞", icon=":material/newspaper:", key="home_news", on_change="rerun")
        if news.open:
            with news:
                from tt_core.daily_news import render_daily_news

                render_daily_news(limit=5)

        feed = st.expander("團隊最新動態", icon=":material/groups:", key="home_feed", on_change="rerun")
        if feed.open:
            with feed:
                acts = get_all_act().head(5)
                if acts.empty:
                    st.caption("暫時未有動態。")
                for _, row in acts.iterrows():
                    act_date = pd.to_datetime(row["date"]).strftime("%Y-%m-%d")
                    st.markdown(f"**{row['username']}** · {row['type']} · {act_date}")
                    st.caption(f"{row['points']} 分")

    if PHONE and st.button("登出", width="stretch", key="home_phone_logout"):
        _do_logout()
