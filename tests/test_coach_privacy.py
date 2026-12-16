"""Private case details stay on the owner's local surfaces."""

from unittest.mock import MagicMock

import pandas as pd
import pytest

from tt_core import coach_tim as ct
from tt_core.page_loader import load_pages


@pytest.mark.parametrize("role", ["Member", "Leader"])
def test_provider_fallback_masks_names_and_omits_private_fields(monkeypatch, role):
    case = {
        "person": "Alice", "track": "做數", "stage": "Closing",
        "next_action": "約簽單，病歷秘密", "next_date": "2026-12-17", "note": "家庭秘密",
    }
    base = {"username": "AgentX", "role": role, "due": [case], "upcoming": [{"person": "陳小姐"}]}
    live = {
        **base, "upcoming": [], "ytd_fyc": 12345,
        "tool_hits": {
            "prospects": [{"name": "Ben", "factfind": "薪金秘密", "products": "產品秘密", "fyc": 99887}],
            "stuck": [{"person": "小明", "stage": "私人內容", "track": "私人內容"}],
        },
        "knowledge": [{"title": "範例", "text": "Alice"}],
    }
    query = "幫我拆 ALICE 同小明點跟"
    history = [
        {"role": "user", "content": "跟進 Ben 同陳小姐，仲有 Dora"},
        {"role": "user", "content": "離線秘密", "_mode": "offline"},
        {"role": "assistant", "content": "本機私人答案", "_mode": "offline"},
        {"role": "assistant", "content": "打卡私人摘要"},
        {"role": "assistant", "content": "Alice 今日再約", "_mode": "gemini"},
    ]
    seen = []

    def gather(username, user_text, **kwargs):
        assert username == "AgentX" and user_text == query
        return live, []

    def provider(messages, *, system, **kwargs):
        seen.append((system, messages))
        if len(seen) == 1:
            raise RuntimeError("offline")
        return '先跟【個案1】\n```aitim-action\n{"type":"pipeline_checkin","person":"【個案1】"}\n```'

    cached = pd.DataFrame([{"name": "Dora", "username": "AgentX"}])
    monkeypatch.setattr("tt_core.cache_store.load_sheet", lambda _: (cached, {}))
    monkeypatch.setattr(ct, "gather_live_context", gather)
    for key in ("gemini", "openai"):
        monkeypatch.setattr(ct, f"_secret_{key}_key", lambda: "fake")
        monkeypatch.setattr(ct, f"{key}_chat", provider)
    monkeypatch.setattr(ct, "_secret_gemini_model", lambda: "test")
    monkeypatch.setattr(ct, "_secret_model", lambda: "test")

    answer, mode, meta = ct.reply(query, history, base)
    assert len(seen) == 2 and seen[0] == seen[1]
    system, messages = seen[0]
    assert "12,345" in system and "【個案1】（做數｜Closing）" in system
    assert "幫我拆 【個案1】" in messages[-1]["content"] and "今日再約" in messages[1]["content"]
    for private in ("AgentX", "Alice", "Ben", "小明", "陳小姐", "Dora", "秘密", "私人內容",
                    "本機私人答案", "打卡私人摘要", "2026-12-17", "99887"):
        assert private.lower() not in str(seen).lower()
    assert mode == "openai" and "Alice" in answer and meta["pending"]["payload"]["person"] == "Alice"
    assert history[0]["content"].startswith("跟進 Ben") and "Alice" in ct.format_context_markdown(base)


def test_missing_owner_never_requests_whole_team():
    with pytest.raises(ValueError):
        ct.build_coach_context("")
    assert not ct.run_tool(ct.TOOL_DUE_FOLLOWUPS, username="")["ok"]


def _page(name, *, leader=True):
    st = MagicMock()
    st.session_state = {"user": "Viewer"}
    st.button.return_value = False
    st.columns.return_value = (MagicMock(), MagicMock())
    namespace = {"st": st, "pd": pd, "is_leader": leader}
    load_pages(namespace)
    return namespace[name], st


@pytest.mark.parametrize("leader", [True, False])
def test_manager_sees_only_progress_for_other_agents(leader):
    render, st = _page("_render_stuck_case_rows", leader=leader)
    rows = pd.DataFrame([{
        "username": "AgentX", "person": "Alice", "stage": "Closing", "track": "做數",
        "next_action": "約簽單，私人病歷", "stuck_reason": "私人原因", "note": "私人筆記",
        "next_date": "2026-12-10", "overdue_days": 3,
    }])
    render(rows, key_prefix="team_stuck")
    output = str(st.mock_calls)
    assert "私人" not in output and "Alice" not in output and not st.button.called
    if leader:
        assert all(label in output for label in ("AgentX", "Closing", "約簽單", "逾期 3 日"))
    else:
        assert not st.markdown.called
    rows["username"] = "Viewer"
    render(rows, key_prefix="team_stuck")
    assert "Alice" in str(st.mock_calls) and st.button.called


def test_health_never_sends_queue_data_or_sheet_errors_to_browser(monkeypatch):
    render, st = _page("page_system_health")
    item = {"action": "INSERT", "sheet": "followups", "qid": "q", "error": "私人錯誤",
            "data": {"username": "AgentX", "note": "私人筆記", "person": "Alice"}}
    monkeypatch.setattr("tt_core.write_queue.pending", lambda: [item])
    monkeypatch.setattr("tt_core.health.config_checks", lambda: [])
    monkeypatch.setattr("tt_core.health.last_error", lambda: {"age": "剛才", "detail": "私人內容"})
    monkeypatch.setattr("tt_core.health.cache_freshness", lambda _: [])
    render()
    output = str(st.mock_calls)
    assert "followups" in output and "私人" not in output and "Alice" not in output


def test_checkin_failure_retains_draft_then_queued_clears_without_success(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from tt_core import coach_writes as cw

    monkeypatch.setattr(ct, "llm_configured", lambda: False)
    monkeypatch.setattr(ct, "build_coach_context", lambda *a, **kw: {"username": "Viewer"})
    monkeypatch.setattr(ct, "get_telegram_coach_url", lambda: "")
    results = iter([{"ok": False, "error": "同步失敗"}, {"ok": True, "queued": True, "message": "排隊中"}])
    monkeypatch.setattr(cw, "execute_pending", lambda _: next(results))
    app = AppTest.from_string("""
import datetime, pandas as pd, streamlit as st
from tt_core.constants import *
from tt_core.page_loader import load_pages
load_pages(globals())
is_guest = False
_render_telegram_reminders = lambda *_: None
page_coach_tim()
""")
    app.session_state["user"] = "Viewer"
    app.session_state["coach_tim_write_pending"] = cw.build_pending(
        cw.ACTION_CHECKIN,
        {"person": "Alice", "next_action": "約見", "factfind": "\n".join(f"{i}. 答：好" for i in range(1, 16))},
        username="Viewer", role="Member",
    )
    app.run()
    assert not app.exception and any("外部 AI" in c.value for c in app.caption)
    assert not app.button(key="aitim_confirm_write").disabled
    app.button(key="aitim_confirm_write").click().run()
    assert app.error[0].value == "同步失敗" and app.text_input(key="aitim_w_person").value == "Alice"
    app.button(key="aitim_confirm_write").click().run()
    assert "coach_tim_write_pending" not in app.session_state
    assert app.session_state["coach_tim_messages"][-1]["content"] == "⏳ 排隊中"
