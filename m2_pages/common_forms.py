"""M+2 page section: common_forms.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

_COMMON_FORMS_CATEGORIES = [
    "簽單表格",
    "行政文件",
    "培訓工具",
    "招募工具",
    "產品資料",
    "Sales Kit",
    "其他",
]
_COMMON_FORMS_FOLDER_KEY = "common_forms_folder_id"
_COMMON_FORMS_ALLOWED_EXT = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".csv",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".txt",
    ".zip",
}


def _common_forms():
    """Lazy-load 常用表格 helpers. Reload only when Cloud cached a stale module."""
    import importlib
    import sys

    try:
        import tt_core.common_forms as m
    except Exception:
        return None
    # Only reload if critical helpers are missing (stale Cloud bytecode)
    needed = ("sync_folder_into_catalog", "list_forms", "ensure_view_link", "get_folder_id")
    if all(callable(getattr(m, name, None)) for name in needed[:2]):
        return m
    try:
        return importlib.reload(sys.modules["tt_core.common_forms"])
    except Exception:
        return m


def _common_forms_folder_id() -> str:
    cf = _common_forms()
    try:
        if cf is not None:
            fn = getattr(cf, "get_folder_id", None)
            if callable(fn):
                return str(fn() or "").strip()
    except Exception:
        pass
    return _get_setting(_COMMON_FORMS_FOLDER_KEY, "")


def _save_common_forms_folder(raw: str) -> bool:
    cf = _common_forms()
    try:
        if cf is not None:
            fn = getattr(cf, "save_folder_id", None)
            if callable(fn):
                return bool(fn(raw))
    except Exception:
        pass
    return bool(_set_setting(_COMMON_FORMS_FOLDER_KEY, _normalize_folder_id(raw)))


def _common_forms_setup_hint() -> str:
    cf = _common_forms()
    try:
        if cf is not None:
            fn = getattr(cf, "setup_hint", None)
            if callable(fn):
                return str(fn())
    except Exception:
        pass
    sa = ""
    try:
        sa = str(service_account_email() or "")
    except Exception:
        sa = ""
    email = sa or "（service account email）"
    return (
        "一次性設定：\n"
        "1. 用你自己嘅 Google 帳號開資料夾，例如「TIM TEAM 常用表格」\n"
        f"2. 將資料夾分享俾 **{email}**（**編輯者** — 先可以自動開放下載連結）\n"
        "3. 複製資料夾連結或 Folder ID，貼喺下面儲存\n"
        "4. 放入文件 →「同步 Drive 資料夾」→「開放全部連結」\n"
        "5. 之後同事開啟唔使再等 approve"
    )


def _list_common_forms_drive_files(folder_id: str, limit: int = 100) -> list:
    """Inline Drive list — works even if Cloud cached an old common_forms.py."""
    cf = _common_forms()
    try:
        if cf is not None:
            fn = getattr(cf, "list_drive_folder_files", None)
            if callable(fn):
                return list(fn(folder_id, limit=limit) or [])
    except Exception:
        pass

    try:
        service = _drive().get_drive_service()
    except Exception:
        service = None
    folder_id = str(folder_id or "").strip()
    if not service or not folder_id:
        return []
    q = (
        f"'{folder_id}' in parents and trashed=false and "
        "mimeType != 'application/vnd.google-apps.folder'"
    )
    try:
        files: list[dict] = []
        page_token = None
        while True:
            resp = (
                service.files()
                .list(
                    q=q,
                    spaces="drive",
                    fields="nextPageToken,files(id,name,mimeType,modifiedTime,size)",
                    orderBy="modifiedTime desc",
                    pageSize=min(100, max(1, limit - len(files))),
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            files.extend(resp.get("files", []) or [])
            page_token = resp.get("nextPageToken")
            if not page_token or len(files) >= limit:
                break
        out = []
        for f in files:
            name = str(f.get("name") or "")
            ext = Path(name).suffix.lower()
            if ext and ext not in _COMMON_FORMS_ALLOWED_EXT:
                continue
            out.append(f)
        return out
    except Exception as e:
        st.session_state["_common_forms_drive_warn"] = str(e)[:240]
        return []


def _sync_common_forms_folder(
    *,
    category: str = "其他",
    uploaded_by: str = "",
    note: str = "",
) -> dict:
    """Sync Drive folder → Sheets. Inline fallback for stale Cloud modules."""
    cf = _common_forms()
    try:
        if cf is not None:
            fn = getattr(cf, "sync_folder_into_catalog", None)
            if callable(fn):
                return dict(
                    fn(
                        category=category,
                        uploaded_by=uploaded_by,
                        note=note,
                    )
                    or {}
                )
    except Exception:
        pass

    folder_id = _common_forms_folder_id()
    if not folder_id:
        return {"ok": False, "error": "未設定常用表格 Drive 資料夾", "added": 0, "skipped": 0}

    files = _list_common_forms_drive_files(folder_id)
    if not files:
        err = st.session_state.pop("_common_forms_drive_warn", "")
        if err:
            return {"ok": False, "error": f"讀取資料夾失敗：{err}", "added": 0, "skipped": 0}
        return {
            "ok": True,
            "added": 0,
            "skipped": 0,
            "message": "資料夾暫時未有可同步檔案（請先用自己帳號放入 PDF／Word／Excel）",
        }

    try:
        from tt_core.db import soft_invalidate

        soft_invalidate("common_forms")
    except Exception:
        pass
    try:
        existing = read_data("common_forms", force=True)
    except Exception:
        existing = pd.DataFrame()
    known_ids = set()
    if existing is not None and not existing.empty and "drive_file_id" in existing.columns:
        known_ids = {
            str(x).strip() for x in existing["drive_file_id"].tolist() if str(x).strip()
        }

    category = str(category or "其他").strip() or "其他"
    note = str(note or "").strip()
    added = 0
    skipped = 0
    failed = 0
    failed_names: list[str] = []
    now = str(datetime.datetime.now())

    for f in files:
        drive_id = str(f.get("id") or "").strip()
        name = str(f.get("name") or "").strip()
        if not drive_id or not name:
            continue
        if drive_id in known_ids:
            skipped += 1
            continue
        title = Path(name).stem or name
        mime = str(f.get("mimeType") or "application/octet-stream")
        row = {
            "title": title,
            "category": category,
            "filename": name,
            "mime": mime,
            "drive_file_id": drive_id,
            "size_bytes": int(f.get("size") or 0),
            "uploaded_by": str(uploaded_by or "").strip(),
            "uploaded_at": str(f.get("modifiedTime") or now)[:19].replace("T", " "),
            "note": note,
        }
        try:
            ok = bool(run_query_gs("INSERT", "common_forms", row))
        except Exception:
            ok = False
        if ok:
            added += 1
            known_ids.add(drive_id)
            try:
                service = _drive().get_drive_service()
                if service:
                    service.permissions().create(
                        fileId=drive_id,
                        body={"type": "anyone", "role": "reader"},
                        supportsAllDrives=True,
                        fields="id",
                    ).execute()
            except Exception:
                pass
        else:
            failed += 1
            if len(failed_names) < 5:
                failed_names.append(name)

    if added == 0 and failed == 0 and skipped > 0:
        msg = (
            f"冇新檔：Drive 入面 {skipped} 份都已經喺清單。"
            "請放入新檔案到資料夾，再撳同步一次。"
        )
    elif failed and added == 0:
        return {
            "ok": False,
            "error": "寫入清單失敗：" + "、".join(failed_names),
            "added": 0,
            "skipped": skipped,
            "failed": failed,
        }
    else:
        msg = f"同步完成：新增 {added} 份，略過已有 {skipped} 份"
        if failed:
            msg += f"，失敗 {failed} 份"

    return {
        "ok": failed == 0 or added > 0,
        "added": added,
        "skipped": skipped,
        "failed": failed,
        "message": msg,
    }


def page_common_forms():
    st.markdown("## 常用表格")
    st.caption(
        "簽單／行政常用文件。撳「開啟檔案」用 Google Drive 開；"
        "睇完關掉新頁／返回即可，唔會困喺下載預覽。"
    )

    cf = _common_forms()
    categories = list(getattr(cf, "CATEGORIES", None) or _COMMON_FORMS_CATEGORIES)
    folder_id = _common_forms_folder_id()

    if is_leader:
        with st.expander("Leader：Drive 資料夾設定", expanded=not bool(folder_id)):
            st.markdown(_common_forms_setup_hint())
            raw = st.text_input(
                "常用表格 Folder ID / Drive 連結",
                value=folder_id,
                placeholder="https://drive.google.com/drive/folders/…",
                key="common_forms_folder_input",
            )
            if st.button("儲存資料夾", type="primary", key="common_forms_save_folder"):
                if _save_common_forms_folder(raw):
                    st.toast("已儲存常用表格資料夾", icon="✅")
                    st.rerun()
                else:
                    st.error("請貼上有效嘅 Folder ID 或 Drive 連結")
            if folder_id:
                st.caption(f"而家 Folder ID：`{folder_id}`")

        with st.expander("Leader：同步 Drive 資料夾（推薦）", expanded=bool(folder_id)):
            st.info(
                "請用你自己 Google 帳號將文件放入資料夾，再撳同步。"
                "可以重複撳同步——已入清單嘅會略過，只加新檔。"
            )
            if not folder_id:
                st.warning("請先完成上面嘅 Drive 資料夾設定。")
            else:
                sync_cat = st.selectbox(
                    "新檔預設分類",
                    categories,
                    key="common_forms_sync_cat",
                )
                sync_note = st.text_input(
                    "新檔備註（可留空）",
                    key="common_forms_sync_note",
                    placeholder="例如：2026 版簽單表格",
                )
                if st.button("同步 Drive 資料夾", type="primary", key="common_forms_sync_btn"):
                    with st.spinner("掃描資料夾…"):
                        result = _sync_common_forms_folder(
                            category=sync_cat,
                            uploaded_by=st.session_state.get("user", ""),
                            note=sync_note,
                        )
                    if result.get("ok"):
                        added = int(result.get("added") or 0)
                        if added:
                            st.toast(result.get("message") or "同步完成", icon="✅")
                        else:
                            st.info(result.get("message") or "冇新檔")
                        # Reset category filter so new files are visible
                        st.session_state["common_forms_cat_filter"] = "全部"
                        st.rerun()
                    else:
                        st.error(result.get("error") or result.get("message") or "同步失敗")
                if st.button(
                    "開放全部連結（免審批）",
                    key="common_forms_share_all",
                    use_container_width=True,
                    help="將清單內每份檔案設為「知道連結即可檢視」，同事唔使再等你 approve",
                ):
                    with st.spinner("開放連結中…"):
                        share_fn = getattr(cf, "share_all_catalog_files", None) if cf else None
                        if callable(share_fn):
                            result = share_fn()
                        else:
                            result = _share_all_common_forms()
                    if result.get("ok"):
                        st.toast(result.get("message") or "已開放", icon="✅")
                    else:
                        st.warning(result.get("message") or "部分檔案未能開放")
                        err = st.session_state.pop("_common_forms_share_warn", "")
                        if err:
                            st.caption(f"詳情：{err}")

        with st.expander("Leader：點樣加新文件？", expanded=False):
            st.info(
                "為免 Streamlit Cloud 上載爆記憶體（Oh no），"
                "**已關閉 app 內上傳**。\n\n"
                "請用自己 Google 帳號把檔案放入 Drive 資料夾，"
                "然後撳上面 **「同步 Drive 資料夾」**。"
            )
            st.caption("共用雲端硬碟／我的雲端硬碟都可以用同步方式。")

    filter_opts = ["全部"] + categories
    cat_filter = st.radio(
        "分類",
        options=filter_opts,
        horizontal=not MOBILE,
        key="common_forms_cat_filter",
    )

    try:
        list_fn = getattr(cf, "list_forms", None) if cf else None
        if callable(list_fn):
            df = list_fn(category=None if cat_filter == "全部" else cat_filter)
        else:
            df = read_data("common_forms")
            if df is not None and not df.empty and cat_filter != "全部":
                df = df[df["category"].astype(str).str.strip() == cat_filter]
    except Exception as e:
        st.error(f"讀取清單失敗：{e}")
        return

    if df is None or df.empty:
        st.info(
            "暫時未有文件。"
            + (
                " Leader：用自己帳號放入 Drive 資料夾後，撳「同步 Drive 資料夾」。"
                if is_leader
                else " 請聯絡 Leader 放入常用表格。"
            )
        )
        return

    st.caption(f"共 {len(df)} 份文件")
    for _, row in df.iterrows():
        rid = row.get("id", "")
        title = str(row.get("title", "") or row.get("filename", "") or "未命名")
        cat = str(row.get("category", "") or "其他")
        fname = str(row.get("filename", "") or "")
        note = str(row.get("note", "") or "").strip()
        by = str(row.get("uploaded_by", "") or "")
        at = str(row.get("uploaded_at", "") or "")[:16]
        fmt = getattr(cf, "format_size", None) if cf else None
        if callable(fmt):
            size_label = fmt(row.get("size_bytes", 0))
        else:
            try:
                n = int(float(row.get("size_bytes", 0) or 0))
                size_label = (
                    f"{n} B"
                    if n < 1024
                    else f"{n/1024:.1f} KB"
                    if n < 1024 * 1024
                    else f"{n/(1024*1024):.1f} MB"
                )
            except Exception:
                size_label = "—"
        drive_id = str(row.get("drive_file_id", "") or "").strip()

        st.markdown(
            f"""
            <div class="challenge-header-box" style="margin-bottom:0.55rem;">
              <strong>{title}</strong>
              <span style="color:#6B7280;font-size:0.9rem;"> · {cat}</span><br>
              <span style="color:#6B7280;font-size:0.88rem;">{fname} · {size_label}</span>
              {"<br><span style='color:#6B7280;font-size:0.88rem;'>" + note + "</span>" if note else ""}
              <br><span style="color:#9CA3AF;font-size:0.8rem;">上傳：{by or "—"} · {at or "—"}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        view_url = _common_forms_view_link(drive_id) if drive_id else ""
        cols = st.columns([2, 1] if is_leader else [1])
        with cols[0]:
            if not drive_id:
                st.warning("缺少 Drive 檔案 ID")
            elif view_url:
                # Shared Drive link — no Request access after Leader opens links
                if hasattr(st, "link_button"):
                    st.link_button(
                        "開啟檔案",
                        view_url,
                        use_container_width=True,
                        type="primary",
                    )
                else:
                    st.markdown(
                        f'<a href="{view_url}" target="_blank" rel="noopener noreferrer">'
                        f"<strong>開啟檔案</strong></a>",
                        unsafe_allow_html=True,
                    )
            else:
                st.warning("未能產生開啟連結")
        if is_leader and len(cols) > 1:
            with cols[1]:
                if st.button("刪除", key=f"del_form_{rid}", use_container_width=True):
                    del_fn = getattr(cf, "delete_form", None) if cf else None
                    if callable(del_fn):
                        result = del_fn(rid, drive_id or None)
                    else:
                        result = {
                            "ok": bool(run_query_gs("DELETE", "common_forms", row_id=rid))
                        }
                    if result.get("ok"):
                        st.toast("已刪除", icon="🗑️")
                        st.rerun()
                    else:
                        st.error(result.get("error") or "刪除失敗")

