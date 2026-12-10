"""M+2 page section: profile.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def _render_change_password_form(key: str) -> None:
    from tt_core.accounts import change_password, user_row
    from tt_core.passwords import validate_new_password, verify_password

    with st.form(f"profile_pw_{key}", clear_on_submit=True):
        cur = st.text_input("現時密碼", type="password")
        new = st.text_input("新密碼（最少 6 個字）", type="password")
        new2 = st.text_input("再輸入一次新密碼", type="password")
        submitted = st.form_submit_button("更新密碼", use_container_width=True)
    if not submitted:
        return
    username = st.session_state["user"]
    row = user_row(username) or {}
    if not verify_password(row.get("password"), cur):
        st.error("現時密碼唔啱")
        return
    err = validate_new_password(username, new, new2)
    if err:
        st.error(err)
        return
    change_password(username, new)
    st.toast("密碼已更新", icon="✅")


def page_profile():
    st.markdown("## 個人設定")
    if MOBILE:
        if st.session_state.get("avatar"):
            st.image(st.session_state["avatar"], width=96)
        st.markdown(f"### {st.session_state['user']}")
        st.caption(st.session_state["role"])
        render_install_guide(compact=False)
        with st.expander("更改密碼"):
            _render_change_password_form("m")
        with st.expander("更改頭像"):
            uploaded_file = st.file_uploader("Upload Image", type=["jpg", "png", "jpeg"])
            if uploaded_file is not None and st.button("Upload", use_container_width=True):
                img_str = proc_img(uploaded_file)
                if img_str:
                    update_avt(st.session_state["user"], img_str)
                    st.session_state["avatar"] = img_str
                    st.toast("Avatar Updated!", icon="✅")
                    st.rerun()
    else:
        col1, col2 = st.columns([1, 2])
        with col1:
            if st.session_state.get("avatar"):
                st.image(st.session_state["avatar"], width=150)
        with col2:
            st.markdown(f"### {st.session_state['user']}")
            st.markdown(f"**Role:** {st.session_state['role']}")
            render_install_guide(compact=True)
            with st.expander("更改密碼"):
                _render_change_password_form("d")
            with st.expander("更改頭像"):
                uploaded_file = st.file_uploader("Upload Image", type=["jpg", "png", "jpeg"])
                if uploaded_file is not None and st.button("Upload"):
                    img_str = proc_img(uploaded_file)
                    if img_str:
                        update_avt(st.session_state["user"], img_str)
                        st.session_state["avatar"] = img_str
                        st.toast("Avatar Updated!", icon="✅")
                        st.rerun()
