"""M+2 page section: iris_sync.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def _render_drive_report_box(
    *,
    title: str,
    report_kind: str,
    folder_id: str,
    month_fallback: str,
    amount_label: str,
    key_prefix: str,
) -> None:
    """Preview / sync newest file from one Drive inbox."""
    st.markdown(f"##### {title}")
    if not folder_id:
        st.info("請先儲存呢個資料夾 ID。")
        return

    files = list_inbox_files(folder_id=folder_id, limit=6)
    err = st.session_state.get("_iris_drive_error")
    if err:
        st.error(
            f"讀取 Drive 失敗：{err}\n\n"
            "常見原因：未將資料夾共用俾 service account，或 Folder ID 錯。"
        )
    if not files:
        st.warning(
            "資料夾未見 Excel/CSV/PDF。請將對應 report 放進去再試。"
            + ("（MDRT Progress 支援 PDF）" if report_kind == "mdrt" else "")
        )
        return

    st.dataframe(
        [
            {
                "檔名": f.get("name"),
                "更新時間": str(f.get("modifiedTime", ""))[:19].replace("T", " "),
            }
            for f in files
        ],
        use_container_width=True,
        hide_index=True,
    )
    latest = files[0]
    c1, c2 = st.columns(2)
    do_preview = c1.button("預覽最新檔", use_container_width=True, key=f"{key_prefix}_preview")
    do_sync = c2.button(
        "同步最新檔到系統",
        type="primary",
        use_container_width=True,
        key=f"{key_prefix}_sync",
    )
    if not (do_preview or do_sync):
        return

    try:
        raw = download_file(latest["id"])
        raw_df = _iris_call('load_iris_bytes', raw, latest.get("name", "report.xlsx"))
        preview, detected = _iris_call('auto_build_preview', 
            raw_df,
            month_fallback,
            filename=latest.get("name", ""),
            report_kind=report_kind,
        )
        _store_iris_preview(preview)
        st.caption(
            f"報告類型={detected.get('report_kind') or report_kind} · "
            f"姓名={detected.get('agent') or '—'} · "
            f"編號={detected.get('code') or '—'} · "
            f"金額欄={detected.get('mdrt_credit') or detected.get('fyc') or '—'} · "
            f"月份={detected.get('month') or month_fallback}"
        )
        summary = _iris_call('preview_summary', preview)
        st.write(
            f"團隊可同步：**{summary['matched_rows']}** 列 "
            f"（{summary['matched_users']} 人）· "
            f"其他同事將忽略：**{summary['unmapped_agents']}** 個編號"
        )
        show_all = st.checkbox(
            "顯示全部（含非團隊）", value=False, key=f"{key_prefix}_show_all"
        )
        matched_view = preview[preview["matched"]]
        view = preview if show_all else matched_view
        if matched_view.empty:
            st.info("而家未對應到任何團隊成員。請去「② 顧問對應」只加你團隊。")
        st.dataframe(
            view if not view.empty else preview.head(20),
            use_container_width=True,
            hide_index=True,
            column_config={
                "amount": st.column_config.NumberColumn(amount_label, format="$%.0f"),
                "matched": "團隊成員",
            },
        )
        if do_sync:
            if summary["matched_rows"] == 0:
                st.error("未有團隊成員可同步。請先完成顧問對應。")
            else:
                result = _iris_call('apply_report_sync', 
                    preview,
                    st.session_state["user"],
                    latest.get("name", "drive.xlsx"),
                    report_kind=report_kind,
                )
                if report_kind == "mdrt":
                    mark_mdrt_file_synced(latest["id"])
                    st.success(
                        f"已同步 MDRT Progress「{latest.get('name')}」： "
                        f"暫時進度 {result.get('mdrt_updated', result['updated'])} 筆 · "
                        f"{result['matched_users']} 位團隊成員"
                    )
                else:
                    mark_daily_file_synced(latest["id"])
                    st.success(
                        f"已同步 Daily Production「{latest.get('name')}」： "
                        f"MTD_Comp_FYC {result['updated']} 筆 · "
                        f"{result['matched_users']} 位團隊成員 · "
                        f"月份 {', '.join(result.get('months') or []) or '—'}"
                    )
                st.balloons()
    except Exception as e:
        st.error(f"處理失敗：{e}")


def page_iris_sync():
    st.markdown("## 業績報告同步")
    st.markdown(
        """
        <div class="iris-banner">
          <strong>兩份報告 → 兩個數字</strong><br>
          <b>Daily production report</b> → 讀 <b>MTD_Comp_FYC</b>（唔用 MTD_Sub_FYC）→ 每月業績 FYC<br>
          <b>MDRT Progress Report</b> → 讀 <b>Total Credit eligible for MDRT</b> → Leaderboard 暫時進度<br>
          <b>Team SC</b> 仍然喺 Dashboard 人手輸入<br>
          只需對應 TIM TEAM 成員；其他同事會自動忽略。
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_drive, tab_map, tab_sync, tab_log = st.tabs(
        ["① Drive 自動同步（推薦）", "② 顧問對應", "③ 手動上傳", "④ 同步紀錄"]
    )

    with tab_drive:
        sa = service_account_email()
        st.markdown("#### 一次性設定（兩個 Drive 資料夾）")
        st.markdown(
            f"""
1. Google Drive 開 **兩個** 資料夾，例如  
   **`TIM TEAM Daily Production`** 同 **`TIM TEAM MDRT Progress`**
2. 兩個資料夾都共用俾呢個電郵（編輯者）：  
   `{sa or "（讀唔到 service account，請檢查 Streamlit secrets）"}`
3. 分別複製 Folder ID（或完整 folders/ 連結）貼下面儲存
4. 之後：Daily report（Excel/CSV）放第一個資料夾；MDRT Progress Report（**PDF 或 Excel**）放第二個
            """
        )
        d1, d2 = st.columns(2)
        with d1:
            daily_in = st.text_input(
                "Daily Production 資料夾",
                value=get_daily_folder_id(),
                placeholder="Folder ID 或完整 URL",
                key="daily_folder_input",
            )
            if st.button("儲存 Daily 資料夾", type="primary", use_container_width=True):
                fid = _normalize_folder_id(daily_in)
                if not fid:
                    st.error("請貼上有效嘅 Folder ID 或 Drive 連結")
                elif save_daily_folder_id(fid):
                    st.toast(f"已儲存 Daily 資料夾：{fid[:12]}…", icon="✅")
                    st.rerun()
                else:
                    st.error("儲存失敗。可再試一次，或按側欄「重新整理數據」後再儲存。")
        with d2:
            mdrt_in = st.text_input(
                "MDRT Progress 資料夾",
                value=get_mdrt_folder_id(),
                placeholder="Folder ID 或完整 URL",
                key="mdrt_folder_input",
            )
            if st.button("儲存 MDRT 資料夾", type="primary", use_container_width=True):
                fid = _normalize_folder_id(mdrt_in)
                if not fid:
                    st.error("請貼上有效嘅 Folder ID 或 Drive 連結")
                elif save_mdrt_folder_id(fid):
                    st.toast(f"已儲存 MDRT 資料夾：{fid[:12]}…", icon="✅")
                    st.rerun()
                else:
                    st.error("儲存失敗。可再試一次，或按側欄「重新整理數據」後再儲存。")

        st.divider()
        month_drive = st.selectbox(
            "Daily report 若無月份欄，使用此月份",
            [f"{datetime.date.today().year}-{i:02d}" for i in range(1, 13)],
            index=max(0, datetime.date.today().month - 1),
            key="iris_drive_month",
        )

        _render_drive_report_box(
            title="A. Daily production → 每月 FYC（MTD_Comp_FYC）",
            report_kind="daily",
            folder_id=get_daily_folder_id(),
            month_fallback=month_drive,
            amount_label="MTD_Comp_FYC",
            key_prefix="drv_daily",
        )
        st.divider()
        _render_drive_report_box(
            title="B. MDRT Progress → Leaderboard 暫時進度",
            report_kind="mdrt",
            folder_id=get_mdrt_folder_id(),
            month_fallback=month_drive,
            amount_label="Total Credit eligible for MDRT",
            key_prefix="drv_mdrt",
        )

    users = get_team_users()
    member_names = (
        users[users["role"] == "Member"]["username"].tolist() if not users.empty else []
    )

    with tab_map:
        st.markdown("#### 只對應你團隊（其他 Iris 同事可忽略）")
        st.caption(
            "你張報表入面嘅數字（如 30947）多數係 Iris 顧問編號。"
            "只需為 TIM TEAM 成員建立對應；其餘編號唔使理。"
        )

        last_preview = _load_iris_preview()
        pending = _iris_call('unmapped_agents', last_preview) if last_preview is not None else pd.DataFrame()
        if not pending.empty:
            st.markdown("##### 從最新預覽快速對應")
            st.dataframe(
                pending.head(30),
                use_container_width=True,
                hide_index=True,
                column_config={"amount": st.column_config.NumberColumn("金額", format="$%.0f")},
            )
            with st.form("quick_map_form", clear_on_submit=True):
                options = []
                for _, r in pending.iterrows():
                    code = str(r.get("iris_code") or "").strip()
                    name = str(r.get("iris_name") or "").strip()
                    label = code or name
                    if label:
                        options.append(label)
                pick = st.selectbox("揀一個 Iris 編號／姓名", options)
                user_q = st.selectbox("對應到系統 Username", member_names, key="quick_map_user")
                if st.form_submit_button("儲存呢個對應", type="primary"):
                    if pick and user_q:
                        if re.fullmatch(r"\d{4,}", str(pick)):
                            _iris_call('save_agent_mapping', "", str(pick), user_q, "quick-map")
                        else:
                            _iris_call('save_agent_mapping', str(pick), "", user_q, "quick-map")
                        st.toast(f"已對應 {pick} → {user_q}", icon="✅")
                        st.rerun()

        st.markdown("##### 手動新增對應")
        with st.form("map_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            iris_name = c1.text_input("Iris 姓名（可留空）", placeholder="報表有姓名先填")
            iris_code = c2.text_input("Iris 編號", placeholder="例如 30947")
            username = c3.selectbox("系統 Username", member_names)
            notes = st.text_input("備註（可選）")
            if st.form_submit_button("儲存對應", type="primary"):
                if iris_name or iris_code:
                    _iris_call('save_agent_mapping', iris_name, iris_code, username, notes)
                    st.toast("對應已儲存", icon="✅")
                    st.rerun()
                else:
                    st.error("請至少填 Iris 姓名或編號")

        amap = _iris_call('get_agent_map', )
        if amap.empty:
            st.info("未有對應。建議先「預覽最新檔」，再用上面快速對應你團隊。")
        else:
            st.markdown("##### 已儲存對應")
            st.dataframe(amap, use_container_width=True, hide_index=True)

    with tab_sync:
        report_kind_manual = st.radio(
            "報告類型",
            ["daily", "mdrt"],
            format_func=lambda k: (
                "Daily production（MTD_Comp_FYC → 每月 FYC）"
                if k == "daily"
                else "MDRT Progress（Total Credit eligible for MDRT → 暫時進度）"
            ),
            horizontal=False,
            key="manual_report_kind",
        )
        c_dl1, c_dl2 = st.columns(2)
        with c_dl1:
            st.download_button(
                "下載 Daily 範本 CSV",
                data=sample_daily_template_csv(),
                file_name="daily_production_template.csv",
                mime="text/csv",
            )
        with c_dl2:
            st.download_button(
                "下載 MDRT 範本 CSV",
                data=sample_mdrt_template_csv(),
                file_name="mdrt_progress_template.csv",
                mime="text/csv",
            )
        st.caption("檔案上限 8MB。太大請改用上面 Drive 資料夾同步，避免 Cloud Oh no。")
        if "manual_iris_upload_nonce" not in st.session_state:
            st.session_state["manual_iris_upload_nonce"] = 0
        up_nonce = int(st.session_state.get("manual_iris_upload_nonce") or 0)
        uploaded = st.file_uploader(
            "上傳報告檔（≤8MB）",
            type=["xlsx", "xls", "csv", "pdf"],
            help="Daily：Excel/CSV（MTD_Comp_FYC）；MDRT：Excel/CSV/PDF。太大請用 Drive 同步。",
            key=f"manual_iris_upload_{up_nonce}",
        )
        c_clear, _ = st.columns([1, 2])
        with c_clear:
            if st.button("清除／換另一份檔", key=f"manual_iris_clear_{up_nonce}"):
                st.session_state["manual_iris_upload_nonce"] = up_nonce + 1
                st.session_state.pop("_iris_last_preview", None)
                st.session_state["_iris_last_preview_rows"] = []
                st.rerun()
        default_month = datetime.date.today().strftime("%Y-%m")
        month_choice = st.selectbox(
            "Daily report 若無月份欄，使用此月份",
            [f"{datetime.date.today().year}-{i:02d}" for i in range(1, 13)],
            index=max(0, datetime.date.today().month - 1),
            key="manual_month_choice",
        )

        if not uploaded:
            return

        try:
            raw, up_name = _bytes_from_upload(
                uploaded, max_bytes=_IRIS_UPLOAD_MAX_BYTES
            )
            raw_df = _iris_call("load_iris_bytes", raw, up_name)
            del raw
        except Exception as e:
            st.error(f"無法讀取檔案：{e}")
            return

        try:
            st.markdown("#### 原始預覽")
            st.dataframe(raw_df.head(20), use_container_width=True)

            detected = _iris_call("detect_columns", raw_df)
            auto_kind = _iris_call("detect_report_kind", raw_df, up_name)
            if auto_kind in {"daily", "mdrt"} and auto_kind != report_kind_manual:
                st.warning(
                    f"檔案欄位較似 **{auto_kind}** report；你揀咗 **{report_kind_manual}**。"
                    "如果預覽金額唔對，請改上面報告類型。"
                )
            cols = [str(c) for c in raw_df.columns]
            c1, c2 = st.columns(2)
            c3, c4 = st.columns(2)
            col_agent = c1.selectbox(
                "姓名欄",
                ["（無）"] + cols,
                index=(cols.index(detected["agent"]) + 1)
                if detected["agent"] in cols
                else 0,
            )
            col_code = c2.selectbox(
                "編號欄",
                ["（無）"] + cols,
                index=(cols.index(detected["code"]) + 1)
                if detected["code"] in cols
                else 0,
            )

            if report_kind_manual == "mdrt":
                credit_default = (
                    cols.index(detected["mdrt_credit"])
                    if detected.get("mdrt_credit") in cols
                    else 0
                )
                col_amount = c3.selectbox(
                    "暫時進度欄（Total Credit eligible for MDRT）",
                    cols,
                    index=credit_default,
                )
                st.caption("會寫入 Leaderboard 2027 MDRT 暫時進度。Team SC 仍要人手入。")
                preview = _iris_call(
                    "build_mdrt_preview",
                    raw_df,
                    None if col_agent == "（無）" else col_agent,
                    None if col_code == "（無）" else col_code,
                    col_amount,
                )
                amount_label = "Total Credit eligible for MDRT"
            else:
                fyc_default = (
                    cols.index(detected["fyc"]) if detected["fyc"] in cols else 0
                )
                col_amount = c3.selectbox(
                    "當月 FYC 欄（MTD_Comp_FYC）",
                    cols,
                    index=fyc_default,
                    help="唔好揀 Monthly Submission",
                )
                col_month = c4.selectbox(
                    "月份欄",
                    ["（用上方選擇）"] + cols,
                    index=(cols.index(detected["month"]) + 1)
                    if detected["month"] in cols
                    else 0,
                )
                st.caption("會寫入每月業績 FYC。唔會改 Leaderboard 暫時進度／Team SC。")
                preview = _iris_call(
                    "build_sync_preview",
                    raw_df,
                    None if col_agent == "（無）" else col_agent,
                    None if col_code == "（無）" else col_code,
                    col_amount,
                    None if col_month == "（用上方選擇）" else col_month,
                    month_choice or default_month,
                    col_ytd=None,
                )
                amount_label = "MTD_Comp_FYC"

            _store_iris_preview(preview)
            st.markdown("#### 對應結果")
            summary = _iris_call("preview_summary", preview)
            st.write(
                f"團隊可同步：**{summary['matched_rows']}** 列 · "
                f"其他同事將忽略：**{summary['unmapped_agents']}** 個編號"
            )
            st.dataframe(
                preview,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "amount": st.column_config.NumberColumn(
                        amount_label, format="$%.0f"
                    ),
                    "matched": "團隊成員",
                },
            )
            if summary["unmapped_agents"] > 0:
                st.caption(
                    "未對應 = 非團隊／未設定，同步時會自動略過。只需對應 TIM TEAM 成員。"
                )
                with st.expander("查看將被忽略嘅編號"):
                    st.dataframe(
                        _iris_call("unmapped_agents", preview),
                        use_container_width=True,
                        hide_index=True,
                    )

            if st.button(
                "確認同步到系統",
                type="primary",
                disabled=summary["matched_rows"] == 0,
            ):
                result = _iris_call(
                    "apply_report_sync",
                    preview,
                    st.session_state["user"],
                    up_name,
                    report_kind=report_kind_manual,
                )
                if report_kind_manual == "mdrt":
                    st.success(
                        f"MDRT 暫時進度已更新："
                        f"{result.get('mdrt_updated', result['updated'])} 筆 · "
                        f"{result['matched_users']} 位團隊成員"
                    )
                else:
                    st.success(
                        f"每月 FYC 已更新：{result['updated']} 筆 · "
                        f"{result['matched_users']} 位團隊成員 · "
                        f"月份 {', '.join(result['months']) or '—'}"
                    )
                st.balloons()
                # Reset uploader so the next file can be chosen immediately
                st.session_state["manual_iris_upload_nonce"] = (
                    int(st.session_state.get("manual_iris_upload_nonce") or 0) + 1
                )
                st.session_state.pop("_iris_last_preview", None)
                st.session_state["_iris_last_preview_rows"] = []
                st.rerun()
        except Exception as e:
            st.session_state.pop("_iris_last_preview", None)
            st.session_state["_iris_last_preview_rows"] = []
            st.error(f"處理上傳失敗（已清除暫存）：{e}")
            return

    with tab_log:
        log = read_data("iris_sync_log")
        if log.empty:
            st.info("未有同步紀錄")
        else:
            st.dataframe(
                log.sort_values(by="id", ascending=False),
                use_container_width=True,
                hide_index=True,
            )
