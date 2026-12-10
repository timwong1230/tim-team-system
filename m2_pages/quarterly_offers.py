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


def page_quarterly_offers():
    st.markdown("## 季度優惠 & 獎賞")
    st.caption(
        "表格一覽 · Q4 來自 FWD Flash Report（客戶優惠 PDM76/2026、"
        "危疾全應援「100%應援您旅程」客戶優惠單張、"
        "理財顧問獎賞 TA261048）。僅供內部參考，條款以官方文件為準。"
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
            "呢季暫時未有資料。請確認已選 Q4，或 Reboot 後再試。"
            if choice != "Q4"
            else "未能載入 Q4 表格。請去 Streamlit Manage app → Reboot 後再入。"
        ),
        accent="#D4AF37" if kind == "customer" else "#C4895A",
    )

    if is_leader:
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
