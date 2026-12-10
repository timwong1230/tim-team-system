"""M+2 page section: prospects.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def page_prospect_list():
    """準客戶名單 — 熱賣產品 + 其他手動；YTD≥$88k 自動 Extra 10%。"""
    try:
        from tt_core import prospects as pr
        from tt_core.commission import (
            PRODUCT_CATALOG,
            PRODUCT_GROUPS,
            QSB_THRESHOLD,
            calc_fyc,
            fyc_breakdown,
            rate_for,
        )
        import importlib

        importlib.reload(pr)
    except Exception as e:
        st.error(f"準客戶名單未能載入：{e}。請 Reboot 後再試。")
        return

    user = st.session_state["user"]
    leader = st.session_state.get("role") == "Leader"

    st.markdown("## 📋 準客戶名單")
    st.caption(
        "熱賣產品跟 Client List Excel；「其他」可手動入非熱賣產品。"
        f" YTD FYC ≥ ${QSB_THRESHOLD:,.0f} 之後，危疾／5年供 Saving／扣稅年金自動 Extra 10% FYC。"
        " Fact find 15 條照 keep。"
        + (" Leader 可揀同事檢視全隊。" if leader else "")
    )

    year_opts = pr.year_options()
    cy = pr.current_year()
    year = st.selectbox(
        "年份",
        options=year_opts,
        index=year_opts.index(cy) if cy in year_opts else 0,
        key="pl_year",
    )

    view_user = user
    if leader:
        users_df = get_team_users()
        names = sorted(users_df["username"].astype(str).tolist()) if not users_df.empty else [user]
        pick = st.selectbox(
            "睇邊位同事？",
            options=["（我自己）"] + [n for n in names if n != user],
            key="pl_owner",
        )
        view_user = user if pick == "（我自己）" else pick
        if view_user != user:
            st.info(f"而家睇緊 **{view_user}** 嘅準客戶名單")

    qsb = pr.qsb_status(view_user)
    ytd_fyc = float(qsb["ytd_fyc"])
    if qsb["active"]:
        st.success(
            f"**{view_user}** YTD FYC **${ytd_fyc:,.0f}** ≥ ${QSB_THRESHOLD:,.0f} — "
            "**Extra 10 已開**：危疾／盈聚天下II 5pay／扣稅年金 FYC **×1.1**"
        )
    else:
        remain = max(QSB_THRESHOLD - ytd_fyc, 0)
        st.warning(
            f"**{view_user}** YTD FYC **${ytd_fyc:,.0f}** · "
            f"尚欠 ${remain:,.0f} 先至開 Extra 10% "
            "（危疾／5年供 Saving／扣稅年金）"
        )

    all_rows = pr.get_prospects(username=view_user, year=int(year))
    tab_sales, tab_recruit = st.tabs(["📝 簽單 List", "🤝 招募 List"])
    can_edit = view_user == user

    def _render_hot_products(key_prefix: str, defaults: dict | None = None):
        defaults = defaults or {}
        st.markdown("##### 🔥 熱賣產品（年繳保費）")
        for group in PRODUCT_GROUPS:
            items = [p for p in PRODUCT_CATALOG if p["group"] == group]
            qsb_note = " · Extra 10" if qsb["active"] and any(p.get("qsb") for p in items) else ""
            st.markdown(f"**{group}**{qsb_note}")
            cols = st.columns(min(3, len(items)))
            for i, p in enumerate(items):
                with cols[i % len(cols)]:
                    eff = rate_for(p["key"], ytd_fyc=ytd_fyc)
                    label = f"{p['label']} ({eff*100:g}%)"
                    if qsb["active"] and p.get("qsb"):
                        label += " ★"
                    st.number_input(
                        label,
                        min_value=0.0,
                        value=float(defaults.get(p["key"], 0) or 0),
                        step=100.0,
                        key=f"{key_prefix}_{p['key']}",
                        help=(
                            f"基本 {p['rate']*100:g}%"
                            + (" → Extra 10 後 " + f"{eff*100:g}%" if p.get("qsb") and qsb["active"] else "")
                        ),
                    )

    def _render_other_inputs(key_prefix: str, defaults: list | None = None):
        st.markdown("##### ➕ 其他產品（手動）")
        st.caption("非熱賣產品：填名稱、年繳保費、Year-1 佣金%（例如 25 或 0.25）。")
        defaults = list(defaults or [])
        while len(defaults) < 3:
            defaults.append({"name": "", "premium": 0.0, "rate": 0.0})
        others_out = []
        for i in range(3):
            d = defaults[i] if i < len(defaults) else {}
            c1, c2, c3 = st.columns([2, 1, 1])
            with c1:
                name = st.text_input(
                    f"其他產品名稱 {i+1}",
                    value=str(d.get("name") or ""),
                    key=f"{key_prefix}_oname_{i}",
                    placeholder="例如：危疾緻尚保 20pay",
                )
            with c2:
                prem = st.number_input(
                    f"保費 {i+1}",
                    min_value=0.0,
                    value=float(d.get("premium") or 0),
                    step=100.0,
                    key=f"{key_prefix}_oprem_{i}",
                )
            with c3:
                rate_in = float(d.get("rate") or 0)
                # show as percent in UI if stored as decimal
                rate_ui = rate_in * 100 if 0 < rate_in <= 1 else rate_in
                rate_val = st.number_input(
                    f"佣金% {i+1}",
                    min_value=0.0,
                    max_value=100.0,
                    value=float(rate_ui or 0),
                    step=0.5,
                    key=f"{key_prefix}_orate_{i}",
                )
            if str(name).strip() and prem > 0 and rate_val > 0:
                others_out.append(
                    {"name": str(name).strip(), "premium": float(prem), "rate": float(rate_val)}
                )
        return others_out

    def _read_hot(key_prefix: str) -> dict:
        return {
            p["key"]: float(st.session_state.get(f"{key_prefix}_{p['key']}", 0) or 0)
            for p in PRODUCT_CATALOG
            if float(st.session_state.get(f"{key_prefix}_{p['key']}", 0) or 0) > 0
        }

    def _read_others(key_prefix: str) -> list:
        out = []
        for i in range(3):
            name = str(st.session_state.get(f"{key_prefix}_oname_{i}", "") or "").strip()
            prem = float(st.session_state.get(f"{key_prefix}_oprem_{i}", 0) or 0)
            rate_val = float(st.session_state.get(f"{key_prefix}_orate_{i}", 0) or 0)
            if name and prem > 0 and rate_val > 0:
                out.append({"name": name, "premium": prem, "rate": rate_val})
        return out

    def _add_sales_prefix() -> str:
        """Generation-scoped key prefix so each new prospect gets a blank form."""
        return f"pl_as_g{int(st.session_state.get('pl_as_gen', 0))}"

    def _request_clear_add_sales_form() -> None:
        """After successful add: blank the form (new widget gen) and keep panel open."""
        st.session_state["pl_as_gen"] = int(st.session_state.get("pl_as_gen", 0)) + 1
        st.session_state["pl_as_expander"] = True

    with tab_sales:
        sales = all_rows[all_rows["list_type"] == pr.LIST_SALES] if not all_rows.empty else all_rows
        year_total = pr.year_fyc_total(sales, int(year))
        st.markdown(
            f"""
            <div style="border:1px solid #E2C56A;border-radius:14px;padding:14px 16px;
            background:linear-gradient(180deg,#FFFDF5,#FFFFFF);margin-bottom:12px;">
              <div style="color:#6B7280;font-size:0.85rem;">{year} 年簽單 FYC 總數（名單內）</div>
              <div style="font-family:Georgia,serif;font-size:1.7rem;font-weight:700;color:#1C2430;">
                ${year_total:,.0f}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.expander("佣金表說明", expanded=False):
            st.markdown(
                f"- **熱賣產品**跟團隊 Client List Excel／FWD Commission Schedule v5.7 Year-1 %\n"
                f"- **Extra 10**：個人 Iris YTD FYC ≥ **${QSB_THRESHOLD:,.0f}** 之後，"
                "危疾應援保、盈聚天下II **5pay**、扣稅年金 自動 **×1.1**\n"
                "- **其他**：自行填產品名 + 保費 + 佣金%（唔自動加 Extra 10，請自行計入 %）"
            )
            for p in PRODUCT_CATALOG:
                mark = " ← Extra 10" if p.get("qsb") else ""
                st.text(f"{p['group']} · {p['label']}: {p['rate']*100:g}%{mark}")

        if can_edit:
            # Keyed expander keeps open/closed across widget reruns (typing no longer collapses it).
            if "pl_as_expander" not in st.session_state:
                st.session_state["pl_as_expander"] = False
            as_prefix = _add_sales_prefix()
            with st.expander(
                "＋ 新增準客戶（簽單）",
                key="pl_as_expander",
                on_change="rerun",
            ):
                st.caption("新增成功後會自動清空欄位，表格會維持打開方便連續輸入。")
                aq = st.selectbox(
                    "季度",
                    [1, 2, 3, 4],
                    format_func=lambda q: f"Q{q}",
                    key="pl_as_q",  # preserve quarter across clears
                )
                an = st.text_input("Name", key=f"{as_prefix}_name")
                _render_hot_products(as_prefix)
                _render_other_inputs(as_prefix)
                live_hot = _read_hot(as_prefix)
                live_other = _read_others(as_prefix)
                live_fyc = calc_fyc(live_hot, others=live_other, ytd_fyc=ytd_fyc)
                st.info(
                    f"預計 FYC：**${live_fyc:,.2f}**"
                    + ("（已套用 Extra 10%）" if qsb["active"] else "")
                )
                for row in fyc_breakdown(live_hot, others=live_other, ytd_fyc=ytd_fyc):
                    tag = " ·Extra 10" if row["qsb"] else ""
                    st.caption(
                        f"{row['label']}: ${row['premium']:,.0f} × {row['eff_rate']*100:g}% "
                        f"= ${row['fyc']:,.2f}{tag}"
                    )
                ff_key = f"{as_prefix}_ff"
                if ff_key not in st.session_state:
                    st.session_state[ff_key] = pr.factfind_template()
                aff = st.text_area(
                    "Fact find（15 條）",
                    height=220,
                    key=ff_key,
                )
                if st.button("新增", type="primary", use_container_width=True, key=f"{as_prefix}_submit"):
                    try:
                        premiums = _read_hot(as_prefix)
                        others = _read_others(as_prefix)
                        name_val = str(st.session_state.get(f"{as_prefix}_name") or an or "").strip()
                        if not name_val:
                            st.error("必須填寫 Name")
                        elif not premiums and not others:
                            st.error("請至少填一個熱賣產品保費，或一項「其他」產品")
                        else:
                            pr.add_sales_prospect(
                                user,
                                year=int(year),
                                quarter=int(aq),
                                name=name_val,
                                premiums=premiums,
                                others=others,
                                ytd_fyc=ytd_fyc,
                                factfind=aff,
                            )
                            st.toast(
                                f"已加入 {name_val} · FYC "
                                f"${calc_fyc(premiums, others=others, ytd_fyc=ytd_fyc):,.2f}",
                                icon="✅",
                            )
                            _request_clear_add_sales_form()
                            st.rerun()
                    except Exception as e:
                        st.error(str(e))

        for q in pr.QUARTERS:
            qdf = sales[sales["quarter"] == q] if not sales.empty else sales
            q_total = float(qdf["fyc"].sum()) if not qdf.empty else 0.0
            n = len(qdf) if not qdf.empty else 0
            with st.expander(
                f"Q{q} · {n} 位 · FYC ${q_total:,.0f}",
                expanded=(q == ((datetime.date.today().month - 1) // 3 + 1)),
            ):
                if qdf.empty:
                    st.caption("呢季未有準客戶。")
                    continue
                for _, row in qdf.iterrows():
                    rid = row["id"]
                    premiums, others = pr.decode_deal(row.get("selling_products"))
                    prod_txt = pr.display_products(row.get("selling_products"), ytd_fyc=ytd_fyc) or "—"
                    live_now = (
                        calc_fyc(premiums, others=others, ytd_fyc=ytd_fyc)
                        if (premiums or others)
                        else float(row["fyc"])
                    )
                    st.markdown(f"**{row['name']}** · FYC **${float(row['fyc']):,.2f}**")
                    if prod_txt and prod_txt != "—":
                        st.caption(prod_txt)
                    if abs(live_now - float(row["fyc"])) > 0.5:
                        st.caption(f"依而家 Extra 10 重計：${live_now:,.2f}（撳下面可更新）")
                    with st.expander("產品保費 / Fact find", expanded=False):
                        if can_edit:
                            _render_hot_products(f"pl_ed_{rid}", premiums)
                            _render_other_inputs(f"pl_ed_{rid}", others)
                            preview_h = _read_hot(f"pl_ed_{rid}")
                            preview_o = _read_others(f"pl_ed_{rid}")
                            st.caption(
                                f"預計 FYC：${calc_fyc(preview_h, others=preview_o, ytd_fyc=ytd_fyc):,.2f}"
                            )
                        else:
                            for br in fyc_breakdown(premiums, others=others, ytd_fyc=ytd_fyc):
                                tag = " ·Extra 10" if br["qsb"] else ""
                                st.text(
                                    f"{br['label']}: ${br['premium']:,.0f} × {br['eff_rate']*100:g}% "
                                    f"= ${br['fyc']:,.2f}{tag}"
                                )
                            if not premiums and not others:
                                st.caption(prod_txt)
                        ff_val = st.text_area(
                            "Fact find（15 條）",
                            value=str(row.get("factfind") or pr.factfind_template()),
                            height=200,
                            key=f"pl_ff_s_{rid}",
                            disabled=not can_edit,
                        )
                        if can_edit:
                            c1, c2, c3 = st.columns(3)
                            with c1:
                                if st.button("儲存", key=f"pl_save_s_{rid}", use_container_width=True):
                                    try:
                                        ok = pr.update_prospect(
                                            rid,
                                            {
                                                "factfind": ff_val,
                                                "premiums": _read_hot(f"pl_ed_{rid}"),
                                                "others": _read_others(f"pl_ed_{rid}"),
                                                "ytd_fyc": ytd_fyc,
                                            },
                                        )
                                        if ok:
                                            st.toast("已儲存", icon="✅")
                                            st.rerun()
                                        else:
                                            st.error("儲存失敗——未寫入雲端，請再試或撳「重新整理數據」。")
                                    except Exception as e:
                                        st.error(str(e))
                            with c2:
                                if st.button(
                                    "按而家 Extra 10 重計",
                                    key=f"pl_recalc_s_{rid}",
                                    use_container_width=True,
                                ):
                                    try:
                                        ok = pr.update_prospect(
                                            rid,
                                            {
                                                "premiums": premiums,
                                                "others": others,
                                                "ytd_fyc": ytd_fyc,
                                                "factfind": ff_val,
                                            },
                                        )
                                        if ok:
                                            st.toast("已按而家 Extra 10 重計 FYC", icon="✅")
                                            st.rerun()
                                        else:
                                            st.error("重計失敗——未寫入雲端，請再試。")
                                    except Exception as e:
                                        st.error(str(e))
                            with c3:
                                if st.button("刪除", key=f"pl_del_s_{rid}", use_container_width=True):
                                    if pr.delete_prospect(rid):
                                        st.toast("已刪除", icon="🗑️")
                                        st.rerun()
                                    else:
                                        st.error("刪除失敗——未寫入雲端，請再試或撳「重新整理數據」。")
                    st.divider()

    with tab_recruit:
        recruit = (
            all_rows[all_rows["list_type"] == pr.LIST_RECRUIT] if not all_rows.empty else all_rows
        )
        counts = pr.quarter_counts(recruit, int(year), pr.LIST_RECRUIT)
        st.markdown(
            f"**{year} 年招募人數**："
            + " · ".join(f"Q{q} {counts[q]} 人" for q in pr.QUARTERS)
            + f" · 全年 **{sum(counts.values())}** 人"
        )

        if can_edit:
            if "pl_ar_expander" not in st.session_state:
                st.session_state["pl_ar_expander"] = False
            with st.expander(
                "＋ 新增準客戶（招募）",
                key="pl_ar_expander",
                on_change="rerun",
            ):
                st.caption("新增成功後表格會維持打開，方便連續輸入。")
                with st.form("pl_add_recruit", clear_on_submit=True):
                    aq = st.selectbox("季度", [1, 2, 3, 4], format_func=lambda q: f"Q{q}", key="pl_ar_q")
                    an = st.text_input("Name", key="pl_ar_name")
                    ac = st.selectbox("類別", pr.RECRUIT_CATEGORIES, key="pl_ar_cat")
                    aff = st.text_area(
                        "Fact find（15 條）",
                        value=pr.factfind_template(),
                        height=220,
                        key="pl_ar_ff",
                    )
                    if st.form_submit_button("新增", type="primary", use_container_width=True):
                        try:
                            pr.add_recruit_prospect(
                                user,
                                year=int(year),
                                quarter=int(aq),
                                name=an,
                                category=ac,
                                factfind=aff,
                            )
                            st.session_state["pl_ar_expander"] = True
                            st.toast(f"已加入 {an}", icon="✅")
                            st.rerun()
                        except Exception as e:
                            st.error(str(e))

        for q in pr.QUARTERS:
            qdf = recruit[recruit["quarter"] == q] if not recruit.empty else recruit
            n = len(qdf) if not qdf.empty else 0
            with st.expander(
                f"Q{q} · {n} 位",
                expanded=(q == ((datetime.date.today().month - 1) // 3 + 1)),
            ):
                if qdf.empty:
                    st.caption("呢季未有準客戶。")
                    continue
                for _, row in qdf.iterrows():
                    rid = row["id"]
                    cat = row.get("recruit_category") or "—"
                    st.markdown(f"**{row['name']}** · `{cat}`")
                    with st.expander("Fact find 15 條", expanded=False):
                        ff_val = st.text_area(
                            "Fact find",
                            value=str(row.get("factfind") or pr.factfind_template()),
                            height=200,
                            key=f"pl_ff_r_{rid}",
                            label_visibility="collapsed",
                            disabled=not can_edit,
                        )
                        if can_edit:
                            c_edit = st.columns([1, 1, 1])
                            with c_edit[0]:
                                new_cat = st.selectbox(
                                    "類別",
                                    pr.RECRUIT_CATEGORIES,
                                    index=max(
                                        0,
                                        pr.RECRUIT_CATEGORIES.index(cat)
                                        if cat in pr.RECRUIT_CATEGORIES
                                        else 0,
                                    ),
                                    key=f"pl_cat_r_{rid}",
                                )
                            with c_edit[1]:
                                if st.button("儲存", key=f"pl_save_r_{rid}", use_container_width=True):
                                    try:
                                        ok = pr.update_prospect(
                                            rid,
                                            {"factfind": ff_val, "recruit_category": new_cat},
                                        )
                                        if ok:
                                            st.toast("已儲存", icon="✅")
                                            st.rerun()
                                        else:
                                            st.error("儲存失敗——未寫入雲端，請再試或撳「重新整理數據」。")
                                    except Exception as e:
                                        st.error(str(e))
                            with c_edit[2]:
                                if st.button("刪除", key=f"pl_del_r_{rid}", use_container_width=True):
                                    if pr.delete_prospect(rid):
                                        st.toast("已刪除", icon="🗑️")
                                        st.rerun()
                                    else:
                                        st.error("刪除失敗——未寫入雲端，請再試或撳「重新整理數據」。")
                    st.divider()
