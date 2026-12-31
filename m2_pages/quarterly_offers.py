"""M+2 page section: quarterly_offers.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def _offer_cell_html(val: str) -> str:
    text = _esc(val).replace("\n", "<br>")
    return text if text else "—"


def _offer_col_class(col_name: str, index: int) -> str:
    """Widen 詳情/說明; keep 備註／項目 label columns narrow."""
    name = str(col_name or "").strip()
    if name == "備註":
        return "offer-note-col"
    if name == "項目":
        # 領獎須知等兩欄表：項目窄、說明闊
        return "offer-label-col"
    if index == 0 or name == "產品":
        return "offer-product"
    if name in {"詳情", "說明", "優惠重點", "優惠", "獎賞", "特別獎金"}:
        return "offer-detail-col"
    if name in {"條件", "繳費", "繳費／條件", "合資格要求", "累積首年保費"}:
        return "offer-mid-col"
    return "offer-detail-col"


def _render_offer_catalog(catalog: dict, *, empty_hint: str, accent: str = "#D4AF37") -> None:
    """Render tables in the main Streamlit DOM (not iframe) so mobile always shows content."""
    sections = list((catalog or {}).get("sections") or [])
    if not sections:
        st.warning(empty_hint)
        return

    banner = str((catalog or {}).get("banner", "") or "").strip()
    footnote = str((catalog or {}).get("footnote", "") or "").strip()
    n_rows = sum(len(s.get("rows") or []) for s in sections)
    st.caption(f"{len(sections)} 個分類 · {n_rows} 項")

    if banner:
        st.markdown(
            f'<div class="offer-banner">{_esc(banner)}</div>',
            unsafe_allow_html=True,
        )

    for section in sections:
        title = _esc(section.get("title", ""))
        cols = list(section.get("columns") or [])
        rows = list(section.get("rows") or [])
        if not cols or not rows:
            continue
        col_classes = [_offer_col_class(c, i) for i, c in enumerate(cols)]
        colgroup = "".join(
            f'<col class="{cls}">' for cls in col_classes
        )
        thead = "".join(
            f'<th class="{col_classes[i]}">{_esc(c)}</th>' for i, c in enumerate(cols)
        )
        body_rows = []
        for row in rows:
            cells = list(row) + [""] * max(0, len(cols) - len(row))
            tds = "".join(
                f'<td class="{col_classes[j]}">'
                f"{_offer_cell_html(str(cells[j] if j < len(cells) else ''))}</td>"
                for j in range(len(cols))
            )
            body_rows.append(f"<tr>{tds}</tr>")
        st.markdown(
            f"""
            <div class="offer-section">
              <div class="offer-section-title">
                <span class="offer-section-bar" style="background:{accent}"></span>{title}
              </div>
              <div class="offer-table-wrap">
                <table class="offer-table offer-table-fixed offer-cols-{len(cols)}">
                  <colgroup>{colgroup}</colgroup>
                  <thead><tr>{thead}</tr></thead>
                  <tbody>{''.join(body_rows)}</tbody>
                </table>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if footnote:
        st.caption(footnote)


