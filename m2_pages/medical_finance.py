"""M+2 page section: medical_finance.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def page_medical_finance():
    """見客用：5 年儲盈聚 → 第 6 年起提款繳醫保，計最少年供。"""
    st.markdown("## 🏥 醫療融資計算機")
    st.caption(
        "揀醫保計劃後，計出用「盈聚‧天下 II（5 年供）」預留保費，"
        "第 6 年起每年提款＝當年醫保保費（隨年齡＋通脹上升）——最少要儲幾多年供。"
    )

    try:
        from tt_core import medical_finance as mf
        import importlib

        importlib.reload(mf)
    except Exception as e:
        st.error(f"醫療融資模組未能載入：{e}。請 Reboot 後再試。")
        return

    cal = mf.load_calibration()
    fx = float(cal.get("fx_usd_hkd") or 7.85)
    plans = mf.list_plans()
    plan_by_id = {p["id"]: p for p in plans}
    plan_labels = {p["id"]: p["short"] for p in plans}

    st.markdown(
        """
        <div class="mf-steps">
          <span class="mf-step mf-step-active">1 關於你</span>
          <span class="mf-step">2 醫保計劃</span>
          <span class="mf-step">3 通脹假設</span>
          <span class="mf-step">4 融資結果</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("#### 你的基本資料")
    c1, c2 = st.columns(2)
    with c1:
        client = st.text_input("客戶名稱（可留空）", key="mf_client", placeholder="例如：陳生")
        age = st.slider("現時年齡（實際年齡）", min_value=18, max_value=60, value=30, key="mf_age")
    with c2:
        gender = st.radio("性別", ["男", "女"], horizontal=True, key="mf_gender")
        smoke = st.radio("吸煙習慣（儲蓄計劃示範用）", ["非吸煙", "吸煙"], horizontal=True, key="mf_smoke")

    st.markdown("#### 醫保計劃")
    plan_id = st.radio(
        "產品",
        options=list(plan_labels.keys()),
        format_func=lambda x: plan_labels[x],
        horizontal=True,
        key="mf_plan",
    )
    plan_meta = plan_by_id[plan_id]
    st.caption(plan_meta.get("note") or plan_meta["name"])

    level = plan_meta["default_level"]
    deductible = int(plan_meta["default_deductible"])
    opt_cols = st.columns(2)
    with opt_cols[0]:
        if len(plan_meta.get("levels") or []) > 1:
            level = st.selectbox(
                "保障級別",
                plan_meta["levels"],
                index=plan_meta["levels"].index(plan_meta["default_level"]),
                key=f"mf_level_{plan_id}",
            )
        else:
            st.selectbox("保障級別", plan_meta["levels"], disabled=True, key=f"mf_level_{plan_id}")
            level = plan_meta["levels"][0]
    with opt_cols[1]:
        deds = [int(d) for d in (plan_meta.get("deductibles") or [0])]
        if len(deds) > 1:
            deductible = st.selectbox(
                "自付費（港元）",
                deds,
                index=deds.index(int(plan_meta["default_deductible"])),
                format_func=lambda d: "無自付費" if int(d) == 0 else f"${int(d):,}",
                key=f"mf_ded_{plan_id}",
            )
        else:
            st.selectbox(
                "自付費（港元）",
                ["無自付費"],
                disabled=True,
                key=f"mf_ded_{plan_id}",
            )
            deductible = 0

    st.markdown("#### 通脹假設")
    # Quick presets must use on_click: Streamlit forbids writing widget keys
    # after the slider with key="mf_infl" has already been instantiated.
    if "mf_infl" not in st.session_state:
        st.session_state["mf_infl"] = 3.0

    def _mf_set_infl(v: float) -> None:
        st.session_state["mf_infl"] = float(v)

    quick = st.columns(3)
    quick[0].button("0%", key="mf_i0", on_click=_mf_set_infl, args=(0.0,))
    quick[1].button("3%", key="mf_i3", on_click=_mf_set_infl, args=(3.0,))
    quick[2].button("5%", key="mf_i5", on_click=_mf_set_infl, args=(5.0,))
    inflation_pct = st.slider(
        "未來每年保費加幅 %（疊加喺年齡跳價之上）",
        min_value=0.0,
        max_value=5.0,
        step=0.01,
        key="mf_infl",
    )

    end_age = st.slider("試算至年齡", min_value=70, max_value=100, value=100, key="mf_end")
    gender_note = (
        "醫家保男女分價"
        if plan_meta.get("gendered")
        else "此計劃保費表男女同價"
    )
    st.caption(
        f"儲蓄產品：{cal.get('product_name')}（美元保單）· 匯率 1 USD = {fx} HKD · "
        f"吸煙：{smoke}（醫保表為標準保費，唔分吸煙）· {gender_note}"
    )

    if st.button("計算最少年供", type="primary", use_container_width=True, key="mf_run"):
        st.session_state["mf_result"] = mf.min_annual_savings_usd(
            start_age=int(age),
            gender=gender,
            inflation=float(inflation_pct) / 100.0,
            end_age=int(end_age),
            fx=fx,
            plan_id=plan_id,
            level=level,
            deductible=int(deductible),
        )

    result = st.session_state.get("mf_result")
    if not result:
        st.markdown("##### 資料預覽")
        now_prem = mf.medical_annual_hkd(
            int(age), gender, plan_id=plan_id, level=level, deductible=int(deductible)
        )
        plan_txt = mf.plan_label(plan_id, level=level, deductible=int(deductible))
        st.markdown(
            f"**{age} 歲 · {gender} · {smoke}**  \n"
            f"{plan_txt}  \n"
            f"而家年繳約 **{mf.format_hkd(now_prem)}** · "
            f"第 6 年起（約 {age + 5} 歲）開始由儲蓄提款至 {end_age} 歲。"
        )
        return

    if result.get("error"):
        st.error(result["error"])
        return

    st.markdown("### 融資結果")
    st.caption(result.get("medical_plan") or "")
    st.markdown(
        f"""
        <div style="border:1px solid #E5E7EB;border-radius:14px;padding:16px 18px;
        background:linear-gradient(180deg,#FFFDF5 0%,#FFFFFF 100%);margin-bottom:12px;">
          <div style="color:#6B7280;font-size:0.9rem;">最少年供（連續儲 5 年）</div>
          <div style="font-family:Georgia,serif;font-size:1.85rem;font-weight:700;color:#1a1a2e;margin:4px 0;">
            {mf.format_usd(result['annual_prem_usd'])}／年
          </div>
          <div style="color:#9A7B1A;font-size:1.1rem;font-weight:700;">
            約 {mf.format_hkd(result['annual_prem_hkd'])}／年
          </div>
          <div style="color:#6B7280;font-size:0.88rem;margin-top:8px;">
            5 年合共 {mf.format_usd(result['total_5yr_usd'])}
            （約 {mf.format_hkd(result['total_5yr_hkd'])}）· 匯率 {fx}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if result.get("floor_applied"):
        st.info(
            f"公司儲蓄計劃最低年供 **{mf.format_usd(result.get('min_plan_floor_usd') or 4000)}**；"
            f"按融資需求計只需約 {mf.format_usd(result.get('funding_prem_usd') or 0)}，"
            "已自動調高至最低年供。"
        )

    m1, m2, m3 = st.columns(3)
    m1.metric("開始提款年齡", f"{result['first_withdraw_age']} 歲")
    m2.metric("提款年期", f"{result['n_withdraw_years']} 年")
    m3.metric("最高一年醫保", mf.format_hkd(result["peak_medical_hkd"]))

    st.markdown(
        f"**準備方法：** 前期用收入繳醫保；同時 5 年供盈聚。"
        f"由 **{result['first_withdraw_age']} 歲** 起，每年由儲蓄提款繳當年醫保"
        f"（已計入年齡跳價 + {inflation_pct:.2f}% 通脹），去到 **{end_age} 歲**。"
    )

    wds = result.get("withdrawals") or []
    if wds:
        st.markdown("##### 提款／保費走勢（揀數年）")
        sample_ages = []
        for a in [
            result["first_withdraw_age"],
            50,
            65,
            80,
            end_age,
        ]:
            if result["first_withdraw_age"] <= a <= end_age and a not in sample_ages:
                sample_ages.append(a)
        by_age = {w["age"]: w for w in wds}
        for a in sample_ages:
            w = by_age.get(a)
            if not w:
                continue
            st.markdown(
                f"- **{a} 歲**：提款／保費 {mf.format_hkd(w['premium_hkd'])}"
                f"（{mf.format_usd(w['withdraw_usd'])}）"
            )
        with st.expander("完整每年提款表（通脹後）"):
            show = pd.DataFrame(wds)[["age", "policy_year", "premium_hkd", "withdraw_usd"]]
            show = show.rename(
                columns={
                    "age": "年齡",
                    "policy_year": "保單年度",
                    "premium_hkd": "醫保年繳 (HKD)",
                    "withdraw_usd": "提款 (USD)",
                }
            )
            st.dataframe(show, use_container_width=True, hide_index=True)

    try:
        wa = mf.whatsapp_summary(result, client=client)
        _render_whatsapp_share(
            wa,
            key="mf_wa",
            caption="客戶版試算摘要（含非保證／非正式報價聲明）。",
            pdf_title="醫療融資試算報告",
            pdf_client=client,
            pdf_tool="醫療融資計算機",
            pdf_footer="試算含非保證假設，並非正式報價；實際紅利／退保價值可能較高或較低。",
        )
    except Exception as e:
        st.caption(f"WhatsApp 摘要暫時未能產生：{e}")

    st.caption(
        "試算以現行醫保標準保費表 + 盈聚計劃書校準嘅戶口滾存假設（非保證）。"
        "實際紅利／退保價值可能較高或較低，甚至為零；並非正式報價。"
    )
