"""iPhone / iPad helpers: device detect, PWA meta, install guidance."""

from __future__ import annotations

import json

import streamlit as st

_APP_URL = "https://tim-team-system.streamlit.app/"


def _brand_bits():
    """Lazy brand load so a stale branding.py cannot break login."""
    name = "TIM TEAM"
    system = "TIM TEAM SYSTEM"
    try:
        import tt_core.branding as b

        name = getattr(b, "BRAND_NAME", name) or name
        system = getattr(b, "BRAND_SYSTEM", system) or system
    except Exception:
        pass
    return name, system


def _user_agent() -> str:
    try:
        return (st.context.headers.get("User-Agent") or "") if hasattr(st, "context") else ""
    except Exception:
        return ""


def is_mobile() -> bool:
    """Best-effort mobile/tablet detect from request User-Agent."""
    ua_l = _user_agent().lower()
    return any(
        k in ua_l
        for k in (
            "iphone",
            "ipad",
            "ipod",
            "android",
            "mobile",
            "crios",
            "fxios",
        )
    )


def is_tablet() -> bool:
    """iPad / Android tablet — prefer left sidebar nav over phone bottom bar."""
    ua_l = _user_agent().lower()
    if "ipad" in ua_l or "tablet" in ua_l:
        return True
    # Android tablets often omit "mobile" in UA
    if "android" in ua_l and "mobile" not in ua_l:
        return True
    return False


def is_phone() -> bool:
    """True phones only — not iPad/tablet."""
    return bool(is_mobile() and not is_tablet())


def is_ios() -> bool:
    ua_l = _user_agent().lower()
    return any(k in ua_l for k in ("iphone", "ipad", "ipod"))


def inject_pwa_head() -> None:
    """Inject light iOS meta (viewport / title / standalone). Leave Streamlit crown icon alone."""
    brand_name, _brand_system = _brand_bits()
    payload = {"brand": brand_name, "version": "tt-meta-v1"}
    payload_js = json.dumps(payload)

    script = f"""
<script>
(function () {{
  var P = {payload_js};
  var doc = document;
  var head = doc.head || doc.getElementsByTagName('head')[0];
  if (!head) return;
  if (head.getAttribute('data-tt-pwa') === P.version) return;

  function upsertMeta(attr, key, value, media) {{
    var sel = 'meta[' + attr + '="' + key + '"]';
    if (media) {{
      sel += '[media="' + media + '"]';
    }} else {{
      sel += ':not([media])';
    }}
    var el = head.querySelector(sel);
    if (!el) {{
      el = doc.createElement('meta');
      el.setAttribute(attr, key);
      if (media) el.setAttribute('media', media);
      head.appendChild(el);
    }}
    el.setAttribute('content', value);
  }}

  upsertMeta('name', 'viewport',
    'width=device-width, initial-scale=1, viewport-fit=cover');
  upsertMeta('name', 'apple-mobile-web-app-capable', 'yes');
  upsertMeta('name', 'mobile-web-app-capable', 'yes');
  upsertMeta('name', 'apple-mobile-web-app-status-bar-style', 'black-translucent');
  upsertMeta('name', 'apple-mobile-web-app-title', P.brand);
  upsertMeta('name', 'application-name', P.brand);
  upsertMeta('name', 'theme-color', '#F4F7FB', '(prefers-color-scheme: light)');
  upsertMeta('name', 'theme-color', '#0F1419', '(prefers-color-scheme: dark)');
  upsertMeta('name', 'theme-color', '#0F1419');
  upsertMeta('property', 'og:title', P.brand);

  try {{ doc.title = P.brand; }} catch (e) {{}}
  head.setAttribute('data-tt-pwa', P.version);

  var standalone = (window.navigator.standalone === true)
    || window.matchMedia('(display-mode: standalone)').matches;
  if (standalone) {{
    doc.documentElement.setAttribute('data-tt-standalone', '1');
  }}
}})();
</script>
"""

    try:
        st.html(script, unsafe_allow_javascript=True)
        return
    except Exception:
        pass
    try:
        import streamlit.components.v1 as components

        components.html(
            f"<!DOCTYPE html><html><head></head><body>{script.replace('var doc = document;', 'var doc = window.parent.document;')}</body></html>",
            height=0,
            width=0,
        )
    except Exception:
        pass


