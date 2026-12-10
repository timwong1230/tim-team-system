"""M+2 page section: accounts.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""


def page_accounts():
    from tt_core import accounts

    st.markdown("### 👥 帳戶管理")
    st.caption("開新同事帳戶、重設忘記咗嘅密碼。臨時密碼只會顯示一次，對方第一次登入要自己改密碼。")

    issued = st.session_state.get("_acct_issued")
    if issued:
        st.success(
            f"**{issued['username']}** 嘅臨時密碼：`{issued['temp']}`\n\n"
            "請即刻 WhatsApp 俾對方；離開呢頁後唔會再顯示。",
            icon="🔑",
        )
        if st.button("我已經記低 / 傳咗", key="acct_issued_ack"):
            st.session_state.pop("_acct_issued", None)
            st.rerun()

    st.markdown("#### 開新帳戶")
    with st.form("acct_create", clear_on_submit=True):
        c1, c2 = st.columns([2, 1])
        with c1:
            new_name = st.text_input("登入名（英文）", placeholder="e.g. Royce")
        with c2:
            new_role = st.selectbox("角色", accounts.ROLES, index=0)
        create = st.form_submit_button("➕ 開戶並產生臨時密碼", type="primary", use_container_width=True)
    if create:
        ok, msg, temp = accounts.admin_create_account(new_name, new_role)
        if ok:
            st.session_state["_acct_issued"] = {"username": new_name.strip(), "temp": temp}
            st.toast(msg, icon="✅")
            st.rerun()
        else:
            st.error(msg)

    st.markdown("#### 現有帳戶")
    rows = [r for r in accounts.list_accounts() if not r["inactive"]]
    if not rows:
        st.info("暫時讀唔到帳戶資料。")
        return
    for r in rows:
        c1, c2, c3 = st.columns([2, 3, 1.4])
        with c1:
            st.markdown(f"**{r['username']}**  \n<span style='opacity:.7'>{r['role']}</span>", unsafe_allow_html=True)
        with c2:
            st.caption(r["status"])
        with c3:
            is_self = r["username"].lower() == str(st.session_state.get("user") or "").lower()
            if r["role"] != "Guest" and not is_self:
                if st.button("重設密碼", key=f"acct_reset_{r['username']}", use_container_width=True):
                    temp = accounts.admin_reset_password(r["username"])
                    st.session_state["_acct_issued"] = {"username": r["username"], "temp": temp}
                    st.rerun()