def _common_forms_view_link(drive_file_id: str) -> str:
    """Build a Drive view URL without calling Drive API (safe during page render)."""
    file_id = str(drive_file_id or "").strip()
    if not file_id:
        return ""
    return f"https://drive.google.com/file/d/{file_id}/view?usp=sharing"


def _share_all_common_forms() -> dict:
    """Inline fallback: anyone-with-link for every catalog file."""
    cf = _common_forms()
    try:
        if cf is not None:
            fn = getattr(cf, "share_all_catalog_files", None)
            if callable(fn):
                return dict(fn() or {})
    except Exception:
        pass
    try:
        existing = read_data("common_forms")
    except Exception:
        existing = pd.DataFrame()
    if existing is None or existing.empty or "drive_file_id" not in existing.columns:
        return {"ok": True, "shared": 0, "failed": 0, "message": "清單未有檔案"}
    shared = 0
    failed = 0
    try:
        service = _drive().get_drive_service()
    except Exception:
        service = None
    if not service:
        return {"ok": False, "shared": 0, "failed": 0, "message": "Drive 未連接"}
    for raw_id in existing["drive_file_id"].tolist():
        drive_id = str(raw_id or "").strip()
        if not drive_id:
            continue
        try:
            service.permissions().create(
                fileId=drive_id,
                body={"type": "anyone", "role": "reader"},
                supportsAllDrives=True,
                fields="id",
            ).execute()
            shared += 1
        except Exception as e:
            msg = str(e).lower()
            if "already" in msg or "duplicate" in msg or "exists" in msg:
                shared += 1
            else:
                failed += 1
                st.session_state["_common_forms_share_warn"] = str(e)[:240]
    return {
        "ok": failed == 0,
        "shared": shared,
        "failed": failed,
        "message": f"已開放連結 {shared} 份" + (f"，失敗 {failed} 份" if failed else ""),
    }
