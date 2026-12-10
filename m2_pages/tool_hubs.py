"""M+2 page section: tool_hubs.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def _medical_uw():
    """Lazy-load medical underwriting helpers (Cloud-safe)."""
    try:
        import tt_core.medical_uw as m

        return m
    except Exception:
        return None


def page_client_tools():
    """Hub for client-facing sales tools — keeps root menu short on mobile."""
    st.markdown("## 🧰 客戶工具")
    st.caption("見客用工具（計劃書／核保／缺口／融資等）；招募 Package 對比喺「招募工具」。")

    options = list(CLIENT_TOOL_LABELS)
    preferred = st.session_state.get("_client_tool")
    if preferred not in options:
        preferred = options[0]
    # Legacy deep-link / force: sync selectbox before widget is created
    if st.session_state.pop("_client_tool_force", None) and preferred in options:
        st.session_state["client_tool_pick"] = preferred
    elif st.session_state.get("client_tool_pick") not in options:
        st.session_state["client_tool_pick"] = preferred

    pick = st.selectbox(
        "揀工具",
        options,
        key="client_tool_pick",
        label_visibility="collapsed" if MOBILE else "visible",
    )
    st.session_state["_client_tool"] = pick
    st.divider()

    if "計劃書" in pick:
        page_proposal()
    elif "核保" in pick:
        page_medical_uw()
    elif "T-Account" in pick or "收入／支出" in pick:
        page_cashflow_taccount()
    elif "保障缺口" in pick:
        page_protection_gap()
    elif "醫療融資" in pick:
        page_medical_finance()
    elif "保費融資" in pick:
        page_pfin()
    else:
        st.info("請揀一個客戶工具。")


def page_recruit_tools():
    """Hub for recruitment interview tools."""
    st.markdown("## 🎯 招募工具")
    st.caption("招募面談用——新人 Package 對比等。")

    options = list(RECRUIT_TOOL_LABELS)
    preferred = st.session_state.get("_recruit_tool")
    if preferred not in options:
        preferred = options[0]
    if st.session_state.pop("_recruit_tool_force", None) and preferred in options:
        st.session_state["recruit_tool_pick"] = preferred
    elif st.session_state.get("recruit_tool_pick") not in options:
        st.session_state["recruit_tool_pick"] = preferred

    pick = st.selectbox(
        "揀招募工具",
        options,
        key="recruit_tool_pick",
        label_visibility="collapsed" if MOBILE else "visible",
    )
    st.session_state["_recruit_tool"] = pick
    st.divider()

    if "Package" in pick or "保險公司新人" in pick:
        page_recruit_package_compare()
    else:
        st.info("請揀一個招募工具。")
