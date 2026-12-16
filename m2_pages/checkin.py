"""M+2 page section: checkin.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def page_checkin():
    st.markdown("## 打卡中心")
    st.caption("記錄今次會面，跟進日期到時會喺主頁提醒你。")
    tab_new, tab_hist = st.tabs(["立即打卡", "團隊動態"], key="ci_tabs", on_change="rerun")

    with tab_new:
        prefill_track = st.session_state.pop("ci_prefill_track", None)
        prefill_person = st.session_state.pop("ci_prefill_person", None)
        track_options = [TRACK_SALES, TRACK_RECRUIT]
        if prefill_track in track_options:
            st.session_state["ci_track"] = prefill_track
        if "ci_track" not in st.session_state:
            st.session_state["ci_track"] = TRACK_SALES
        track = st.radio(
            "軌道",
            track_options,
            horizontal=True,
            key="ci_track",
        )
        types = SALES_ACTIVITY_TYPES if track == TRACK_SALES else RECRUIT_ACTIVITY_TYPES
        stages = SALES_STAGES if track == TRACK_SALES else RECRUIT_STAGES
        person_label = "客戶名稱" if track == TRACK_SALES else "準增員／新人名稱"
        default_ff = get_note_template("")
        if prefill_person is not None:
            st.session_state["ci_person"] = str(prefill_person)
        if "ci_person" not in st.session_state:
            st.session_state["ci_person"] = ""

        # Changing the generation only on success keeps input after a validation error.
        generation = st.session_state.get("ci_generation", 0)
        with st.form(f"checkin_pipeline_{generation}"):
            st.markdown("#### 會面資料")
            left, right = st.columns(2)
            person = left.text_input(person_label, placeholder="例如：陳生／陳太", key="ci_person")
            d = right.date_input("活動日期", value=datetime.date.today(), key=f"ci_date_{generation}")
            left, right = st.columns(2)
            t = left.selectbox("活動種類", types, key=f"ci_type_{track}_{generation}")
            stage = right.selectbox("現時階段", stages, key=f"ci_stage_{track}_{generation}")
            st.markdown("#### 下次跟進")
            left, right = st.columns([2, 1])
            next_action = left.text_input(
                "下一步（必填）", placeholder="例如：WhatsApp 約簽單／帶去見經理",
                key=f"ci_next_{generation}",
            )
            next_date = right.date_input(
                "跟進日期（必填）", value=datetime.date.today() + datetime.timedelta(days=3),
                key=f"ci_follow_{generation}",
            )
            factfind = st.text_area(
                "Fact find background（15 條）",
                value=default_ff,
                height=228,
                key=f"ci_notes_{generation}",
            )
            submitted = st.form_submit_button("提交打卡", type="primary", use_container_width=True)
            if submitted:
                if not str(person or "").strip():
                    st.error(f"請填寫{person_label}")
                elif not str(next_action or "").strip():
                    st.error("請填寫下一步跟進行動")
                elif not next_date:
                    st.error("請選擇跟進日期")
                else:
                    try:
                        add_pipeline_checkin(
                            st.session_state["user"],
                            act_date=d,
                            act_type=t,
                            track=track,
                            person=person,
                            stage=stage,
                            next_action=next_action,
                            next_date=next_date,
                            factfind=factfind,
                        )
                        st.session_state["ci_generation"] = generation + 1
                        st.session_state["ci_prefill_person"] = ""
                        st.toast("已記錄打卡及下一步跟進", icon="✅")
                        st.rerun()
                    except Exception as e:
                        st.error(f"提交失敗：{e}")

    if not tab_hist.open:
        return
    with tab_hist:
        users_df = get_team_users()
        filter_user = st.multiselect(
            "篩選同事", options=users_df["username"].unique().tolist() if not users_df.empty else []
        )
        all_acts = get_all_act()
        if all_acts.empty:
            st.info("暫無動態")
            return
        all_acts = pd.merge(all_acts, users_df[["username", "avatar"]], on="username", how="left")
        display_df = all_acts[all_acts["username"].isin(filter_user)] if filter_user else all_acts
        limit = st.session_state.get("ci_history_limit", 20)
        for _, row in display_df.head(limit).iterrows():
            act_date = pd.to_datetime(row["date"]).strftime("%Y-%m-%d")
            act_time = (
                pd.to_datetime(row["timestamp"]).strftime("%H:%M") if row.get("timestamp") else ""
            )
            avatar_url = (
                row["avatar"]
                if isinstance(row.get("avatar"), str) and str(row["avatar"]).startswith("http")
                else f"https://ui-avatars.com/api/?background=random&color=fff&name={row['username']}"
            )
            card_class, badge_class = get_activity_style(row["type"])
            st.markdown(
                f"""
                <div class="activity-card {card_class}">
                  <div class="act-header">
                    <div style="display:flex;align-items:center;">
                      <img loading="lazy" src="{_esc_html(avatar_url)}" class="act-avatar">
                      <div><div class="act-name">{_esc_html(row['username'])}</div>
                      <div class="act-time">{act_date} {act_time}</div></div>
                    </div>
                    <div class="act-badge {badge_class}">{_esc_html(row['type'])}</div>
                  </div>
                  <div class="act-content">{_esc_html(row['note']).replace(chr(10), '<br>')}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        if len(display_df) > limit and st.button(f"顯示更多動態（尚有 {len(display_df) - limit} 則）"):
            st.session_state["ci_history_limit"] = limit + 20
            st.rerun()
