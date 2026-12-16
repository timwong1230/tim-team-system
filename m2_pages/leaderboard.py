"""M+2 page section: leaderboard.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def _section_monthly():
    """每月業績 content (used inside 業績龍虎榜 tabs)."""
    m = st.selectbox(
        "月份",
        [f"2026-{i:02d}" for i in range(1, 13)],
        index=datetime.date.today().month - 1,
        key="perf_lb_month",
    )
    df = get_data(month=m)
    if df.empty:
        st.info("本月暫無數據 — Leader 可用「業績報告同步」匯入 Daily production。")
        return

    month_total = float(df["fyc"].sum())
    leaders = df.sort_values(by="fyc", ascending=False)
    top_name = str(leaders.iloc[0]["username"]) if not leaders.empty else "—"
    top_fyc = float(leaders.iloc[0]["fyc"]) if not leaders.empty else 0.0

    summary_html = f"""
<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
  body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:transparent;}}
  .box{{background:linear-gradient(145deg,#1C2430,#2C3A4E);color:#F8F4EA;border-radius:16px;padding:16px 16px 14px;}}
  .k{{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:#D4AF37;margin-bottom:6px;}}
  .v{{font-family:Georgia,serif;font-size:30px;line-height:1.2;}}
  .s{{margin-top:8px;color:rgba(248,244,234,.78);font-size:13px;}}
</style></head><body>
<div class="box">
  <div class="k">{m} 團隊 MTD_Comp_FYC</div>
  <div class="v">${month_total:,.0f}</div>
  <div class="s">月冠：{ _esc(top_name) } · ${top_fyc:,.0f}</div>
</div>
</body></html>
"""
    components.html(summary_html, height=120, scrolling=False)

    st.markdown("### 本月排行")
    st.caption(
        "按該月 **MTD_Comp_FYC**（Completion）排名 · 唔用 MTD_Sub_FYC · "
        "進度條對比本月最高（至少 $20,000 尺度）。"
        "若數字唔啱，請去「業績報告同步」重新同步最新 Daily production。"
    )
    render_rank_cards(df, mode="monthly", month_label=m)


def _section_year_goal():
    """年度挑戰 content (used inside 業績龍虎榜 tabs)."""
    q1_df = get_q1_data()
    st.markdown(
        f"""
        <div class="challenge-header-box">
          <strong>Q1 {Q1_TARGET:,} Challenge（1/1 – 31/3）</strong><br>
          第一季累積 FYC 達 HK$ {Q1_TARGET:,} — MDRT 入場券。
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not q1_df.empty:
        for _, r in q1_df.sort_values(by="q1_total", ascending=False).iterrows():
            progress = min(r["q1_total"] / Q1_TARGET, 1.0) if Q1_TARGET else 0
            st.markdown(
                f"""
                <div class="tt-card" style="margin-bottom:10px;display:flex;gap:14px;align-items:center;">
                  <img src="{r['avatar']}" style="width:52px;height:52px;border-radius:50%;object-fit:cover;">
                  <div style="flex:1;">
                    <div style="font-weight:700;">{r['username']}</div>
                    <div>${r['q1_total']:,.0f}</div>
                    <div class="tt-progress-wrap"><div class="tt-progress-bar" style="width:{progress*100}%;"></div></div>
                    <div class="tt-hint">Target: ${Q1_TARGET:,} ({progress*100:.1f}%)</div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    else:
        st.info("暫無 Q1 業績數據")

    st.markdown("### 年度獎賞")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            '<div class="reward-card-premium"><span class="reward-icon">🚀</span>'
            '<p class="reward-title-p">1st MDRT</p><p class="reward-prize-p">$20,000 Cash</p>'
            '<p class="reward-desc-p">首位完成 $512,800 FYC 者獨得</p></div>',
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            '<div class="reward-card-premium"><span class="reward-icon">👑</span>'
            '<p class="reward-title-p">Top FYC 冠軍</p><p class="reward-prize-p">$10,000 Cash</p>'
            '<p class="reward-desc-p">全年業績最高者 (需 Min. 180,000 FYC)</p></div>',
            unsafe_allow_html=True,
        )
    c3, c4 = st.columns(2)
    with c3:
        st.markdown(
            '<div class="reward-card-premium"><span class="reward-icon">✈️</span>'
            '<p class="reward-title-p">招募冠軍</p><p class="reward-prize-p">雙人來回機票</p>'
            '<p class="reward-desc-p">全年招募人數最多者 (需 Min. 2人)</p></div>',
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            '<div class="reward-card-premium"><span class="reward-icon">🍽️</span>'
            '<p class="reward-title-p">Monthly Star</p><p class="reward-prize-p">Tim 請食飯</p>'
            '<p class="reward-desc-p">單月 FYC 最高者 (需 Min. $20k)</p></div>',
            unsafe_allow_html=True,
        )


def _render_stuck_case_rows(stuck: pd.DataFrame, *, key_prefix: str) -> None:
    """Show coaching progress; only the owner sees and updates the actual case."""
    from tt_core.privacy import action_label, case_progress

    if stuck is None or stuck.empty:
        st.success("呢度暫時冇逾期／今日要跟嘅案。")
        return
    viewer = st.session_state.get("user")
    for _, row in stuck.iterrows():
        owner = str(row.get("username") or "")
        mine = bool(viewer and owner == viewer)
        if not mine and not is_leader:
            continue
        nd = row.get("next_date")
        try:
            nd_str = pd.to_datetime(nd).strftime("%Y-%m-%d") if pd.notna(nd) else "—"
        except Exception:
            nd_str = "—"
        overdue = int(row.get("overdue_days") or 0)
        flag = "🔴" if overdue > 0 else "🟡"
        if not mine:
            status = f"逾期 {overdue} 日" if overdue else "今日到期"
            st.markdown(
                f"{flag} **{owner}**（{case_progress(row)}） · {status}  \n"
                f"Next：{action_label(row.get('next_action'))} · 日期 `{nd_str}`"
            )
            st.divider()
            continue
        person = str(row.get("person") or "")
        track = str(row.get("track") or "")
        stage = str(row.get("stage") or "")
        action = str(row.get("next_action") or "")
        reason = str(row.get("stuck_reason") or "")
        owner_bit = f"**{owner}** · " if owner and key_prefix.startswith("team") else ""
        st.markdown(
            f"{flag} {owner_bit}**{person}**（{track}｜{stage}）  \n"
            f"卡關：{reason}  \n"
            f"Next：{action} · 日期 `{nd_str}`"
        )
        rid = row.get("id")
        b1, b2 = st.columns(2)
        with b1:
            if st.button("✓ 已跟進", key=f"{key_prefix}_done_{rid}", use_container_width=True):
                mark_followup_done(rid)
                st.toast(f"已完成：{person}", icon="✅")
                st.rerun()
        with b2:
            if st.button("去打卡更新", key=f"{key_prefix}_go_{rid}", use_container_width=True):
                go_menu(
                    "📝 打卡 Check-in",
                    ci_prefill_person=person,
                    ci_prefill_track=track,
                )
        st.divider()


def _section_weekly_challenge():
    """每週挑戰 content (used inside 業績龍虎榜 tabs)."""
    from tt_core.weekly_report import eligible_frame, filter_checkin_challenge

    df, start, end = get_weekly_data()
    # Temporary skips (e.g. KK) out of challenge board + prize pool
    board = filter_checkin_challenge(df)
    st.caption(f"本週結算區間：{start} ~ {end} · 暫時唔計 KK")
    st.markdown(
        f"""
        <div class="challenge-header-box">
          <strong>遊戲規則</strong>
          <ul>
            <li>結算：逢星期日晚 23:59</li>
            <li>每週活動少於 <strong>{WEEKLY_MIN_ACTS} 次</strong> → 罰款 ${WEEKLY_PENALTY}</li>
            <li>罰款注入獎金池，由最高分者獨得</li>
            <li>獎罰唔包 Tim；暫時唔計 KK</li>
            <li>經理視圖會對住<strong>卡案清單</strong>（未跟案），唔淨係打卡次數</li>
          </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )

    show_rank = True
    if is_leader:
        tab_rank, tab_coach = st.tabs(["本週排行", "經理視圖"])
    else:
        tab_rank = st.container()
        tab_coach = None

    with tab_rank:
        if board.empty:
            st.info("本週暫無數據")
            show_rank = False
        if show_rank:
            # Prize pool / MVP among members who can be fined (excl. Tim + skips)
            elig = eligible_frame(board)
            pool_src = elig if not elig.empty else board
            max_score = pool_src["wk_score"].max() if not pool_src.empty else 0
            winners = (
                pool_src[pool_src["wk_score"] == max_score]
                if max_score > 0
                else pd.DataFrame()
            )
            pool = (
                len(pool_src[pool_src["wk_count"] < WEEKLY_MIN_ACTS]) * WEEKLY_PENALTY
                if not pool_src.empty
                else 0
            )
            st.markdown(
                f"### Prize Pool: <span style='color:#C5A028'>${pool if pool > 0 else WEEKLY_PENALTY}</span>",
                unsafe_allow_html=True,
            )
            if not winners.empty and max_score > 0:
                names = "、".join(str(u) for u in winners["username"].tolist())
                st.caption(f"本週暫時領先：👑 {names}")
            render_challenge_cards(board)

    if is_leader and tab_coach is not None:
        with tab_coach:
            st.caption(
                "一人一頁睇活動分、本月 FYC 同未跟案。"
                "同事嘅個案只顯示階段、下一步類別同到期進度。"
            )
            overview = get_team_coach_overview()
            stuck_all = get_stuck_cases()

            c1, c2, c3 = st.columns(3)
            c1.metric("團隊卡案", int(len(stuck_all)))
            c2.metric(
                "欠活動人數",
                int(overview["needs_acts"].sum()) if not overview.empty else 0,
            )
            c3.metric(
                "有卡案同事",
                int((overview["stuck_count"] > 0).sum()) if not overview.empty else 0,
            )

            sub_stuck, sub_one = st.tabs(["卡案清單", "一人一頁"])

            with sub_stuck:
                st.markdown("#### 全隊未跟／逾期案")
                if overview.empty:
                    st.info("未有成員資料。")
                else:
                    hot = overview[overview["stuck_count"] > 0]
                    if hot.empty:
                        st.success("全隊暫無逾期卡案 — 加油！")
                    else:
                        for _, r in hot.iterrows():
                            st.markdown(
                                f"- **{r['username']}**：{int(r['stuck_count'])} 宗卡案"
                                f"（最長過期 {int(r['max_overdue'])} 日）"
                                f" · 本週 {int(r['wk_count'])}/{WEEKLY_MIN_ACTS} 次"
                                f" · MTD FYC ${float(r['mtd_fyc']):,.0f}"
                            )
                st.markdown("##### 明細")
                _render_stuck_case_rows(stuck_all, key_prefix="team_stuck")

            with sub_one:
                members = (
                    overview["username"].tolist()
                    if not overview.empty
                    else get_team_users()
                    .query("role == 'Member'")["username"]
                    .astype(str)
                    .tolist()
                )
                if not members:
                    st.info("未有成員。")
                else:
                    default_idx = 0
                    pick = st.selectbox("揀同事", members, index=default_idx, key="coach_member_pick")
                    pack = get_coach_member_pack(pick)
                    st.markdown(f"### {pick}")
                    r1 = st.columns(2)
                    r1[0].metric("本週活動分", pack["wk_score"])
                    r1[1].metric("本週次數", f'{pack["wk_count"]}/{WEEKLY_MIN_ACTS}')
                    r2 = st.columns(2)
                    r2[0].metric("本月 FYC", f'${pack["mtd_fyc"]:,.0f}')
                    r2[1].metric("未跟案", pack["stuck_count"])
                    st.caption(
                        f"YTD FYC ${pack['ytd_fyc']:,.0f} · 全年活動分 {pack['year_score']}"
                        f" · 進行中跟進 {pack['open_followups']} 宗 · {pack['month']}"
                    )
                    if pack["needs_acts"]:
                        st.warning(
                            f"本週活動未達 {WEEKLY_MIN_ACTS} 次 — 有罰款風險；"
                            "同時优先清卡案。"
                        )
                    st.markdown("#### 卡案清單（未跟／逾期）")
                    _render_stuck_case_rows(pack["stuck_cases"], key_prefix=f"one_{pick}")


def _section_recruit():
    """招募龍虎榜 content (used inside 龍虎榜 tabs)."""
    st.caption(f"按招募人數排名 · 年度目標每人 {RECRUIT_YEAR_TARGET} 人")
    df = get_data("Yearly")
    if df.empty:
        st.info("暫無招募數據")
        return
    render_recruit_cards(df)


def page_performance_leaderboard():
    """Merged 每週 / 每月 / 年度 / 招募 → 龍虎榜."""
    st.markdown("## 龍虎榜")
    st.caption("每週挑戰 · 每月業績 · 年度挑戰 · 招募 — 一個入口睇晒排名")
    tab_week, tab_month, tab_year, tab_rec = st.tabs(
        ["⚖️ 每週挑戰", "📅 每月業績", "🏆 年度挑戰", "🤝 招募"]
    )
    with tab_week:
        _section_weekly_challenge()
    with tab_month:
        _section_monthly()
    with tab_year:
        _section_year_goal()
    with tab_rec:
        _section_recruit()
