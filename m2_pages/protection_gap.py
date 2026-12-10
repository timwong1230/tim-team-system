"""M+2 page section: protection_gap.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def page_protection_gap():
    """見客用：輸入現有保障 → pie chart 展示保障缺口。"""
    st.markdown("## 🛡️ 保障缺口")
    st.caption(
        "輸入客戶已有保單（類型／公司／保額／保費），對比建議保額；"
        "四大保障狀態盤用等權重顯示人壽／危疾／醫療／意外——未做都會睇到。"
    )

    try:
        import importlib

        from tt_core import protection_gap as pg

        # Streamlit Cloud can keep a stale module after partial redeploy
        pg = importlib.reload(pg)
        if not hasattr(pg, "pillar_status"):
            raise AttributeError("protection_gap.pillar_status missing after reload")
    except Exception as e:
        st.error(f"保障缺口模組未能載入：{e}。請 Reboot app 後再試。")
        return

    main_types = ["人壽保險", "危疾保險", "醫療保險", "意外保險"]

    def _pg_clear_row_widget_keys(n: int = 40) -> None:
        for i in range(n):
            for suffix in ("type", "company", "cover", "premium"):
                st.session_state.pop(f"pg_r{i}_{suffix}", None)

    # Pending flags MUST apply before widgets that own these keys
    if st.session_state.pop("_pg_pending_reset", False):
        st.session_state["pg_client_name"] = ""
        st.session_state["pg_monthly_income"] = 0.0
        st.session_state["pg_rows"] = pg.empty_portfolio(3)
        _pg_clear_row_widget_keys()
        for t in pg.POLICY_TYPES:
            st.session_state.pop(f"pg_target_{t}", None)

    pending_targets = st.session_state.pop("_pg_pending_targets", None)
    if isinstance(pending_targets, dict):
        for t, val in pending_targets.items():
            st.session_state[f"pg_target_{t}"] = float(val or 0)

    if st.session_state.pop("_pg_add_row", False):
        rows_now = list(st.session_state.get("pg_rows") or [])
        rows_now.append(dict(pg.EMPTY_ROW))
        st.session_state["pg_rows"] = rows_now

    drop_idx = st.session_state.pop("_pg_drop_row", None)
    if isinstance(drop_idx, int):
        rows_now = list(st.session_state.get("pg_rows") or [])
        if 0 <= drop_idx < len(rows_now):
            # Rebuild widget keys from remaining rows after drop
            kept = [r for i, r in enumerate(rows_now) if i != drop_idx]
            _pg_clear_row_widget_keys()
            st.session_state["pg_rows"] = kept or pg.empty_portfolio(1)

    if "pg_client_name" not in st.session_state:
        st.session_state["pg_client_name"] = ""
    if "pg_monthly_income" not in st.session_state:
        st.session_state["pg_monthly_income"] = 0.0
    if "pg_rows" not in st.session_state:
        st.session_state["pg_rows"] = pg.empty_portfolio(3)

    client = st.text_input(
        "客戶名稱（可留空）",
        key="pg_client_name",
        placeholder="例如：陳生／陳太",
    )
    monthly_income = st.number_input(
        "每月收入（用來建議保額，可改）",
        min_value=0.0,
        step=1000.0,
        format="%.0f",
        key="pg_monthly_income",
        help="人壽約 10 倍年薪、危疾約 4 倍、意外約 3 倍；醫療預設 $1,000,000（可手動改）",
    )

    suggested = pg.suggested_targets(monthly_income)
    st.markdown("#### 建議保額（可人手調整）")
    target_cols = st.columns(4)
    targets: dict[str, float] = {}
    for col, t in zip(target_cols, main_types):
        with col:
            key = f"pg_target_{t}"
            if key not in st.session_state:
                st.session_state[key] = float(suggested.get(t) or 0)
            targets[t] = st.number_input(
                t.replace("保險", ""),
                min_value=0.0,
                step=100000.0,
                format="%.0f",
                key=key,
            )
    targets["其他"] = 0.0

    if st.button("按月入重設建議保額", key="pg_resync_targets"):
        st.session_state["_pg_pending_targets"] = {
            t: float(suggested.get(t) or 0) for t in main_types
        }
        st.rerun()

    st.markdown("#### 已有保單")
    st.caption("逐行輸入更穩陣（唔會㩒 Enter 就清數）。保險公司欄較窄，保額／保費較闊。")

    portfolio = list(st.session_state.get("pg_rows") or pg.empty_portfolio(3))
    # Seed row widget keys once from portfolio (never overwrite live widget values)
    for i, row in enumerate(portfolio):
        if f"pg_r{i}_type" not in st.session_state:
            st.session_state[f"pg_r{i}_type"] = str(row.get("保單類型") or "人壽保險")
        if f"pg_r{i}_company" not in st.session_state:
            st.session_state[f"pg_r{i}_company"] = str(row.get("保險公司") or "")
        if f"pg_r{i}_cover" not in st.session_state:
            st.session_state[f"pg_r{i}_cover"] = float(row.get("保額") or 0)
        if f"pg_r{i}_premium" not in st.session_state:
            st.session_state[f"pg_r{i}_premium"] = float(row.get("保費") or 0)

    # Header (desktop)
    if not MOBILE:
        h1, h2, h3, h4, h5 = st.columns([1.15, 0.85, 1.45, 1.25, 0.45])
        h1.caption("保單類型")
        h2.caption("保險公司")
        h3.caption("保額")
        h4.caption("保費（每月）")
        h5.caption("")

    collected: list[dict] = []
    for i in range(len(portfolio)):
        if MOBILE:
            st.markdown(f"**保單 {i + 1}**")
            ptype = st.selectbox(
                "保單類型",
                pg.POLICY_TYPES,
                key=f"pg_r{i}_type",
                label_visibility="collapsed",
            )
            company = st.text_input(
                "保險公司",
                key=f"pg_r{i}_company",
                placeholder="例如 AIA",
                label_visibility="collapsed",
            )
            c_a, c_b = st.columns([1.15, 1.0])
            with c_a:
                cover = st.number_input(
                    "保額",
                    min_value=0.0,
                    step=100000.0,
                    format="%.0f",
                    key=f"pg_r{i}_cover",
                )
            with c_b:
                premium = st.number_input(
                    "保費（每月）",
                    min_value=0.0,
                    step=100.0,
                    format="%.0f",
                    key=f"pg_r{i}_premium",
                )
            if st.button("刪除呢行", key=f"pg_del_{i}", use_container_width=True):
                st.session_state["_pg_drop_row"] = i
                st.rerun()
            st.divider()
        else:
            c1, c2, c3, c4, c5 = st.columns([1.15, 0.85, 1.45, 1.25, 0.45])
            with c1:
                ptype = st.selectbox(
                    "保單類型",
                    pg.POLICY_TYPES,
                    key=f"pg_r{i}_type",
                    label_visibility="collapsed",
                )
            with c2:
                company = st.text_input(
                    "保險公司",
                    key=f"pg_r{i}_company",
                    placeholder="AIA",
                    label_visibility="collapsed",
                )
            with c3:
                cover = st.number_input(
                    "保額",
                    min_value=0.0,
                    step=100000.0,
                    format="%.0f",
                    key=f"pg_r{i}_cover",
                    label_visibility="collapsed",
                )
            with c4:
                premium = st.number_input(
                    "保費",
                    min_value=0.0,
                    step=100.0,
                    format="%.0f",
                    key=f"pg_r{i}_premium",
                    label_visibility="collapsed",
                )
            with c5:
                if st.button("✕", key=f"pg_del_{i}", help="刪除呢行"):
                    st.session_state["_pg_drop_row"] = i
                    st.rerun()

        collected.append(
            {
                "保單類型": ptype,
                "保險公司": company,
                "保額": cover,
                "保費": premium,
            }
        )

    # Persist plain rows for navigation / reset (widgets keep live values via keys)
    st.session_state["pg_rows"] = collected

    b_add, b_hint = st.columns([1, 2])
    with b_add:
        if st.button("＋ 加多一份保單", use_container_width=True, key="pg_add_row"):
            st.session_state["_pg_add_row"] = True
            st.rerun()
    with b_hint:
        st.caption("輸入後數字會保留；唔使驚㩒 Enter。")

    rows = pg.normalize_rows(collected)
    gaps = pg.gap_table(rows, targets)
    total_prem = pg.total_monthly_premium(rows)
    total_gap = sum(float(g["保障缺口"]) for g in gaps if g["保單類型"] != "其他")
    total_have = sum(float(g["已有保額"]) for g in gaps if g["保單類型"] != "其他")

    pillars = pg.pillar_status(gaps)
    summary = pg.completeness_summary(pillars)

    name_bit = f" — {client.strip()}" if str(client or "").strip() else ""
    st.markdown(f"### 分析結果{name_bit}")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("四大保障達標", f'{summary["ready"]}/{summary["total"]}')
    m2.metric("已有保障總額", pg.format_hkd(total_have))
    m3.metric("保障缺口總額", pg.format_hkd(total_gap))
    m4.metric("現有每月保費", pg.format_hkd(total_prem))

    st.markdown("##### 四大保障狀態盤")
    st.caption("人壽／危疾／醫療／意外各佔一格（等權重）——未做嘅會用紅色顯示，唔會消失。")
    st.markdown(pg.svg_pillar_status_pie(pillars), unsafe_allow_html=True)

    st.markdown("##### 各類達標進度")
    st.markdown(pg.html_pillar_gap_bars(pillars), unsafe_allow_html=True)

    if gaps:
        st.markdown("##### 分類缺口明細")
        try:
            st.markdown(pg.html_gap_detail_cards(gaps), unsafe_allow_html=True)
        except Exception:
            # Fallback if Cloud has a stale protection_gap without cards helper
            show = pd.DataFrame(gaps)
            st.dataframe(
                show,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "已有保額": st.column_config.NumberColumn(format="$%d"),
                    "建議保額": st.column_config.NumberColumn(format="$%d"),
                    "保障缺口": st.column_config.NumberColumn(format="$%d"),
                    "已保障%": st.column_config.NumberColumn(format="%.1f%%"),
                    "現有月保費": st.column_config.NumberColumn(format="$%d"),
                },
            )

    if summary["missing_names"] or summary["short_names"]:
        bits = []
        if summary["missing_names"]:
            bits.append("未做：**" + "／".join(summary["missing_names"]) + "**")
        if summary["short_names"]:
            bits.append("不足：**" + "／".join(summary["short_names"]) + "**")
        st.warning(
            f"四大保障未齊 — {'；'.join(bits)}。"
            f"金額缺口約 **{pg.format_hkd(total_gap)}**。"
        )
    elif rows:
        st.success("四大保障（人壽／危疾／醫療／意外）以而家建議保額計已達標。")
    else:
        st.info("請先輸入至少一份已有保單，或將建議保額同現況對比。")

    if pillars and (rows or total_gap > 0 or total_have > 0):
        try:
            from tt_core.whatsapp_share import protection_gap_summary

            wa_text = protection_gap_summary(
                client=client,
                pillars=pillars,
                summary=summary,
                total_have=total_have,
                total_gap=total_gap,
                total_prem=total_prem,
                format_hkd=pg.format_hkd,
            )
            _render_whatsapp_share(
                wa_text,
                key="pg_wa",
                pdf_title="保障缺口分析報告",
                pdf_client=client,
                pdf_tool="保障缺口",
                pdf_footer="建議保額只供銷售參考，並非核保或財務建議；實際需要視乎家庭責任、負債、Lifestyle。",
                pdf_data={
                    "kind": "protection_gap",
                    "pillars": pillars,
                    "policies": rows,
                    "summary": summary,
                    "total_have": total_have,
                    "total_gap": total_gap,
                    "total_prem": total_prem,
                },
            )
        except Exception as e:
            st.caption(f"WhatsApp 摘要暫時未能產生：{e}")

    st.caption(
        "建議保額只供銷售參考，並非核保或財務建議；實際需要視乎家庭責任、負債、Lifestyle。"
        "數字只留在此裝置 session。"
    )

    if st.button("清空重計", use_container_width=True, key="pg_reset"):
        st.session_state["_pg_pending_reset"] = True
        st.rerun()
