from datetime import date

import pandas as pd
import pytest

from tt_core.sales_insights import (
    Plan, coaching_prompt, evidence, mdrt_plan, open_cases, pipeline, priorities, weekly_counts,
)

TODAY = date(2026, 12, 16)


def case(**overrides):
    return dict(
        username="Ada", name="陳小姐", customer_id="c1", case_id="sale_1", stage="Closing",
        track="做數", status="open", next_date="2026-12-16", updated_at="2026-12-02", fyc=2000,
    ) | overrides


def test_scoped_open_sales_by_stage_without_false_stalls():
    raw = pd.DataFrame([
        case(), case(stage="3Q", updated_at=None, next_date="2026-10-01", fyc=None),
        case(stage=" ", updated_at="2025-01-01", fyc=0), case(stage="舊階段", updated_at="2026-12-03"),
        case(username="Ben", next_date=None, updated_at="2026-12-17"),
        case(status="won"), case(status="paused"), case(status="done"), case(track="招募"),
    ])
    mine = pipeline(raw, "Ada", TODAY)
    assert list(mine.groupby("group", observed=True).size().items()) == [
        ("3Q", 1), ("Closing", 1), ("其他階段", 1), ("未填階段", 1)
    ]
    assert mine["fyc"].sum() == 4000 and mine["fyc"].isna().sum() == 2
    assert mine.loc[mine["stalled"], "stage"].tolist() == ["Closing"]
    assert mine.iloc[0]["due_in"] < 0 and not mine.iloc[0]["stalled"]
    team = pipeline(raw, None, TODAY)
    assert len(team) == 5 and team["stalled"].sum() == 1
    assert pipeline(raw, "", TODAY).empty
    assert raw.iloc[2]["stage"] == " "


def test_weekly_counts_use_roster_and_this_week_only():
    users = pd.DataFrame({"username": ["Ada", "Ben", "KK", "Boss"], "role": ["Member"] * 3 + ["Leader"]})
    acts = pd.DataFrame({"username": "Ada", "date": ["2026-12-13", "2026-12-14", TODAY, "2026-12-17", None]})
    assert weekly_counts(users, acts, TODAY) == {"Ada": 2, "Ben": 0}


def test_priorities_explain_due_stalled_and_weekly_without_leaking_text():
    raw = pd.DataFrame([
        case(username="Ben", next_date="2026-12-01"),
        case(next_date="2026-12-14", updated_at=None, stage="Handling Rejection"),
        case(next_date="2026-12-18", stage="秘密電話 91234567"),
    ]).rename(columns={"name": "person"})
    rows = open_cases(raw.assign(next_action="私人備註"), None, TODAY)
    weekly = {"Ada": 2, "Ben": 0}
    tips = priorities(rows, weekly, "Ada", leader=False)
    assert "逾期 2 日" in tips[0].reason and "顧慮" in tips[0].action
    assert "14 日冇更新" in tips[1].reason
    assert "仲欠 1 次" in tips[2].reason
    team = priorities(rows, weekly, None, leader=True)
    assert "Ben" in team[0].subject and "同事" in team[0].action
    assert "陳小姐" not in team[0].subject
    assert "仲欠 3 次" in team[-1].reason
    for selection, leader in [(tips, False), (team, True)]:
        prompt = coaching_prompt(selection, leader)
        assert "逾期" in prompt and "打卡" in prompt
        assert all(text not in prompt for text in ("Ada", "Ben", "陳小姐", "91234567", "私人備註", "sale_1"))


def test_one_stalled_due_row_is_not_repeated_or_counted_as_missing_activity():
    rows = open_cases(pd.DataFrame([case(person="王生")]), "Ada", TODAY)
    tips = priorities(rows, {}, "Ada", leader=False)
    assert len(tips) == 1 and "今日到期" in tips[0].reason and "冇更新" in tips[0].reason
    assert "欠" not in priorities(pd.DataFrame(), {}, "Ada", leader=False)[0].reason


def test_measured_suggestions_require_personal_sales_and_sufficient_samples():
    cases = pd.DataFrame([
        case(status="won", fyc=f, case_id=i) for i, f in enumerate([100, 200, 300, 0, float("inf")])
    ] + [case(), case(username="Ben", status="won"), case(track="招募", status="won")])
    acts = pd.DataFrame([
        dict(username="Ada", date=TODAY, type=t) for t in ["見面 (1分)"] * 10 + ["簽單 (5分)"] * 3 + ["傾招募"]
    ] + [dict(username="Ben", date=TODAY, type="簽單"),
         dict(username="Ada", date="2026-09-17", type="簽單"),
         dict(username="Ada", date="2026-12-17", type="見面")])
    sample = evidence(cases, acts, "Ada", TODAY)
    assert sample.average == 200 and sample.won_with_fyc == 3
    assert sample.rate_pct == 30
    sparse = evidence(cases.iloc[1:], acts.iloc[1:], "Ada", TODAY)
    assert sparse.average is None and sparse.rate_pct is None
    assert evidence(cases, pd.DataFrame(), "Ada", TODAY).rate_pct is None


def test_mdrt_round_up_each_step_and_handle_goal_met():
    assert mdrt_plan(100001, 10000, 30, 2) == Plan(11, 37, 5)
    assert mdrt_plan(100001, 10000, 30, 3) == Plan(11, 37, 3)
    assert mdrt_plan(0, 10000, 30, 3) == Plan(0, 0, 0)
    for args in [(0, 10, 1), (10, 0, 1), (10, 101, 1), (10, 10, 0), (float("nan"), 10, 1)]:
        with pytest.raises(ValueError):
            mdrt_plan(1000, *args)


def test_lazy_panels_case_drilldown_and_planner_from_member_gap(monkeypatch):
    import sys
    from types import SimpleNamespace

    from streamlit.testing.v1 import AppTest
    from tt_core import data, insights_ui

    requests = []
    cases = pd.DataFrame([case()])

    def index(owner):
        requests.append(owner)
        return cases

    monkeypatch.setitem(sys.modules, "tt_core.customers", SimpleNamespace(case_index=index))
    monkeypatch.setattr(insights_ui, "_weekly", lambda _: {"Ada": 2})
    monkeypatch.setattr(data, "get_all_act", pd.DataFrame)
    monkeypatch.setattr(data, "member_home_metrics", lambda _: {
        "mdrt_progress": 400000, "mdrt_target": 512800, "mdrt_remaining": 112800, "mdrt_met": False,
    })
    app = AppTest.from_string("""
import pandas as pd
import streamlit as st
from tt_core.insights_ui import render_pipeline, render_coaching
def opened(*ids):
    st.session_state["opened"] = ids
render_pipeline(None, opened)
render_coaching("Ada", False, pd.DataFrame(), pd.DataFrame())
""").run()
    assert not app.exception and requests == [None] and not app.number_input
    assert not any(b.label == "開啟個案" for b in app.button)
    app.session_state["pipe_stage_Closing"] = True
    app.session_state["insights_mdrt"] = True
    app.run()
    assert not app.exception and "Ada" in requests
    assert all("陳小姐" not in el.body for el in app.html)
    app.button(key="pipe_open_Ada_c1_sale_1").click().run()
    assert app.session_state["opened"] == ("Ada", "c1", "sale_1")
    assert "12 單" in app.html[-1].body and "5 次" in app.html[-1].body
    app.number_input(key="plan_months_Ada").set_value(6).run()
    assert "3 次" in app.html[-1].body
