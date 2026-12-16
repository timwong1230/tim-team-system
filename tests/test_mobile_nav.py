"""Mobile top nav must sync with programmatic Home button jumps — once."""

from __future__ import annotations

import inspect
import sys
from contextlib import contextmanager
from pathlib import Path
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


def test_mobile_top_nav_only_forces_on_pending():
    """Must not overwrite nav from _menu_choice every run (locks page)."""
    from tt_core.mobile import mobile_top_nav

    src = inspect.getsource(mobile_top_nav)
    assert "_nav_pending" in src
    # Must not blindly sync current/_menu_choice over user nav changes
    assert "if target is not None and existing != target" not in src
    # Must not use selectbox (iPhone treats it as editable text)
    assert "st.selectbox" not in src
    assert "st.popover" in src
    assert "st.button" in src


def test_nav_pending_roundtrip_simulation(monkeypatch):
    """Programmatic jump syncs once; later user pick is not overwritten."""
    from tt_core import mobile as mob

    class FakeSS(dict):
        def pop(self, key, default=None):
            if key in self:
                return dict.pop(self, key)
            return default

    ss = FakeSS()
    ss["_menu_choice"] = "🏠 我的主頁"
    ss["mobile_top_nav"] = "🏠 我的主頁"
    reruns = []

    class FakeSt:
        session_state = ss

        @staticmethod
        def rerun():
            reruns.append(True)

        @staticmethod
        @contextmanager
        def popover(label, **kwargs):
            yield

        @staticmethod
        def button(label, **kwargs):
            return False

    monkeypatch.setattr(mob, "st", FakeSt())

    mob.go_menu("📝 打卡 Check-in")
    assert ss["_menu_choice"] == "📝 打卡 Check-in"
    assert ss["_nav_pending"] == "📝 打卡 Check-in"
    assert reruns == [True]

    # Next run: pending applied, popover shows check-in
    items = ["🏠 我的主頁", "📝 打卡 Check-in", "📋 準客戶名單"]
    menu = mob.mobile_top_nav(items, ss.get("_menu_choice"))
    assert menu == "📝 打卡 Check-in"
    assert "_nav_pending" not in ss

    # User picks Home via button — must NOT be forced back to check-in
    ss["mobile_top_nav"] = "🏠 我的主頁"
    ss["_menu_choice"] = "📝 打卡 Check-in"  # stale until after nav
    menu2 = mob.mobile_top_nav(items, ss.get("_menu_choice"))
    assert menu2 == "🏠 我的主頁"
    assert ss["mobile_top_nav"] == "🏠 我的主頁"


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
    assert 'go_menu("📋 準客戶名單")' in src
    assert 'go_menu("🧠 AI Tim"' in src
    mob = (_ROOT / "tt_core" / "mobile.py").read_text(encoding="utf-8")
    assert "mobile_top_nav" in mob
    assert "go_menu" in mob
    assert "StreamlitWidgetAlreadyInstantiatedError" in mob


def test_phone_top_nav_blocks_text_selection():
    """iPhone must not treat the top menu as copyable / editable text."""
    from tt_core.styles import CUSTOM_CSS as styles
    assert "tt-mobile-nav" in styles
    assert "-webkit-user-select: none" in styles
    assert "-webkit-touch-callout: none" in styles
    mob = (_ROOT / "tt_core" / "mobile.py").read_text(encoding="utf-8")
    nav_src = mob[mob.index("def mobile_top_nav") : mob.index("def go_menu")]
    assert "st.selectbox" not in nav_src
    assert "st.popover" in nav_src
    assert "st.button" in nav_src


def test_phone_top_nav_closes_popover_after_pick(monkeypatch):
    """Selecting a page must remount the popover closed (new key nonce)."""
    from tt_core import mobile as mob

    class FakeSS(dict):
        def pop(self, key, default=None):
            if key in self:
                return dict.pop(self, key)
            return default

    ss = FakeSS()
    ss["mobile_top_nav"] = "🏠 我的主頁"
    ss["phone_top_nav_pop_nonce"] = 0
    clicks = {"n": 0}
    keys_seen = []

    class FakeSt:
        session_state = ss

        @staticmethod
        def rerun():
            clicks["n"] += 1

        @staticmethod
        @contextmanager
        def popover(label, **kwargs):
            keys_seen.append(kwargs.get("key"))
            yield

        @staticmethod
        def button(label, **kwargs):
            # Simulate tapping 準客戶名單 once
            if label == "準客戶名單" and clicks["n"] == 0:
                assert kwargs["icon"] == ":material/contacts:"
                return True
            return False

    monkeypatch.setattr(mob, "st", FakeSt())
    items = ["🏠 我的主頁", "📋 準客戶名單", "📝 打卡 Check-in"]

    # First render: button click bumps nonce and reruns
    mob.mobile_top_nav(items)
    assert ss["mobile_top_nav"] == "📋 準客戶名單"
    assert ss["phone_top_nav_pop_nonce"] == 1
    assert clicks["n"] == 1

    # Next render: popover key uses new nonce → starts closed
    menu = mob.mobile_top_nav(items)
    assert menu == "📋 準客戶名單"
    assert keys_seen[-1] == "phone_top_nav_pop_1"


if __name__ == "__main__":
    test_go_menu_exported()
    test_go_menu_sets_nav_pending_not_widget_key()
    test_mobile_top_nav_only_forces_on_pending()
    test_nav_pending_roundtrip_simulation()
    test_force_home_once_sets_nav_pending()
    test_app_uses_go_menu_on_home_buttons()
    print("mobile nav ok")
