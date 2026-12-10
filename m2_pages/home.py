"""M+2 page section: home.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

# ─── Pages ───────────────────────────────────────────────────────────────────
def _render_admin_ops_desk(*, due_count: int = 0) -> None:
    """Leader/Admin home: weekly shortfall, Iris CTA, weekly settlement."""
    st.markdown("### 作戰台")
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

    k1, k2, k3 = st.columns(3)
    k1.metric("今日要跟", due_count)
    k2.metric("欠本週活動", len(short))
    k3.metric("有卡案同事", stuck_n)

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
    if short.empty:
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
            "獎罰唔包 Tim（分數照顯示）；暫時唔計 KK。"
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
    """One follow-up card with mark-done control.

    When ``show_owner`` is True (Admin / Leader home), show which colleague owns the case.
    """
    nd = row.get("next_date")
    try:
        nd_str = pd.to_datetime(nd).strftime("%Y-%m-%d") if pd.notna(nd) else "—"
    except Exception:
        nd_str = str(nd or "—")
    today = datetime.date.today()
    try:
        overdue = pd.notna(nd) and pd.to_datetime(nd).date() < today
    except Exception:
        overdue = False
    due_today = False
    try:
        due_today = pd.notna(nd) and pd.to_datetime(nd).date() == today
    except Exception:
        pass
    flag = "🔴 已過期" if overdue else ("🟡 今日到期" if due_today else "🟢 即將")
    track = str(row.get("track") or "")
    person = str(row.get("person") or "")
    stage = str(row.get("stage") or "")
    action = str(row.get("next_action") or "")
    owner = str(row.get("username") or "").strip()
    owner_bit = f" · **{owner}**" if show_owner and owner else ""
    st.markdown(
        f"**{flag} · {person}**{owner_bit}（{track}｜{stage}）  \n"
        f"Next：{action}  \n"
        f"日期：`{nd_str}`"
    )
    rid = row.get("id")
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("✓ 已跟進", key=f"{key_prefix}_done_{rid}", use_container_width=True):
            mark_followup_done(rid)
            st.toast(f"已完成：{person}", icon="✅")
            st.rerun()
    with c2:
        if st.button("去打卡更新", key=f"{key_prefix}_go_{rid}", use_container_width=True):
            go_menu(
                "📝 打卡 Check-in",
                ci_prefill_person=person,
                ci_prefill_track=track,
            )
    with c3:
        if st.button("問 AI Tim", key=f"{key_prefix}_coach_{rid}", use_container_width=True):
            go_menu(
                "🧠 AI Tim",
                coach_tim_pending=(
                    f"幫我跟進呢單：{person}（{track}｜{stage}）"
                    + (f"｜同事 {owner}" if owner else "")
                    + f"。Next action：{action or '未填'}；日期：{nd_str}。"
                    "請俾我今日具體講法同下一步。"
                ),
            )
    st.divider()


def _html_member_home_scorecard(m: dict) -> str:
    """Self-contained scorecard HTML (Streamlit markdown drops page CSS)."""
    pct = min(max(float(m.get("mdrt_pct") or 0), 0.0), 100.0)
    mtd = f"${float(m.get('mtd_fyc') or 0):,.0f}"
    ytd = f"${float(m.get('ytd_fyc') or 0):,.0f}"
    mdrt_pct_txt = f"{float(m.get('mdrt_pct') or 0):.0f}%"
    progress = float(m.get("mdrt_progress") or 0)
    target = float(m.get("mdrt_target") or 0)
    remaining = float(m.get("mdrt_remaining") or 0)
    if m.get("mdrt_met"):
        mdrt_hint = f"已有 ${progress:,.0f}／目標 ${target:,.0f} · 已達標 ✓"
        mdrt_hint_color = "#059669"
    else:
        mdrt_hint = f"尚欠 ${remaining:,.0f} · 目標 ${target:,.0f}"
        mdrt_hint_color = "#7A6420"
    recruit = int(m.get("recruit") or 0)
    recruit_target = max(int(m.get("recruit_target") or 0), 1)
    recruit_left = int(m.get("recruit_remaining") or 0)
    recruit_pct = min(100.0, recruit / recruit_target * 100.0)
    if recruit_left > 0:
        recruit_hint = f"仲要請 {recruit_left} 人先達標"
        recruit_hint_color = "#B45309"
    else:
        recruit_hint = "招募目標已達標 ✓"
        recruit_hint_color = "#059669"
    month = _esc(m.get("month") or "")
    wk_count = int(m.get("wk_count") or 0)
    wk_score = int(m.get("wk_score") or 0)
    wk_ok = wk_count >= WEEKLY_MIN_ACTS
    wk_chip_bg = "#D1FAE5" if wk_ok else "#FEF3C7"
    wk_chip_fg = "#065F46" if wk_ok else "#92400E"
    wk_chip = f"本週活動 {wk_count}/{WEEKLY_MIN_ACTS} · {wk_score} 分"
    return f"""