def render_install_guide(*, compact: bool = False) -> None:
    """Safari Add to Home Screen — Streamlit Cloud keeps the crown icon (accepted)."""
    brand_name, _ = _brand_bits()
    body_zh = (
        f"1. 用 **Safari** 打開 {_APP_URL}\n"
        "2. 撳底部分享 → **加到主畫面**\n"
        f"3. 名稱改成 **{brand_name}** → 新增\n"
        "4. 圖示會係 Streamlit 皇冠（Cloud 平台限制，正常）\n"
    )
    if compact:
        with st.expander("加到 iPhone 主畫面", expanded=False):
            st.markdown(body_zh)
            st.caption("iPad 同樣步驟。")
    else:
        st.markdown("### 加到 iPhone 主畫面")
        st.markdown(body_zh)
        st.info(f"加好之後喺主畫面撳圖示就可以快啲開 {brand_name}。")


_NAV_ICONS = {
    "🏠": "home", "🧠": "auto_awesome", "📊": "dashboard", "🔄": "sync",
    "📋": "contacts", "🗂️": "folder_shared", "📝": "edit_calendar", "🏅": "leaderboard",
    "🎁": "redeem", "📁": "folder_open", "🧰": "work_outline",
    "🎯": "group_add", "👥": "manage_accounts", "🩺": "monitor_heart", "👤": "person",
}

_PHONE_SHORTCUTS = {
    "🏠 我的主頁": ("home", "主頁"),
    "👤 客戶中心": ("customers", "客戶"),
    "📝 打卡 Check-in": ("checkin", "打卡"),
    "🧠 AI Tim": ("ai", "AI Tim"),
}


def nav_title(label: str) -> str:
    icon, _, title = label.partition(" ")
    return title if icon in _NAV_ICONS else label


def nav_icon(label: str) -> str:
    if label == "👤 設定":
        return ":material/settings:"
    return f":material/{_NAV_ICONS.get(label.partition(' ')[0], 'apps')}:"


def _bump_phone_nav_popover() -> int:
    """Remount popover with a new key so it starts closed after a pick."""
    n = int(st.session_state.get("phone_top_nav_pop_nonce") or 0) + 1
    st.session_state["phone_top_nav_pop_nonce"] = n
    return n


def _select_phone_page(label: str) -> None:
    # Button callbacks run before the script, so the active tab, popover key
    # and page content all update together without an extra st.rerun().
    st.session_state["mobile_top_nav"] = label
    _bump_phone_nav_popover()


def mobile_top_nav(menu_items: list[str], current: str | None = None) -> str:
    """Phone bottom bar inside ``tt-mobile-nav``; retain the original API/state.

    ``menu_items`` is the role-filtered allowlist. A CTA overrides the active
    tab once; reapplying ``current`` every run would undo subsequent taps.
    """
    valid = list(menu_items or [])
    if not valid:
        return current or ""

    pending = st.session_state.pop("_nav_pending", None)
    if pending in valid:
        _select_phone_page(pending)
    elif st.session_state.get("mobile_top_nav") not in valid:
        st.session_state["mobile_top_nav"] = current if current in valid else valid[0]

    selected = st.session_state["mobile_top_nav"]
    for item, (key, title) in _PHONE_SHORTCUTS.items():
        if item not in valid:
            continue
        st.button(
            title, icon=":material/add:" if key == "checkin" else nav_icon(item),
            key=f"phone_tab_{key}", width="stretch",
            type="primary" if item == selected else "secondary",
            on_click=_select_phone_page, args=(item,),
        )

    more = [item for item in valid if item not in _PHONE_SHORTCUTS]
    if not more:
        return selected
    pop_nonce = int(st.session_state.get("phone_top_nav_pop_nonce") or 0)
    with st.popover(
        "更多", icon=":material/more_horiz:", width="stretch",
        type="primary" if selected in more else "secondary",
        key=f"phone_top_nav_pop_{pop_nonce}",
    ):
        st.caption(f"目前頁面 · {nav_title(selected)}")
        for i, item in enumerate(more):
            st.button(
                nav_title(item), icon=nav_icon(item),
                key=f"phone_top_nav_btn_{pop_nonce}_{i}", width="stretch",
                type="primary" if item == selected else "secondary",
                on_click=_select_phone_page, args=(item,),
            )

    return selected


def go_menu(label: str, **extra) -> None:
    """Navigate to a menu page; phone bottom bar syncs on the next run.

    Only write ``_menu_choice`` + one-shot ``_nav_pending`` here. Do not assign
    widget keys that may already exist this run (legacy selectbox path raised
    ``StreamlitWidgetAlreadyInstantiatedError``). ``mobile_top_nav()`` applies
    ``_nav_pending`` before rendering the popover on the following rerun.
    """
    st.session_state["_menu_choice"] = label
    st.session_state["_nav_pending"] = label
    for k, v in extra.items():
        st.session_state[k] = v
    st.rerun()