def _render_offer_pdf_import(quarter: str, kind: str) -> None:
    from tt_core import offer_import as oi
    from tt_core.coach_knowledge import extract_pdf_text
    from tt_core.proposal_offers import PRODUCT_OFFER_TOKENS

    kind_label = "客戶優惠" if kind == "customer" else "營業員獎賞"
    state = st.session_state.get("_offer_import")
    if state and (state["quarter"], state["kind"]) != (quarter, kind):
        state = None
    with st.expander(f"📄 Leader：由 PDF 匯入 {quarter} {kind_label}（自動解析）", expanded=bool(state)):
        if not state:
            st.caption(
                "上載 Flash Report／優惠單張 PDF，系統會抽出每個產品嘅優惠，"
                "你檢查同修改後先儲存。儲存後季度優惠表同計劃書會即刻用新內容。"
            )
            with st.form(f"offer_pdf_{quarter}_{kind}"):
                pdf = st.file_uploader("優惠 PDF", type=["pdf"])
                mode = st.radio(
                    "匯入方式",
                    ["merge", "replace"],
                    format_func=lambda m: "合併：只更新 PDF 有提及嘅產品，其他保留"
                    if m == "merge"
                    else "取代：呢季只用 PDF 內容",
                )
                go = st.form_submit_button("🔍 解析 PDF", type="primary", use_container_width=True)
            if go:
                if not pdf:
                    st.warning("請揀 PDF。")
                    return
                with st.spinner("讀取同解析中（用 AI 時約需 10–30 秒）…"):
                    text, pages = extract_pdf_text(pdf.getvalue())
                    if len(text) < 50:
                        st.error("讀唔到 PDF 文字（可能係掃描圖片）。")
                        return
                    parsed = oi.parse(text, kind)
                    existing, banner, footnote = oi.current_rows(quarter, kind)
                    rows = oi.merge(existing, parsed["items"]) if mode == "merge" else parsed["items"]
                st.session_state["_offer_import"] = {
                    "quarter": quarter,
                    "kind": kind,
                    "rows": rows,
                    "banner": parsed["banner"] or banner,
                    "footnote": parsed["footnote"] or footnote,
                    "method": parsed["method"],
                    "parsed": len(parsed["items"]),
                    "ai_error": parsed.get("ai_error", ""),
                    "source": f"{pdf.name}（{pages} 頁）",
                }
                st.rerun()
            return

        how = "AI 解析" if state["method"] == "ai" else "關鍵字解析（未接 AI key，請仔細檢查）"
        st.info(f"{state['source']} · {how} · 搵到 {state['parsed']} 項。請檢查下表，可直接改字、加行或刪行。")
        if state.get("ai_error"):
            st.caption(f"AI 解析失敗，已改用關鍵字解析：{state['ai_error']}")
        banner = st.text_input("推廣期／總覽", value=state["banner"], key="oi_banner")
        footnote = st.text_input("條款備註", value=state["footnote"], key="oi_footnote")
        df = pd.DataFrame(state["rows"], columns=["section", "product", "offer", "note"])
        edited = st.data_editor(
            df,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            key="oi_editor",
            column_config={
                "section": st.column_config.TextColumn("類別", width="small"),
                "product": st.column_config.TextColumn("產品", required=True),
                "offer": st.column_config.TextColumn("優惠重點", width="large"),
                "note": st.column_config.TextColumn("備註"),
            },
        )
        if kind == "customer":
            tokens = [t for ts in PRODUCT_OFFER_TOKENS.values() for t in ts]
            linked = [str(p) for p in edited["product"].fillna("") if any(t in str(p) for t in tokens)]
            st.caption(f"計劃書會自動掛優惠嘅產品：{('、'.join(linked)) if linked else '（冇）'}")
        c1, c2 = st.columns(2)
        with c1:
            if st.button(f"💾 確認儲存到 {quarter} {kind_label}", type="primary", use_container_width=True, key="oi_save"):
                rows = edited.fillna("").to_dict("records")
                with st.spinner("儲存中…"):
                    res = oi.save(quarter, kind, rows, banner=banner, footnote=footnote)
                st.session_state.pop("_offer_import", None)
                st.toast(
                    f"已儲存 {res['written']} 項" + ("" if res["synced"] else "（部分未同步，已排隊補寫）"),
                    icon="✅",
                )
                st.rerun()
        with c2:
            if st.button("取消", use_container_width=True, key="oi_cancel"):
                st.session_state.pop("_offer_import", None)
                st.rerun()


