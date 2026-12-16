"""Render every M+2 menu page headlessly and fail on any uncaught exception."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

_APP = str(Path(__file__).resolve().parents[1] / "app.py")

MENUS = [
    "🏠 我的主頁",
    "🧠 AI Tim",
    "📊 團隊 Dashboard",
    "📋 準客戶名單",
    "📝 打卡 Check-in",
    "🏅 龍虎榜",
    "🎁 季度優惠 & 獎賞",
    "📁 常用表格",
    "🧰 客戶工具",
    "🎯 招募工具",
    "👤 設定",
    "🩺 系統狀態",
    "👥 帳戶管理",
]


@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path, monkeypatch):
    from tt_core import cache_store

    monkeypatch.setattr(cache_store, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(cache_store, "META_PATH", tmp_path / "_meta.json")
    cache_store.invalidate_memory()
    yield
    cache_store.invalidate_memory()


@pytest.mark.parametrize("menu", MENUS)
def test_page_renders_without_exception(menu):
    at = AppTest.from_file(_APP, default_timeout=90)
    at.session_state["logged_in"] = True
    at.session_state["user"] = "Tim"
    at.session_state["role"] = "Leader"
    at.session_state["avatar"] = ""
    at.session_state["_warmed_at"] = 1.0
    at.session_state["_menu_choice"] = menu
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    # No Sheets credentials here, so background writes queue and show this banner.
    errors = [str(e.value) for e in at.error if "未寫入雲端" not in str(e.value)]
    assert not errors, errors


def test_collapsed_prospects_do_not_build_product_widgets(monkeypatch):
    import pandas as pd
    from tt_core import prospects

    rows = pd.DataFrame([{
        "id": i, "name": f"客戶 {i}", "year": prospects.current_year(),
        "quarter": i % 4 + 1, "list_type": "sales", "fyc": 100,
    } for i in range(40)])
    monkeypatch.setattr(prospects, "get_prospects", lambda **kwargs: rows)
    at = AppTest.from_file(_APP)
    for key, value in dict(logged_in=True, user="Demo", role="Member", avatar="",
                           _menu_choice="📋 準客戶名單").items():
        at.session_state[key] = value
    at.run()
    assert not at.error and not at.exception
    assert any("新增準客戶" in panel.label for panel in at.expander)
    assert not at.number_input
    at.text_input(key=f"pl_search_Demo_{prospects.current_year()}").input("客戶 37").run()
    assert [p.label for p in at.expander if "客戶 " in p.label] == ["客戶 37　·　FYC $100.00"]


def test_checkin_does_not_load_history_until_selected(monkeypatch):
    calls = []
    monkeypatch.setattr("tt_core.data.get_all_act", lambda: calls.append(True))
    at = AppTest.from_file(_APP)
    for key, value in dict(logged_in=True, user="Demo", role="Member", avatar="",
                           _menu_choice="📝 打卡 Check-in").items():
        at.session_state[key] = value
    at.run()
    assert not at.exception and not at.error
    assert at.text_input(key="ci_person") is not None
    assert not calls
