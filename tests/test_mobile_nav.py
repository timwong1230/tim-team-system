"""Native phone bottom bar, role-filtered links and one-shot CTA navigation."""

from __future__ import annotations

import inspect
import re
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

import _app_src  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def test_go_menu_exported():
    from tt_core.mobile import go_menu, mobile_top_nav

    assert callable(go_menu)
    assert callable(mobile_top_nav)


def test_go_menu_sets_nav_pending_not_widget_key():
    """go_menu must not assign mobile_top_nav — keep pending-only sync."""
    from tt_core.mobile import go_menu

    src = inspect.getsource(go_menu)
    assert '["_menu_choice"]' in src or "['_menu_choice']" in src
    assert '["_nav_pending"]' in src or "['_nav_pending']" in src
    assert '["mobile_top_nav"]' not in src and "['mobile_top_nav']" not in src
    assert "rerun" in src


_HOME = "🏠 我的主頁"
_AI = "🧠 AI Tim"
_CUSTOMERS = "👤 客戶中心"
_CHECKIN = "📝 打卡 Check-in"
_PROSPECTS = "📋 準客戶名單"
_SETTINGS = "👤 設定"


def _nav_app():
    import streamlit as st
    from tt_core.mobile import go_menu, mobile_top_nav

    with st.container(key="tt-mobile-nav"):
        st.session_state["_menu_choice"] = mobile_top_nav(
            st.session_state["items"], st.session_state.get("_menu_choice")
        )
    if st.button("CTA"):
        go_menu("📝 打卡 Check-in", person="Test")


def _render_nav():
    at = AppTest.from_function(_nav_app)
    at.session_state["items"] = [_HOME, _AI, _CUSTOMERS, _PROSPECTS, _CHECKIN, _SETTINGS]
    at.run()
    assert not at.exception
    return at


def test_phone_shortcuts_and_shared_sidebar_labels():
    from tt_core.mobile import nav_icon, nav_title

    assert nav_title(_CUSTOMERS) == "客戶中心"
    assert nav_icon(_CUSTOMERS) == ":material/person:"
    assert nav_title(_SETTINGS) == "設定"
    assert nav_icon(_SETTINGS) == ":material/settings:"
    at = _render_nav()
    assert [b.label for b in at.button[:4]] == ["主頁", "客戶", "打卡", "AI Tim"]
    assert at.button(key="phone_tab_checkin").proto.icon == ":material/add:"
    more = at.get("popover")[0]
    assert more.proto.popover.label == "更多"
    assert [b.label for b in more.button] == ["準客戶名單", "設定"]
    assert not at.selectbox
    at.button(key="phone_tab_customers").click().run()
    assert at.session_state["_menu_choice"] == _CUSTOMERS
    assert at.button(key="phone_tab_customers").proto.type == "primary"
    assert at.caption[0].value == "目前頁面 · 客戶中心"


def test_nav_pending_roundtrip():
    """A CTA updates the active tab once; the following tap wins."""
    at = _render_nav()
    at.button[-1].click().run()
    assert at.session_state["_menu_choice"] == _CHECKIN
    assert at.session_state["person"] == "Test"
    assert "_nav_pending" not in at.session_state
    assert at.button(key="phone_tab_checkin").proto.type == "primary"
    at.button(key="phone_tab_home").click().run()
    assert at.session_state["_menu_choice"] == _HOME
    assert at.session_state["mobile_top_nav"] == _HOME
    assert at.button(key="phone_tab_home").proto.type == "primary"


def test_guest_drops_stale_pages_and_disallowed_pending():
    at = _render_nav()
    at.button(key="phone_tab_customers").click().run()
    at.session_state["_nav_pending"] = _CHECKIN
    at.session_state["items"] = [_HOME, _AI, "📁 常用表格", _SETTINGS]
    at.run()
    assert at.session_state["_menu_choice"] == _HOME
    assert "_nav_pending" not in at.session_state
    assert [b.label for b in at.button[:-1]] == ["主頁", "AI Tim", "常用表格", "設定"]
    assert [b.label for b in at.get("popover")[0].button] == ["常用表格", "設定"]
    at.button(key="phone_tab_ai").click().run()
    assert at.session_state["_menu_choice"] == _AI


