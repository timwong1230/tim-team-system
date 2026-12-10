"""M+2 page section: cashflow.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def page_cashflow_taccount():
    """見客用：收入／支出 T-Account → 計 Cashflow → 儲蓄保險 budget。"""
    st.markdown("## 💹 收入／支出 T-Account")
    st.caption("同客戶一齊填每月收入同支出，計出現金流，作為儲蓄保險保費 budget。")

    try:
        from tt_core import cashflow as cf
    except Exception:
        st.error("Cashflow 模組未能載入，請 Reboot 後再試。")
        return

    # Reset MUST run before widgets that own these keys (Streamlit rule)
    if st.session_state.pop("_cf_pending_reset", False):
        for it in cf.INCOME_ITEMS + cf.EXPENSE_ITEMS:
            st.session_state[f"cf_{it['id']}"] = 0.0
        st.session_state["cf_client_name"] = ""

    # Seed session defaults once (before number_input / text_input)
    if "cf_client_name" not in st.session_state:
        st.session_state["cf_client_name"] = ""
    for it in cf.INCOME_ITEMS + cf.EXPENSE_ITEMS:
        k = f"cf_{it['id']}"
        if k not in st.session_state:
            st.session_state[k] = 0.0

    client = st.text_input(
        "客戶名稱（可留空）",
        key="cf_client_name",
        placeholder="例如：陳生／陳太",
    )

    st.markdown(
        """
        <style>
        .cf-head {
          background: linear-gradient(90deg, #1a1a2e 0%, #2d2d44 100%);
          color: #F5D76E;
          font-weight: 700;
          text-align: center;
          padding: 10px 8px;
          border-radius: 8px 8px 0 0;
          margin-bottom: 0;
          letter-spacing: 0.02em;
        }
        .cf-total-row {
          background: #1a1a2e;
          color: #F5D76E;
          font-weight: 700;
          padding: 10px 12px;
          border-radius: 0 0 8px 8px;
          display: flex;
          justify-content: space-between;
          margin-top: 4px;
        }
        .cf-result {
          border: 1px solid #E5E7EB;
          border-radius: 12px;
          padding: 16px;
          margin-top: 12px;
          background: linear-gradient(180deg, #FFFDF5 0%, #FFFFFF 100%);
        }
        .cf-result .big {
          font-size: 1.6rem;
          font-weight: 800;
          margin: 4px 0 8px 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    left, right = st.columns(2, gap="medium")

    with left:
        st.markdown('<div class="cf-head">每月收入</div>', unsafe_allow_html=True)
        income_vals: dict = {}
        for it in cf.INCOME_ITEMS:
            income_vals[it["id"]] = st.number_input(
                it["label"],
                min_value=0.0,
                step=100.0,
                format="%.0f",
                key=f"cf_{it['id']}",
            )
        income_total = cf.sum_items(income_vals, cf.INCOME_ITEMS)
        st.markdown(
            f'<div class="cf-total-row"><span>總收入</span><span>{cf.format_hkd(income_total)}</span></div>',
            unsafe_allow_html=True,
        )

    with right:
        st.markdown('<div class="cf-head">每月支出</div>', unsafe_allow_html=True)
        expense_vals: dict = {}
        for it in cf.EXPENSE_ITEMS:
            expense_vals[it["id"]] = st.number_input(
                it["label"],
                min_value=0.0,
                step=100.0,
                format="%.0f",
                key=f"cf_{it['id']}",
            )
        expense_total = cf.sum_items(expense_vals, cf.EXPENSE_ITEMS)
        st.markdown(
            f'<div class="cf-total-row"><span>總支出</span><span>{cf.format_hkd(expense_total)}</span></div>',
            unsafe_allow_html=True,
        )

    values = {**income_vals, **expense_vals}
    result = cf.calc_cashflow(values)
    cashflow = result["cashflow"]
    tone = "#059669" if cashflow > 0 else ("#DC2626" if cashflow < 0 else "#6B7280")

    name_bit = f" — {client.strip()}" if str(client or "").strip() else ""
    st.markdown(
        f"""
        <div class="cf-result">
          <div style="color:#6B7280;font-size:0.9rem;">每月 Cashflow{name_bit}</div>
          <div class="big" style="color:{tone};">{cf.format_hkd(cashflow)}</div>
          <div style="color:#4B5563;font-size:0.92rem;">
            總收入 {cf.format_hkd(result['income'])} − 總支出 {cf.format_hkd(result['expense'])}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    hint = cf.budget_suggestion(cashflow)
    st.info(hint)
    st.caption(cf.PRODUCT_HINTS)

    if result["income"] > 0 or result["expense"] > 0:
        try:
            from tt_core.whatsapp_share import cashflow_summary

            income_lines = [
                (it["label"], float(income_vals.get(it["id"]) or 0))
                for it in cf.INCOME_ITEMS
            ]
            expense_lines = [
                (it["label"], float(expense_vals.get(it["id"]) or 0))
                for it in cf.EXPENSE_ITEMS
            ]
            wa_text = cashflow_summary(
                client=client,
                income=result["income"],
                expense=result["expense"],
                cashflow=cashflow,
                income_lines=income_lines,
                expense_lines=expense_lines,
                format_hkd=cf.format_hkd,
                budget_hint=hint,
            )
            _render_whatsapp_share(
                wa_text,
                key="cf_wa",
                pdf_title="每月 Cashflow 報告",
                pdf_client=client,
                pdf_tool="收入／支出 T-Account",
            )
        except Exception as e:
            st.caption(f"WhatsApp 摘要暫時未能產生：{e}")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("清空重計", use_container_width=True, key="cf_reset"):
            st.session_state["_cf_pending_reset"] = True
            st.rerun()
    with c2:
        st.caption("金額以港元／每月計。數字只留在此裝置 session，唔會自動上傳。")