def page_quarterly_offers():
    st.markdown("## 季度優惠 & 獎賞")
    st.caption(
        "表格一覽 · Q1 客戶優惠來自 FWD Flash Report PDM98/2026；"
        "Q4 來自 PDM76/2026、危疾全應援「100%應援您旅程」客戶優惠單張、"
        "理財顧問獎賞 TA261048。僅供內部參考，條款以官方文件為準。"
        "出計劃書時會自動掛上對應產品嘅客戶優惠。"
    )

    quarters = _quarters_map()
    q_keys = list(quarters.keys())
    cur = _current_quarter_key()
    default_idx = q_keys.index(cur) if cur in q_keys else 0
    labels = [f"{k} {quarters[k]['label']}（{quarters[k]['period']}）" for k in q_keys]
    choice = st.radio(
        "季度",
        options=q_keys,
        index=default_idx,
        format_func=lambda k: labels[q_keys.index(k)],
        horizontal=not MOBILE,
        label_visibility="collapsed",
    )
    meta = quarters[choice]
    st.markdown(
        f"""
        <div class="challenge-header-box">
          <strong>{choice} {meta['label']}</strong> · {meta['period']}<br>
          <span style="color:#6B7280;font-size:0.92rem;">而家系統季度：{cur}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    kind = st.radio(
        "類型",
        options=["customer", "agent"],
        format_func=lambda k: "客戶優惠" if k == "customer" else "營業員獎賞",
        horizontal=True,
        key=f"offer_kind_{choice}",
    )
    catalog = get_quarterly_catalog(choice, kind)
    _render_offer_catalog(
        catalog,
        empty_hint=(
            "呢季未有客戶優惠表。Q1 客戶優惠已入預設；營業員獎賞請等官方 Flash Report。"
            if choice == "Q1"
            else (
                "呢季暫時未有資料。Q1／Q4 有預設表，或 Reboot 後再試。"
                if choice not in {"Q1", "Q4"}
                else "未能載入呢季表格。請去 Streamlit Manage app → Reboot 後再入。"
            )
        ),
        accent="#D4AF37" if kind == "customer" else "#C4895A",
    )

    if is_leader:
        _render_offer_pdf_import(choice, kind)
        with st.expander("Leader：新增 / 刪除優惠項目", expanded=False):
            st.caption("寫入 Google Sheet `quarterly_offers`。有 Sheet 資料時會覆蓋該季預設內容。")
            with st.form("quarterly_offer_form", clear_on_submit=True):
                kind = st.selectbox(
                    "類型",
                    ["customer", "agent"],
                    format_func=lambda k: "客戶優惠" if k == "customer" else "營業員獎賞",
                )
                title = st.text_input("標題", placeholder="e.g. 首年保費折扣 / FYC Bonus")
                detail = st.text_area("詳情", height=100)
                note = st.text_input("備註（可留空）", placeholder="限期、條款提示…")
                sort = st.number_input("排序", min_value=0, value=0, step=1)
                if st.form_submit_button("新增項目", type="primary"):
                    if title.strip() and detail.strip():
                        if add_quarterly_offer(choice, kind, title, detail, note, int(sort)):
                            st.toast("已新增", icon="✅")
                            st.rerun()
                        else:
                            st.error("儲存失敗，請稍後再試")
                    else:
                        st.error("標題同詳情必填")

            st.divider()
            st.caption(f"刪除 {choice} 已存項目（只刪 Sheet 入面嘅）")
            try:
                df_all = read_data("quarterly_offers")
            except Exception:
                df_all = pd.DataFrame()
            if df_all is None or df_all.empty or "quarter" not in df_all.columns:
                st.info("Sheet 未有項目")
            else:
                work = df_all.copy()
                work["quarter"] = work["quarter"].astype(str).str.strip().str.upper()
                work = work[work["quarter"] == choice]
                if work.empty:
                    st.info("呢季 Sheet 未有項目")
                else:
                    for _, row in work.iterrows():
                        kind_label = (
                            "客戶優惠"
                            if str(row.get("kind", "")).lower() == "customer"
                            else "營業員獎賞"
                        )
                        c1, c2 = st.columns([4, 1])
                        c1.markdown(f"**[{kind_label}]** {row.get('title', '')}")
                        if c2.button("刪除", key=f"del_offer_{row.get('id')}"):
                            if delete_quarterly_offer(row.get("id")):
                                st.toast("已刪除", icon="🗑️")
                                st.rerun()
