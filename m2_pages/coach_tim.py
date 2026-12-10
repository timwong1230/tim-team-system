"""M+2 page section: coach_tim.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def page_coach_tim():
    """AI Tim chat — personal M+2 context (Telegram-style team bot)."""
    try:
        from tt_core import coach_tim as ct
        from tt_core import coach_jobs as cj
    except Exception as e:
        st.error(f"AI Tim 未能載入：{e}")
        return

    user = st.session_state["user"]
    role = st.session_state.get("role") or "Member"
    # Apply any finished background answer as soon as we enter this page
    try:
        cj.sync_job_into_session(user)
    except Exception:
        pass
    ai_on = ct.llm_configured()
    provider = ct.llm_provider()
    job = cj.get_job(user)
    job_running = bool(job and job.get("status") == "running")

    st.markdown("## 🧠 AI Tim")
    if job_running:
        st.info(
            f"AI Tim 背景諗緊：「{str(job.get('question') or '')[:48]}」——"
            "你可以去其他版面做嘢，返嚟就有答案。"
        )
        if st.button("取消等待／解鎖對話", use_container_width=True, key="ct_cancel_job"):
            cj.cancel_job(user, reason="已取消等待")
            cj.sync_job_into_session(user)
            st.session_state.pop("coach_tim_job_running", None)
            st.toast("已取消，可以再問", icon="ℹ️")
            st.rerun()
    elif ai_on:
        st.success(
            "AI Tim 已接通——按你嘅業績、跟進同準客戶即時答。"
            "問完可以離開呢頁，佢會喺背景繼續答。"
        )
    else:
        st.info("AI Tim 就緒——問跟進、活動同下一步都得。（未接 AI key 時用教練模板）")
    st.caption(
        "每次對話會讀你嘅今日要跟、本週活動、MDRT／Extra 10 同準客戶——"
        "問下一步點做、拆邊單都得。"
    )

    try:
        ctx = ct.build_coach_context(user, role=role)
    except Exception as e:
        st.warning(f"讀取 M+2 數據時部分失敗：{e}")
        ctx = {
            "username": user,
            "role": role,
            "ytd_fyc": 0,
            "extra10_open": False,
            "extra10_threshold": 88000,
            "extra10_remaining": 88000,
            "mdrt_progress": 0,
            "mdrt_pct": 0,
            "mdrt_remaining": 0,
            "mdrt_target": 512800,
            "wk_count": 0,
            "wk_score": 0,
            "wk_min": 3,
            "wk_need": 3,
            "recruit": 0,
            "due": [],
            "upcoming": [],
            "prospects": [],
        }

    with st.expander("而家讀到嘅我嘅 M+2 數據", expanded=False):
        st.markdown(ct.format_context_markdown(ctx))

    # Leader-only setup (provider details not shown to Members)
    if role == "Leader":
        # Expand if AI off OR last call failed (key saved but broken)
        last_err = st.session_state.get("_coach_tim_last_error") or ""
        with st.expander(
            "Leader：接通 AI 教練",
            expanded=(not ai_on) or bool(last_err),
        ):
            st.markdown(
                "全隊共用一把 AI key；同事只見「AI Tim」，唔會見到供應商名稱。\n\n"
                "去 [aistudio.google.com/apikey](https://aistudio.google.com/apikey) "
                "**Create API key** → 複製（而家可以係 `AQ…` 或 `AIza…`）→ 貼下面儲存 → 撳「測試連線」。"
            )
            g_existing = ct._secret_gemini_key()
            if g_existing:
                st.caption(f"已儲存：`{ct.mask_api_key(g_existing)}`")
            if last_err:
                st.error(f"上次 AI 連線失敗原因：{last_err}")
                err_l = last_err.lower()
                if (
                    "503" in last_err
                    or "404" in last_err
                    or "high demand" in err_l
                    or "timed out" in err_l
                    or "no longer available" in err_l
                ):
                    st.info(
                        "提示：Google 繁忙／舊模型停用唔代表 key 壞咗。"
                        "App 已改用 **gemini-3.8-flash**——再撳「測試連線」即可。"
                    )
            gem_key = st.text_input(
                "AI API key",
                value="",
                type="password",
                placeholder="貼 AI Studio 複製嘅 key（AQ… 或 AIza…）",
                key="ct_gemini_key_input",
            )
            g1, g2, g3 = st.columns(3)
            with g1:
                if st.button(
                    "儲存並接通 AI",
                    type="primary",
                    use_container_width=True,
                    key="ct_save_gemini",
                ):
                    raw = gem_key.strip()
                    if len(raw) >= 20:
                        if ct.save_gemini_api_key(raw):
                            st.session_state.pop("coach_tim_messages", None)
                            st.session_state.pop("_coach_tim_last_error", None)
                            st.toast("已儲存——請再撳「測試連線」", icon="✅")
                            st.rerun()
                        else:
                            st.error("儲存失敗，請再試。")
                    else:
                        st.warning("請貼完整 API key。")
            with g2:
                if st.button("測試連線", use_container_width=True, key="ct_test_ai"):
                    with st.spinner("測試 AI 連線…"):
                        ok, msg = ct.test_ai_connection()
                    if ok:
                        st.session_state.pop("_coach_tim_last_error", None)
                        st.success(msg)
                    else:
                        st.session_state["_coach_tim_last_error"] = msg
                        st.error(msg)
            with g3:
                if st.button("清除 AI key", use_container_width=True, key="ct_clear_gemini"):
                    ct.clear_gemini_api_key()
                    st.session_state.pop("coach_tim_messages", None)
                    st.session_state.pop("_coach_tim_last_error", None)
                    st.toast("已清除 AI key", icon="ℹ️")
                    st.rerun()

            with st.expander("（可選）其他 AI key", expanded=False):
                existing = ct._secret_openai_key()
                if existing:
                    st.caption(f"備用 key：`{ct.mask_api_key(existing)}`")
                new_key = st.text_input(
                    "備用 API key（sk-…）",
                    value="",
                    type="password",
                    placeholder="sk-…",
                    key="ct_api_key_input",
                )
                o1, o2 = st.columns(2)
                with o1:
                    if st.button("儲存備用 key", use_container_width=True, key="ct_save_key"):
                        if new_key.strip().startswith("sk-"):
                            ct.save_openai_api_key(new_key.strip())
                            st.session_state.pop("coach_tim_messages", None)
                            st.toast("已儲存", icon="✅")
                            st.rerun()
                        else:
                            st.warning("請貼 sk- 開頭嘅 key。")
                with o2:
                    if st.button("清除備用 key", use_container_width=True, key="ct_clear_key"):
                        ct.clear_openai_api_key()
                        st.session_state.pop("coach_tim_messages", None)
                        st.rerun()

            tg_default = ct.get_telegram_coach_url()
            tg_url = st.text_input(
                "（可選）Telegram AI Tim 連結",
                value=tg_default,
                placeholder="https://t.me/你的bot",
                key="ct_tg_url",
            )
            if st.button("儲存 Telegram 連結", use_container_width=True, key="ct_save_tg"):
                ct.save_telegram_coach_url(tg_url)
                st.toast("已儲存", icon="✅")
                st.rerun()

    tg_link = ct.get_telegram_coach_url()
    if tg_link:
        st.markdown(f"[亦可喺 Telegram 開 AI Tim]({tg_link})")

    # Phase 3: confirm-gated write card
    try:
        from tt_core import coach_writes as cw
    except Exception:
        cw = None

    write_pending = st.session_state.get("coach_tim_write_pending")
    if cw and write_pending:
        with st.expander(
            "待確認寫入（Phase 3）",
            expanded=True,
        ):
            st.markdown(cw.summarize_pending(write_pending))
            wtype = write_pending.get("type")
            payload = dict(write_pending.get("payload") or {})
            if wtype == cw.ACTION_CHECKIN:
                st.caption(
                    "打卡必須齊：名字、見面日期、Next action、跟進日期、階段、Fact find 15 條。"
                )
                track = st.selectbox(
                    "軌道",
                    [TRACK_SALES, TRACK_RECRUIT],
                    index=0
                    if payload.get("track") != TRACK_RECRUIT
                    else 1,
                    key="aitim_w_track",
                )
                stages = SALES_STAGES if track == TRACK_SALES else RECRUIT_STAGES
                types = (
                    SALES_ACTIVITY_TYPES if track == TRACK_SALES else RECRUIT_ACTIVITY_TYPES
                )
                payload["track"] = track
                payload["person"] = st.text_input(
                    "名字", value=str(payload.get("person") or ""), key="aitim_w_person"
                )
                try:
                    ad = datetime.date.fromisoformat(
                        str(payload.get("act_date") or "")[:10]
                    )
                except Exception:
                    ad = datetime.date.today()
                payload["act_date"] = str(
                    st.date_input("見面日期", value=ad, key="aitim_w_act_date")
                )
                act_i = (
                    types.index(payload["act_type"])
                    if payload.get("act_type") in types
                    else 0
                )
                payload["act_type"] = st.selectbox(
                    "活動種類", types, index=act_i, key="aitim_w_act_type"
                )
                st_i = (
                    stages.index(payload["stage"])
                    if payload.get("stage") in stages
                    else 0
                )
                payload["stage"] = st.selectbox(
                    "階段", stages, index=st_i, key="aitim_w_stage"
                )
                payload["next_action"] = st.text_input(
                    "Next action",
                    value=str(payload.get("next_action") or ""),
                    key="aitim_w_next",
                )
                try:
                    nd = datetime.date.fromisoformat(
                        str(payload.get("next_date") or "")[:10]
                    )
                except Exception:
                    nd = datetime.date.today() + datetime.timedelta(days=3)
                payload["next_date"] = str(
                    st.date_input("跟進日期", value=nd, key="aitim_w_next_date")
                )
                payload["factfind"] = st.text_area(
                    "Fact find（15 條要全部有答）",
                    value=str(payload.get("factfind") or cw.factfind_template()),
                    height=360,
                    key="aitim_w_ff",
                )
                write_pending = cw.build_pending(
                    cw.ACTION_CHECKIN,
                    payload,
                    username=user,
                    role=role,
                )
                st.session_state["coach_tim_write_pending"] = write_pending
                if write_pending.get("missing"):
                    st.warning("仲欠：" + "、".join(write_pending["missing"]))
                else:
                    st.success("資料已齊——可以確認執行。")
            elif wtype in (cw.ACTION_UPD_FYC, cw.ACTION_UPD_RECRUIT):
                if not cw.is_admin(role, user):
                    st.error("只有 Admin／Leader 可以確認改業績／招募數字。")
                else:
                    payload["target_user"] = st.text_input(
                        "對象同事",
                        value=str(payload.get("target_user") or ""),
                        key="aitim_w_target",
                    )
                    if wtype == cw.ACTION_UPD_FYC:
                        payload["month"] = st.text_input(
                            "月份 YYYY-MM",
                            value=str(
                                payload.get("month")
                                or datetime.date.today().strftime("%Y-%m")
                            ),
                            key="aitim_w_month",
                        )
                        payload["amount"] = st.number_input(
                            "FYC 金額",
                            value=float(payload.get("amount") or 0),
                            key="aitim_w_amt",
                        )
                    else:
                        payload["amount"] = st.number_input(
                            "招募人數",
                            value=int(float(payload.get("amount") or 0)),
                            step=1,
                            key="aitim_w_rec",
                        )
                    write_pending = cw.build_pending(
                        wtype, payload, username=user, role=role
                    )
                    st.session_state["coach_tim_write_pending"] = write_pending

            b1, b2 = st.columns(2)
            with b1:
                if st.button(
                    "確認執行寫入",
                    type="primary",
                    use_container_width=True,
                    key="aitim_confirm_write",
                    disabled=not bool(write_pending.get("ready")),
                ):
                    result = cw.execute_pending(write_pending)
                    if result.get("ok"):
                        st.session_state.pop("coach_tim_write_pending", None)
                        st.session_state.setdefault("coach_tim_messages", []).append(
                            {
                                "role": "assistant",
                                "content": f"✅ {result.get('message')}",
                            }
                        )
                        st.toast(result.get("message") or "已寫入", icon="✅")
                        st.rerun()
                    else:
                        st.error(result.get("error") or "寫入失敗")
            with b2:
                if st.button("取消寫入", use_container_width=True, key="aitim_cancel_write"):
                    st.session_state.pop("coach_tim_write_pending", None)
                    st.rerun()

    if "coach_tim_messages" not in st.session_state:
        st.session_state["coach_tim_messages"] = [
            {"role": "assistant", "content": ct.welcome_message(ctx)}
        ]

    q1, q2, q3 = st.columns(3)
    quick = None
    with q1:
        if st.button("今日優先做咩？", use_container_width=True, key="ct_q_today"):
            quick = "根據我而家嘅 M+2 數據，今日最應該做咩？請排優先次序。"
    with q2:
        if st.button("本週活動", use_container_width=True, key="ct_q_week"):
            quick = "我本週活動仲欠唔欠？點補最快？"
    with q3:
        if st.button("MDRT / Extra 10", use_container_width=True, key="ct_q_mdrt"):
            quick = "講下我 MDRT 同 Extra 10 進度，下一步點衝？"

    c_clear, c_draft = st.columns([1, 1])
    with c_clear:
        if st.button("清空對話", use_container_width=True, key="ct_clear"):
            st.session_state["coach_tim_messages"] = [
                {"role": "assistant", "content": ct.welcome_message(ctx)}
            ]
            st.rerun()
    with c_draft:
        if cw and st.button("開打卡待確認稿", use_container_width=True, key="ct_draft_checkin"):
            st.session_state["coach_tim_write_pending"] = cw.build_pending(
                cw.ACTION_CHECKIN,
                {
                    "track": TRACK_SALES,
                    "factfind": cw.factfind_template(),
                    "act_date": str(datetime.date.today()),
                },
                username=user,
                role=role,
            )
            st.rerun()

    for msg in st.session_state["coach_tim_messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    if job_running:
        with st.chat_message("assistant"):
            st.markdown(
                "_⋯ AI Tim 背景諗緊（約數十秒）。完成後呢度會自動出現答案；"
                "若太耐可撳上面「取消等待」。_"
            )

        @st.fragment(run_every=2)
        def _coach_page_poll() -> None:
            # Sweep + sync — unlocks if the job timed out in the background
            if cj.sync_job_into_session(user) or not cj.is_running(user):
                st.rerun()

        _coach_page_poll()

    chat_pending = st.session_state.pop("coach_tim_pending", None)
    user_text = chat_pending or quick
    # Keep input enabled — user can cancel via button; disabled chat felt "broken"
    chat_in = st.chat_input(
        "AI Tim 諗緊上一條…完成或取消後再問"
        if job_running
        else "問 AI Tim…（例如：幫我打卡／拆 Elaine 點跟）"
    )
    if chat_in and not job_running:
        user_text = chat_in

    if user_text and not job_running:
        st.session_state["coach_tim_messages"].append({"role": "user", "content": user_text})
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state["coach_tim_messages"][:-1]
            if m["role"] in ("user", "assistant")
        ]
        history = [
            m
            for m in history
            if not (m["role"] == "assistant" and str(m["content"]).startswith("你好"))
        ][-12:]
        # Background thread — user can leave AI Tim and keep working
        cj.start_reply_job(
            username=user,
            role=role,
            user_text=user_text,
            history=history,
            ctx=ctx,
        )
        st.session_state["coach_tim_job_running"] = True
        st.toast("AI Tim 背景諗緊——你可以去其他版面", icon="🧠")
        st.rerun()
    elif user_text and job_running:
        st.warning("AI Tim 仲諗緊上一條，完成後先再問下一個。")
