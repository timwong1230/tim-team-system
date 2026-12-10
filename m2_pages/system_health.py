"""M+2 page section: system_health.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""


def page_system_health():
    import datetime as _dt

    from tt_core import health, write_queue
    from tt_core.db import CORE_SHEETS, flush_pending_writes

    st.markdown("### 🩺 系統狀態")
    st.caption("檢查雲端 Sheets 連線、本機快取新鮮度，同埋未成功寫入雲端嘅資料。")

    # --- Pending writes -----------------------------------------------------
    items = write_queue.pending()
    st.markdown("#### 待同步資料")
    if not items:
        st.success("所有資料已同步到雲端。", icon="✅")
    else:
        st.error(f"有 {len(items)} 筆資料未寫入雲端 Sheets。連線恢復後會自動補寫，亦可以即刻重試。", icon="⚠️")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🔁 立即重試全部", type="primary", use_container_width=True, key="health_flush"):
                with st.spinner("補寫中…"):
                    res = flush_pending_writes(force=True) or {"done": 0, "failed": None, "left": 0}
                if res["failed"]:
                    st.error(f"已補寫 {res['done']} 筆；仲有 {res['left']} 筆失敗：{res['failed']}")
                else:
                    st.toast(f"已補寫 {res['done']} 筆", icon="✅")
                    st.rerun()
        with c2:
            if st.button("🗑️ 放棄全部（唔再補寫）", use_container_width=True, key="health_clear"):
                st.session_state["_health_confirm_clear"] = True
        if st.session_state.get("_health_confirm_clear"):
            st.warning("確定放棄？呢啲資料只存在本機，放棄後唔會再寫入雲端。")
            if st.button("確定放棄", key="health_clear_yes"):
                write_queue.clear()
                st.session_state.pop("_health_confirm_clear", None)
                st.rerun()
        for it in items:
            when = _dt.datetime.fromtimestamp(float(it.get("at") or 0)).strftime("%m-%d %H:%M")
            with st.expander(f"{write_queue.describe(it)} · {when} · 試咗 {it.get('attempts', 0)} 次"):
                st.caption(f"最後錯誤：{it.get('error') or '—'}")
                st.json(it.get("data") or {}, expanded=False)
                if st.button("放棄呢筆", key=f"health_drop_{it['qid']}"):
                    write_queue.remove(it["qid"])
                    st.rerun()

    # --- Live Sheets probe --------------------------------------------------
    st.markdown("#### 雲端連線")
    for chk in health.config_checks():
        icon = "✅" if chk["ok"] else "⚠️"
        st.markdown(f"{icon} **{chk['name']}**：{chk['detail']}")
    if st.button("📡 測試 Sheets 連線", key="health_probe"):
        with st.spinner("連線測試中…"):
            st.session_state["_health_probe"] = health.sheets_probe()
    probe = st.session_state.get("_health_probe")
    if probe:
        (st.success if probe["ok"] else st.error)(probe["detail"])
    err = health.last_error()
    if err:
        st.caption(f"最近一次錯誤（{err['age']}）：{err['detail']}")

    # --- Cache freshness ----------------------------------------------------
    st.markdown("#### 本機快取")
    rows = health.cache_freshness(list(CORE_SHEETS))
    label = {"ok": "✅", "warn": "⚠️", "missing": "—"}
    df = pd.DataFrame(
        [
            {
                "狀態": label[r["level"]],
                "工作表": r["sheet"],
                "行數": r["rows"],
                "更新": r["age"],
                "來源": r["source"],
            }
            for r in rows
        ]
    )
    st.dataframe(df, hide_index=True, use_container_width=True)
    if st.button("🔄 由雲端重新載入全部", key="health_warm"):
        with st.spinner("同步雲端…"):
            warm_cache(force=True)
        st.toast("快取已更新", icon="✅")
        st.rerun()