<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  html, body {{ margin:0; padding:0; background:transparent; overflow:visible;
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; color:#1C2430; }}
  .sc {{ display:flex; flex-direction:column; gap:12px; padding:2px 0 6px; }}
  .card {{
    background:#FFFFFF; border:1px solid #E6E8EC; border-radius:16px;
    padding:16px 16px 14px; box-shadow:0 8px 22px rgba(28,36,48,.06);
  }}
  .card-gold {{ border-left:4px solid #C5A028; }}
  .k {{ font-size:11px; letter-spacing:.06em; text-transform:uppercase;
       color:#6B7280; font-weight:650; margin:0 0 6px; }}
  .v {{ font-family:Georgia,'Times New Roman',serif; font-size:34px;
       color:#1C2430; line-height:1.15; font-variant-numeric:tabular-nums; }}
  .v-sm {{ font-size:26px; }}
  .split {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-top:2px; }}
  .hint {{ font-size:13px; line-height:1.45; margin-top:10px; color:{mdrt_hint_color}; font-weight:600; }}
  .hint-rec {{ color:{recruit_hint_color}; }}
  .bar {{ background:#F1F3F5; border-radius:999px; height:10px; overflow:hidden; margin-top:10px; }}
  .bar > i {{ display:block; height:100%; background:linear-gradient(90deg,#D4AF37,#C5A028);
              border-radius:999px; }}
  .bar-rec > i {{ background:linear-gradient(90deg,#34D399,#059669); }}
  .meta {{ display:flex; justify-content:space-between; align-items:center; gap:8px; margin-top:2px; }}
  .chip {{ display:inline-block; font-size:12px; font-weight:650; padding:5px 10px;
           border-radius:999px; background:{wk_chip_bg}; color:{wk_chip_fg}; }}
  .sub {{ font-size:12px; color:#6B7280; margin-top:4px; }}
</style></head><body>
<div class="sc">
  <div class="card card-gold">
    <div class="k">本月完成 · {month}</div>
    <div class="v">{mtd}</div>
  </div>
  <div class="card">
    <div class="k">全年 · MDRT</div>
    <div class="split">
      <div>
        <div class="k">全年完成</div>
        <div class="v v-sm">{ytd}</div>
      </div>
      <div>
        <div class="k">MDRT 進度</div>
        <div class="v v-sm">{mdrt_pct_txt}</div>
      </div>
    </div>
    <div class="hint">{mdrt_hint}</div>
    <div class="bar"><i style="width:{pct:.1f}%;"></i></div>
    <div class="sub" style="margin-top:8px;">已有 ${progress:,.0f}／目標 ${target:,.0f}</div>
  </div>
  <div class="card">
    <div class="meta">
      <div>
        <div class="k">今年招募</div>
        <div class="v v-sm">{recruit} / {int(m.get('recruit_target') or 0)}</div>
      </div>
    </div>
    <div class="hint hint-rec">{recruit_hint}</div>
    <div class="bar bar-rec"><i style="width:{recruit_pct:.1f}%;"></i></div>
  </div>
  <div><span class="chip">{wk_chip}</span></div>
</div>
</body></html>
"""


def _render_member_home_scorecard(user: str) -> None:
    """After follow-ups: 本月 → 全年/MDRT → 招募 (iframe so CSS survives)."""
    try:
        m = member_home_metrics(user)
    except Exception:
        m = None
    if not m:
        st.info("業績數據暫時未能載入。")
        return

    st.markdown("### 我的業績")
    # Same pattern as Dashboard KPIs — markdown strips custom CSS classes
    components.html(
        _html_member_home_scorecard(m),
        height=470 if MOBILE else 420,
        scrolling=False,
    )


def page_home():
    user = st.session_state["user"]
    role = st.session_state.get("role") or "Member"
    # Admin / Leader see every colleague's overdue + due follow-ups
    from tt_core.coach_writes import is_admin as _is_admin_home

    is_admin_home = _is_admin_home(role, user)
    is_guest_home = is_guest_account(user, role)
    is_member_home = role == "Member" and not is_admin_home and not is_guest_home
    team = get_data("Yearly")

    hero_sub = f"你好，{user}"
    if is_guest_home:
        hero_sub = f"試用帳號 · {user}"
    st.markdown(
        f"""
        <div class="tt-hero">
          <div class="tt-kicker">{BRAND_APP if MOBILE else BRAND_SYSTEM}</div>
          <h1 style="margin:0;">{"試用主頁" if is_guest_home else "今日行動清單"}</h1>
          <p class="tt-sub">{hero_sub}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if is_guest_home:
        st.info(
            "呢個係試用帳號，唔會出現喺打卡／業績／招募團隊名單。"
            "可以試客戶工具、常用表格、季度優惠同 AI Tim。"
        )
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🧰 客戶工具", type="primary", use_container_width=True, key="guest_go_client"):
                go_menu(CLIENT_TOOLS_MENU)
        with c2:
            if st.button("🧠 問 AI Tim", use_container_width=True, key="guest_go_coach"):
                go_menu("🧠 AI Tim", coach_tim_pending="介紹吓你可以幫我做咩？")
        st.markdown("")
        if st.button("登出", use_container_width=True, type="secondary", key="guest_home_logout"):
            _do_logout()
        return

    # World / HK headlines so the team sees today's big picture on login
    try:
        from tt_core.daily_news import render_daily_news

        render_daily_news(limit=5)
    except Exception:
        st.caption("今日重點新聞暫時未能顯示。")

    # Leader / Admin: whole-team follow-ups; Members: own only
    due = get_due_followups(None if is_admin_home else user)
    upcoming = get_upcoming_followups(None if is_admin_home else user, days=7)

    if is_admin_home:
        # Ops desk first: shortfall + Iris + weekly report, then team follow-ups
        calc = float(team["fyc"].sum()) if not team.empty else 0.0
        r1 = st.columns(2)
        r1[0].metric("Team SC", f"${get_team_sc(calc):,.0f}")
        r1[1].metric("Recruits", int(team["recruit"].sum()) if not team.empty else 0)
        _render_admin_ops_desk(due_count=len(due))
    elif not is_member_home:
        # Non-member fallback (e.g. unexpected role)
        calc = float(team["fyc"].sum()) if not team.empty else 0.0
        r1 = st.columns(2)
        r1[0].metric("今日跟進", len(due))
        r1[1].metric("Team SC", f"${get_team_sc(calc):,.0f}")
        st.metric("Recruits", int(team["recruit"].sum()) if not team.empty else 0)

    # Members: follow-ups first (no KPI strip above the list)
    st.markdown("### 今日跟進事項" + ("（全隊）" if is_admin_home else ""))
    if due.empty:
        st.success("暫時冇逾期／今日到期項目 — 保持！")
    else:
        st.caption(
            f"共 {len(due)} 項（已過期或今日到期）"
            + (" · 含所有同事" if is_admin_home else "")
        )
        for _, row in due.iterrows():
            _render_followup_item(
                row, key_prefix="home_due", show_owner=is_admin_home
            )

    st.markdown("### 未來 7 日" + ("（全隊）" if is_admin_home else ""))
    if upcoming.empty:
        st.info("未有未來 7 日跟進。去打卡時記得填 Next action + 日期。")
    else:
        for _, row in upcoming.iterrows():
            _render_followup_item(
                row, key_prefix="home_up", show_owner=is_admin_home
            )

    # Member scorecard sits under the action list
    if is_member_home:
        _render_member_home_scorecard(user)

    # Stack on mobile — 3 narrow columns made taps unreliable / easy to miss
    if MOBILE:
        if st.button("＋ 去打卡（做數／招募）", type="primary", use_container_width=True, key="home_go_checkin"):
            go_menu("📝 打卡 Check-in")
        if st.button("📋 準客戶名單", use_container_width=True, key="home_go_prospects"):
            go_menu("📋 準客戶名單")
        if st.button("🧠 問 AI Tim", use_container_width=True, key="home_go_coach"):
            pending = (
                f"幫我排今日優先次序，先從 {due.iloc[0].get('person')} 開始點跟？"
                if not due.empty
                else "根據我而家嘅 M+2 數據，今日最應該做咩？"
            )
            go_menu("🧠 AI Tim", coach_tim_pending=pending)
        if is_admin_home and st.button(
            "🧰 客戶工具", use_container_width=True, key="home_go_client_tools"
        ):
            go_menu(CLIENT_TOOLS_MENU)
    else:
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("＋ 去打卡（做數／招募）", type="primary", use_container_width=True, key="home_go_checkin"):
                go_menu("📝 打卡 Check-in")
        with b2:
            if st.button("📋 準客戶名單", use_container_width=True, key="home_go_prospects"):
                go_menu("📋 準客戶名單")
        with b3:
            if st.button("🧠 問 AI Tim", use_container_width=True, key="home_go_coach"):
                pending = (
                    f"幫我排今日優先次序，先從 {due.iloc[0].get('person')} 開始點跟？"
                    if not due.empty
                    else "根據我而家嘅 M+2 數據，今日最應該做咩？"
                )
                go_menu("🧠 AI Tim", coach_tim_pending=pending)

    with st.expander("團隊最新動態", expanded=False):
        acts = get_all_act().head(5)
        users_df = get_team_users()
        if acts.empty:
            st.info("暫時未有動態。")
        else:
            acts = pd.merge(acts, users_df[["username", "avatar"]], on="username", how="left")
            for _, row in acts.iterrows():
                act_date = pd.to_datetime(row["date"]).strftime("%Y-%m-%d")
                note_preview = str(row.get("note") or "").split("\n")[:3]
                st.markdown(
                    f"**{row['username']}** · {row['type']} · {act_date}  \n"
                    + "  \n".join(note_preview)
                )

    # Phone: logout is easy to miss in the collapsed sidebar
    if PHONE:
        st.markdown("")
        if st.button("登出", use_container_width=True, type="secondary", key="home_phone_logout"):
            _do_logout()
