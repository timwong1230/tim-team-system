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
    "👤 客戶中心",
    "📋 準客戶名單",
    "🗂️ 在保客戶",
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


def test_checkin_retains_prefill_on_validation_and_resets_on_success(monkeypatch):
    writes = []
    monkeypatch.setattr("tt_core.data.add_pipeline_checkin", lambda user, **kw: writes.append(kw))
    at = AppTest.from_file(_APP)
    for key, value in dict(logged_in=True, user="Demo", role="Member", avatar="",
                           ci_prefill_person="陳先生", _menu_choice="📝 打卡 Check-in").items():
        at.session_state[key] = value
    at.run()
    at.text_area(key="ci_notes_0").input("保留呢段資料")
    at.form_submit_button[0].click().run()
    assert not writes and not at.exception
    assert "請填寫下一步" in at.error[0].value
    assert at.text_input(key="ci_person").value == "陳先生"
    assert at.text_area(key="ci_notes_0").value == "保留呢段資料"
    at.text_input(key="ci_next_0").input("安排面談")
    at.form_submit_button[0].click().run()
    assert not at.exception and not at.error
    assert len(writes) == 1 and writes[0]["person"] == "陳先生"
    assert at.text_input(key="ci_person").value == ""
    assert at.text_input(key="ci_next_1").value == ""


def test_new_sales_prospect_resets_only_after_success(monkeypatch):
    writes = []
    monkeypatch.setattr("tt_core.prospects.add_sales_prospect", lambda user, **kw: writes.append(kw))
    at = AppTest.from_file(_APP)
    for key, value in dict(logged_in=True, user="Demo", role="Member", avatar="",
                           pl_as_expander=True, _menu_choice="📋 準客戶名單").items():
        at.session_state[key] = value
    at.run()
    at.text_input(key="pl_as_g0_name").input("陳先生")
    at.selectbox(key="pl_as_q").select(3)
    at.button(key="pl_as_g0_submit").click().run()
    assert not writes and not at.exception
    assert at.text_input(key="pl_as_g0_name").value == "陳先生"
    at.number_input[0].set_value(10000.0)
    at.button(key="pl_as_g0_submit").click().run()
    assert not at.error and not at.exception
    assert len(writes) == 1 and writes[0]["quarter"] == 3
    assert at.selectbox(key="pl_as_q").value == 3
    assert at.text_input(key="pl_as_g1_name").value == ""
    assert all(field.value == 0 for field in at.number_input)


@pytest.mark.parametrize("user,role", [("Admin", "Leader"), ("Other", "Member"), ("guest", "Guest")])
def test_other_account_cannot_open_owner_profile(user, role):
    import pandas as pd
    from tt_core import cache_store

    cache_store.save_sheet("prospects", pd.DataFrame([dict(
        id="p", username="Demo", name="PRIVATE NAME", customer_id="secret", case_id="case",
        list_type="sales", factfind="PRIVATE NOTE", fyc="1100", year=2026, quarter=4,
    )]))
    at = AppTest.from_file(_APP)
    for key, value in dict(logged_in=True, user=user, role=role, avatar="",
                           _customer_focus=("Demo", "secret", "case"), _menu_choice="👤 客戶中心").items():
        at.session_state[key] = value
    at.run()
    assert not at.exception and not at.error
    assert not at.text_area
    visible = " ".join(str(el.value) for section in (at.markdown, at.caption, at.text, at.subheader)
                       for el in section)
    assert "PRIVATE" not in visible
    if role == "Leader":
        assert "只供負責同事查閱" in at.info[0].value
    elif role == "Guest":
        assert at.session_state["_menu_choice"] == "🏠 我的主頁"
    else:
        assert any("重新選擇" in w.value for w in at.warning)


def test_prefilled_checkin_keeps_selected_case_and_non_scoring_outcome(monkeypatch):
    import pandas as pd
    from tt_core import cache_store, constants, db, write_queue

    monkeypatch.setattr(db, "get_sheet", lambda _: None)
    cache_store.save_sheet("followups", pd.DataFrame([
        dict(id=rid, username="Demo", customer_id=cid, case_id=case, status="open",
             person="陳先生", track=constants.TRACK_SALES, stage="Closing", next_date="2026-12-16")
        for rid, cid, case in [("1", "first", "a"), ("2", "second", "b")]
    ]))
    at = AppTest.from_file(_APP)
    for key, value in dict(logged_in=True, user="Demo", role="Member", avatar="",
                           _ci_case=("second", "b"), _menu_choice="📝 打卡 Check-in").items():
        at.session_state[key] = value
    at.run()
    assert at.selectbox(key="ci_pick_做數_0").value == "b"
    at.selectbox(key="ci_type_做數_0").select("未能聯絡").run()
    at.text_input(key="ci_next_0").input("再致電")
    at.form_submit_button[0].click().run()
    assert not at.exception
    events = [item for item in write_queue.pending() if item["sheet"] in ("activities", "followups")]
    assert [(e["sheet"], e["action"]) for e in events] == [("followups", "INSERT"), ("followups", "UPDATE")]
    assert events[0]["data"]["outcome"] == "未能聯絡"
    assert events[0]["data"]["case_id"] == "b" and events[1]["row_id"] == "2"
