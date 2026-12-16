"""iPad / desktop sidebar nav — professional button rail (no radio dots)."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch
import _app_src  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_APP = _app_src.app_source()
from tt_core.styles import CUSTOM_CSS as _STYLES


def test_is_tablet_detects_ipad():
    from tt_core import mobile as mob

    with patch.object(mob, "_user_agent", return_value="Mozilla/5.0 (iPad; CPU OS 17_0)"):
        assert mob.is_tablet() is True
        assert mob.is_phone() is False
        assert mob.is_mobile() is True


def test_is_phone_excludes_ipad():
    from tt_core import mobile as mob

    with patch.object(
        mob, "_user_agent", return_value="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0)"
    ):
        assert mob.is_tablet() is False
        assert mob.is_phone() is True


def test_app_uses_button_sidebar_nav_not_radio():
    assert "SIDEBAR_NAV" in _APP
    assert "def _render_sidebar_nav" in _APP
    assert 'type="primary" if label == current else "secondary"' in _APP
    assert 'on_click=_select_sidebar_page' in _APP
    # Must not use st.radio for the main sidebar menu anymore
    side_nav_fn = _APP[
        _APP.index("def _render_sidebar_nav") : _APP.index(
            "if \"logged_in\" not in st.session_state"
        )
    ]
    assert "st.radio" not in side_nav_fn
    assert "st.button" in side_nav_fn


def test_sidebar_css_has_subtle_active_state():
    active = _STYLES.split('[data-testid="stSidebar"] .stButton > button[kind="primary"] {')[1].split("}")[0]
    assert "background: var(--gold-soft)" in active
    assert "color: var(--gold-deep)" in active
    assert "box-shadow" not in active