def test_more_remounts_closed_and_marks_selection_after_pick():
    at = _render_nav()
    more = at.get("popover")[0]
    assert more.button[0].proto.icon == ":material/contacts:"
    more.button[0].click().run()
    assert at.session_state["_menu_choice"] == _PROSPECTS
    reopened = at.get("popover")[0]
    assert reopened.proto.id != more.proto.id
    assert not reopened.proto.popover.open
    assert reopened.proto.popover.type == "primary"
    assert reopened.button[0].proto.type == "primary"
    assert at.caption[0].value == "目前頁面 · 準客戶名單"
    at.run()
    assert at.session_state["_menu_choice"] == _PROSPECTS
    at.button(key="phone_tab_ai").click().run()
    assert at.get("popover")[0].proto.popover.type == "secondary"


def test_force_home_once_sets_nav_pending():
    src = _app_src.app_source()
    assert "_force_home_once" in src
    assert "def _reset_nav_to_home" in src
    assert "_reset_nav_to_home()" in src
    assert 'HOME_MENU = "🏠 我的主頁"' in src


def test_login_and_logout_reset_nav_to_home():
    """Fresh login must clear sticky menu keys so user lands on 我的主頁."""
    src = _app_src.app_source()
    login_fn = src[src.index("def _do_login") : src.index("if MOBILE:", src.index("def _do_login"))]
    assert "_reset_nav_to_home()" in login_fn
    assert 'key="sidebar_logout"' in src
    logout_block = src[
        src.index('key="sidebar_logout"') : src.index("if PHONE:", src.index('key="sidebar_logout"'))
    ]
    assert "_do_logout()" in logout_block
    logout_fn = src[src.index("def _do_logout") : src.index("\ndef ", src.index("def _do_logout") + 1)]
    assert "_reset_nav_to_home()" in logout_fn
    assert "def _render_sidebar_nav" in src
    reset_fn = src[src.index("def _reset_nav_to_home") : src.index("def _esc_html")]
    assert "mobile_top_nav" in reset_fn
    assert "desktop_main_menu" in reset_fn
    assert "_nav_pending" in reset_fn


def test_app_uses_go_menu_on_home_buttons():
    src = _app_src.app_source()
    assert "from tt_core.mobile import" in src
    assert "go_menu" in src
    assert 'go_menu("📝 打卡 Check-in")' in src
    assert 'go_menu("👤 客戶中心")' in src
    assert 'go_menu("📋 準客戶名單")' in (_ROOT / "tt_core/customer_ui.py").read_text(encoding="utf-8")
    assert 'go_menu("🧠 AI Tim"' in src
    mob = (_ROOT / "tt_core" / "mobile.py").read_text(encoding="utf-8")
    assert "mobile_top_nav" in mob
    assert "go_menu" in mob
    assert "StreamlitWidgetAlreadyInstantiatedError" in mob


def test_phone_dock_reserves_space_and_blocks_text_selection():
    """The phone bar must not overlay form buttons or the sticky chat input."""
    from tt_core.styles import CUSTOM_CSS as styles
    assert "tt-mobile-nav" in styles
    assert "position: fixed" in styles
    assert "env(safe-area-inset-bottom" in styles
    assert "100dvh - var(--dock-height)" in styles
    assert "-webkit-user-select: none" in styles
    assert "-webkit-touch-callout: none" in styles


def test_cloud_manage_app_clearance_is_shared_by_nav_and_scrollport():
    """The host can cover the last 44px even when the iPhone inset is zero."""
    from tt_core.styles import CUSTOM_CSS as styles

    clearance = re.search(r"--dock-clearance:\s*max\((\d+)px,\s*env\(safe-area-inset-bottom", styles)
    assert clearance and int(clearance[1]) >= 44
    assert "--dock-height: calc(68px + var(--dock-clearance))" in styles
    dock = styles.split(":has(> .st-key-tt-mobile-nav) {", 1)[1].split("}", 1)[0]
    assert "height: var(--dock-height)" in dock
    assert re.search(r"padding: [^;]*var\(--dock-clearance\)", dock)
