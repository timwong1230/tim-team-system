"""Weekly settlement report — Tim excluded from rewards/penalties; KK skipped."""

from __future__ import annotations

import _app_src

import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tt_core.constants import CHECKIN_CHALLENGE_SKIP  # noqa: E402
from tt_core.weekly_report import (  # noqa: E402
    build_weekly_settlement_report,
    filter_checkin_challenge,
    is_checkin_challenge_skipped,
    pick_losers,
    pick_mvp_winners,
    report_mentions_skipped,
)


def _df(rows):
    return pd.DataFrame(rows)


def test_kk_is_temporarily_skipped():
    assert "KK" in CHECKIN_CHALLENGE_SKIP
    assert "Bella" in CHECKIN_CHALLENGE_SKIP
    assert "Royce" in CHECKIN_CHALLENGE_SKIP
    assert is_checkin_challenge_skipped("KK")
    assert is_checkin_challenge_skipped("kk")
    assert is_checkin_challenge_skipped("Bella")
    assert is_checkin_challenge_skipped("royce")
    assert not is_checkin_challenge_skipped("Oscar")


def test_tim_never_on_penalty_list():
    wk = _df(
        [
            {"username": "Tim", "wk_score": 0, "wk_count": 0},
            {"username": "Oscar", "wk_score": 0, "wk_count": 0},
            {"username": "Hanes", "wk_score": 7, "wk_count": 3},
        ]
    )
    losers = pick_losers(wk)
    names = set(losers["username"].astype(str))
    assert "Tim" not in names
    assert "Oscar" in names


def test_kk_never_on_penalty_or_detail():
    wk = _df(
        [
            {"username": "Tim", "wk_score": 5, "wk_count": 4},
            {"username": "Oscar", "wk_score": 3, "wk_count": 3},
            {"username": "Hanes", "wk_score": 3, "wk_count": 3},
            {"username": "KK", "wk_score": 0, "wk_count": 0},
            {"username": "Bella", "wk_score": 0, "wk_count": 0},
            {"username": "Royce", "wk_score": 0, "wk_count": 0},
        ]
    )
    losers = pick_losers(wk)
    names = set(losers["username"].astype(str))
    assert "KK" not in names
    assert "Bella" not in names
    assert "Royce" not in names
    report = build_weekly_settlement_report(wk, "2026-10-19", "2026-10-25")
    assert "❌ KK" not in report
    assert "❌ Bella" not in report
    assert "❌ Royce" not in report
    assert "KK:" not in report  # hidden from 詳細戰況
    assert "Bella:" not in report
    assert "Royce:" not in report
    assert "Oscar" in report and "Hanes" in report
    assert "Tim: 5分" in report
    assert "暫時唔計：KK、Bella、Royce" in report
    assert not report_mentions_skipped(report)


def test_fullwidth_kk_also_skipped():
    assert is_checkin_challenge_skipped("ＫＫ")
    wk = _df(
        [
            {"username": "Oscar", "wk_score": 3, "wk_count": 3},
            {"username": "ＫＫ", "wk_score": 0, "wk_count": 0},
        ]
    )
    report = build_weekly_settlement_report(wk, "2026-10-19", "2026-10-25")
    assert "❌" not in report or "KK" not in report.split("詳細")[0]
    assert "ＫＫ" not in report
    stale = "💸 *【罰款名單】*\n❌ KK (得 0 次)\n"
    assert report_mentions_skipped(stale)


def test_kk_filtered_from_challenge_board():
    wk = _df(
        [
            {"username": "Oscar", "wk_score": 3, "wk_count": 3},
            {"username": "KK", "wk_score": 0, "wk_count": 0},
            {"username": "Bella", "wk_score": 0, "wk_count": 0},
            {"username": "Royce", "wk_score": 0, "wk_count": 0},
        ]
    )
    board = filter_checkin_challenge(wk)
    assert list(board["username"]) == ["Oscar"]


def test_tim_highest_score_mvp_goes_to_second():
    wk = _df(
        [
            {"username": "Tim", "wk_score": 10, "wk_count": 3},
            {"username": "Hanes", "wk_score": 7, "wk_count": 3},
            {"username": "Oscar", "wk_score": 3, "wk_count": 3},
        ]
    )
    winners = pick_mvp_winners(wk)
    assert list(winners["username"]) == ["Hanes"]


def test_no_penalty_tim_sponsors_top_non_tim():
    wk = _df(
        [
            {"username": "Tim", "wk_score": 3, "wk_count": 3},
            {"username": "Hanes", "wk_score": 7, "wk_count": 3},
            {"username": "Oscar", "wk_score": 3, "wk_count": 3},
        ]
    )
    report = build_weekly_settlement_report(wk, "2026-10-05", "2026-10-11")
    assert "Hanes" in report and "MVP" in report
    assert "Tim 獎 $100" in report
    assert "❌ Tim" not in report
    assert "Tim: 3分" in report
    assert "Oscar: 3分" in report


def test_with_penalties_exclude_tim_from_fine_list():
    wk = _df(
        [
            {"username": "Tim", "wk_score": 3, "wk_count": 3},
            {"username": "Hanes", "wk_score": 7, "wk_count": 3},
            {"username": "Oscar", "wk_score": 0, "wk_count": 0},
        ]
    )
    report = build_weekly_settlement_report(wk, "2026-10-05", "2026-10-11")
    assert "❌ Oscar" in report
    assert "❌ Tim" not in report
    assert "Hanes" in report
    assert "多謝 1 位同事贊助" in report
    assert "Tim: 3分" in report


def test_app_uses_weekly_report_helper():
    src = _app_src.app_source()
    assert "build_weekly_settlement_report" in src
    assert "filter_checkin_challenge" in src
    assert "filter_checkin_challenge" in src
    assert "暫時唔計 Bella、Royce" in src
