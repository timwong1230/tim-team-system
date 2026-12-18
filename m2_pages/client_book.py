"""M+2 page section: client_book (在保客戶).

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_guest`.
"""

def page_client_book():
    """在保客戶 — portal CSV 匯入、救命紙、續保／生日 WhatsApp 草稿。"""
    from tt_core import client_book as book
    from tt_core import client_book_store as store
    from tt_core.client_pdf import build_lifesaver_pdf
    from tt_core.whatsapp_share import wa_me_url

    if is_guest:
        st.warning("訪客唔可以使用在保客戶冊。")
        return

    username = st.session_state["user"]
    st.markdown("## 📁 在保客戶")
    st.caption(
        "上傳公司 portal 客戶／保單 CSV。可下載救命紙、睇 upsell、"
        "續保同生日 WhatsApp 草稿（由你自己發送）。每次確認會覆寫你名下嘅冊。"
    )

    with st.expander("上傳 portal CSV", expanded=True):
        upload = st.file_uploader(
            "選擇 CSV",
            type=["csv"],
            key="book_csv_upload",
            help="FWD portal 匯出嘅客戶名單（唔好提交真實檔去公開地方）。",
        )
        if upload is not None:
            raw = upload.getvalue()
            if st.button("預覽匯入", type="primary", key="book_preview"):
                try:
                    parsed = book.parse_portal_csv(raw)
                    st.session_state["_book_preview"] = {
                        "filename": upload.name,
                        "parsed": parsed,
                    }
                    st.success(
                        f"將匯入 {parsed['person_count']} 人／"
                        f"{parsed['policy_count']} 單／{parsed['cover_count']} 項保障"
                        + (f"（略過 {parsed['skipped']} 行）" if parsed["skipped"] else "")
                    )
                except ValueError as e:
                    st.session_state.pop("_book_preview", None)
                    st.error(str(e))

        preview = st.session_state.get("_book_preview")
        if preview:
            parsed = preview["parsed"]
            st.write(
                f"營業員編號：{', '.join(parsed['agent_codes']) or '—'}"
            )
            if parsed["people"]:
                sample = pd.DataFrame(parsed["people"][:8])
                cols = [c for c in ("display_name", "phone", "dob") if c in sample.columns]
                st.dataframe(sample[cols], use_container_width=True, hide_index=True)
            if st.button("確認寫入我的客戶冊", type="primary", key="book_confirm"):
                try:
                    with st.spinner("寫入 Google Sheets…"):
                        result = store.replace_book(
                            username,
                            people=parsed["people"],
                            covers=parsed["covers"],
                            filename=preview.get("filename") or "",
                        )
                    st.session_state.pop("_book_preview", None)
                    st.session_state.pop("_book_pdf_ready", None)
                    for k in list(st.session_state.keys()):
                        if str(k).startswith("_book_pdf_show_"):
                            del st.session_state[k]
                    st.success(
                        f"已匯入 {result['person_count']} 人、"
                        f"{result['policy_count']} 張保單。"
                    )
                    st.rerun()
                except Exception as e:
                    st.error(f"寫入失敗：{e}")

    try:
        data = store.overview(username)
    except Exception as e:
        st.error(f"讀取客戶冊失敗：{e}")
        return

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("客戶", data["summary"]["person_count"])
    m2.metric("保單", data["summary"]["policy_count"])
    m3.metric("今日生日", data["summary"]["birthdays_today"])
    m4.metric("30 日內續保", data["summary"]["renewals_30d"])
    m5.metric("有 upsell", data["summary"]["upsell_count"])

    def _lifesaver_bytes(person_key: str):
        """Build PDF; reuse session cache so reminders for the same person stay fast."""
        cache = st.session_state.setdefault("_book_pdf_ready", {})
        if person_key in cache:
            return cache[person_key]
        detail = store.person_detail(username, person_key)
        if not detail:
            return None
        pdf = build_lifesaver_pdf(
            person=detail["person"],
            policies=detail["policies"],
            pillars=detail["pillars"],
            upsell=detail["upsell"],
            agent=username,
        )
        name = detail["person"].get("display_name") or "client"
        cache[person_key] = (pdf, name, detail)
        return cache[person_key]

    def _pdf_button(person_key: str, *, key: str):
        """Lazy build — avoid freezing the page by pre-rendering every PDF.
        iPhone: prefer「直接開啟」so Safari opens the PDF instead of the blank file sheet.
        """
        import base64

        ready_flag = f"_book_pdf_show_{key}"
        if not st.session_state.get(ready_flag):
            if st.button("開啟救命紙 PDF", key=f"{key}_prep", use_container_width=True):
                try:
                    packed = _lifesaver_bytes(person_key)
                    if not packed:
                        st.error("搵唔到客戶詳情。")
                        return
                    st.session_state[ready_flag] = True
                    st.rerun()
                except Exception as e:
                    st.error(f"PDF：{e}")
            return
        try:
            packed = _lifesaver_bytes(person_key)
            if not packed:
                st.caption("搵唔到客戶詳情。")
                return
            pdf, name, _ = packed
            b64 = base64.b64encode(pdf).decode("ascii")
            st.markdown(
                f'<a href="data:application/pdf;base64,{b64}" target="_blank" rel="noopener" '
                f'download="救命紙-{name}.pdf" '
                f'style="display:block;text-align:center;padding:0.65rem 1rem;'
                f'background:#1a2b4c;color:#fff;border-radius:8px;font-weight:600;'
                f'text-decoration:none;margin-bottom:0.4rem;">直接開啟救命紙</a>',
                unsafe_allow_html=True,
            )
            st.download_button(
                "另存 PDF 檔案",
                data=pdf,
                file_name=f"救命紙-{name}.pdf",
                mime="application/pdf",
                key=f"{key}_dl",
                use_container_width=True,
            )
            st.caption("iPhone：優先撳「直接開啟」。若見到檔案圖示，再撳 Open in Preview。")
        except Exception as e:
            st.error(f"PDF：{e}")

    birthdays = data["reminders"]["birthdays"]
    renewals = data["reminders"]["renewals"]
    if birthdays or renewals:
        st.markdown("### 今日／近期提醒")
        st.caption("每個提醒可開啟該客人救命紙（含四大保障 pie chart）。")
        for b in birthdays:
            st.write(f"🎂 **{b['display_name']}** 今日生日")
            c1, c2 = st.columns(2)
            with c1:
                st.link_button("開 WhatsApp", b["wa_url"], use_container_width=True)
            with c2:
                _pdf_button(b["person_key"], key=f"book_pdf_bday_{b['person_key']}")
            with st.expander(f"生日訊息 · {b['display_name']}", expanded=False):
                st.code(b["whatsapp"])
        for r in renewals:
            st.write(
                f"⏰ **{r['display_name']}** · 保單 `{r['policy_no']}` · "
                f"{r['premium_due']}（餘 {r['days_left']} 日）"
            )
            c1, c2 = st.columns(2)
            with c1:
                st.link_button("續保 WhatsApp", r["wa_url"], use_container_width=True)
            with c2:
                _pdf_button(
                    r["person_key"],
                    key=f"book_pdf_ren_{r['person_key']}_{r['policy_no']}",
                )
            with st.expander(f"續保訊息 · {r['policy_no']}", expanded=False):
                st.code(r["whatsapp"])

    st.markdown("### 客戶名單")
    st.caption("撳開客人 →「開啟救命紙 PDF」（有四大保障 pie chart）。")
    query = st.text_input("搜尋姓名／電話", key="book_search").strip().lower()
    people = data["people"]
    if query:
        people = [
            p for p in people
            if query in " ".join([
                p.get("display_name") or "", p.get("name_en") or "",
                p.get("name_zh") or "", p.get("phone") or "",
            ]).lower()
        ]
    if not people:
        st.info("未有資料——請先上傳 portal CSV。")
    else:
        for p in people:
            label = f"{p['display_name']} · {p['policy_count']} 張保單"
            if p.get("birthday_today"):
                label += " · 今日生日"
            if p.get("upsell"):
                label += " · 缺 " + "／".join(u.replace("保險", "") for u in p["upsell"])
            with st.expander(label, expanded=False):
                detail = store.person_detail(username, p["person_key"])
                if not detail:
                    st.warning("搵唔到詳情。")
                    continue
                person = detail["person"]
                st.caption(" · ".join(
                    x for x in [person.get("phone"), person.get("email"), person.get("dob")] if x
                ))
                b1, b2, b3 = st.columns(3)
                with b1:
                    _pdf_button(p["person_key"], key=f"book_pdf_{p['person_key']}")
                b2.link_button(
                    "生日 WhatsApp",
                    detail["whatsapp"]["birthday"]["url"],
                    use_container_width=True,
                )
                if detail["whatsapp"].get("upsell"):
                    b3.link_button(
                        "Upsell WhatsApp",
                        detail["whatsapp"]["upsell"]["url"],
                        use_container_width=True,
                    )
                pillars = detail["pillars"]
                st.write(
                    "四大保障："
                    + "　".join(f"{x['短名']}={x['status_label']}" for x in pillars)
                )
                for pol in detail["policies"]:
                    st.markdown(
                        f"**保單 {pol['policy_no']}** · {pol.get('policy_status') or ''} · "
                        f"{pol.get('payment_cycle') or ''}"
                        + (f" · 到期 {pol['premium_due']}" if pol.get("premium_due") else "")
                    )
                    for b in pol.get("benefits") or []:
                        st.write(
                            f"- [{str(b.get('pillar') or '').replace('保險', '')}] "
                            f"{b.get('name')}"
                            + (
                                f" · {pol.get('currency') or ''} "
                                f"{float(b.get('premium') or 0):,.2f}"
                                if b.get("premium")
                                else ""
                            )
                        )
                for r in detail["whatsapp"].get("renewals") or []:
                    st.link_button(
                        f"續保 WhatsApp · {r['policy_no']}",
                        r["url"],
                        use_container_width=True,
                    )

    if data["history"]:
        st.markdown("### 最近匯入")
        st.dataframe(pd.DataFrame(data["history"]), use_container_width=True, hide_index=True)
