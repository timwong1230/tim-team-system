"""2027 Q1 VA, MDRT and Recruitment challenge rules."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tt_core.constants import (  # noqa: E402
    CHALLENGE_YEAR,
    MDRT_CHALLENGE_PRIOR_DEFAULT,
    MDRT_FIRST_PRIZE,
    MDRT_PRIOR_NONE,
    MDRT_TARGET,
    Q1_TARGET,
    Q1_VA_PRIZE,
    RECRUIT_BONUS_TABLE,
    RECRUIT_NEW_JOINER_MIN_POLICIES,
    encode_prior_mdrt,
    is_prior_mdrt,
    parse_prior_mdrt,
    q1_challenge_months,
    recruit_challenge_bonus,
)
import _app_src  # noqa: E402


def test_challenge_amounts():
    assert CHALLENGE_YEAR == 2027
    assert Q1_TARGET == 88_000
    assert Q1_VA_PRIZE == 8_800
    assert MDRT_TARGET == 512_800
    assert MDRT_FIRST_PRIZE == 20_000
    assert RECRUIT_NEW_JOINER_MIN_POLICIES == 2
    assert MDRT_CHALLENGE_PRIOR_DEFAULT == ["Tim"]
    assert q1_challenge_months() == ["2027-01", "2027-02", "2027-03"]
    assert RECRUIT_BONUS_TABLE == (
        (1, 3_000),
        (2, 8_000),
        (3, 13_000),
        (4, 18_000),
        (5, 23_000),
        (6, 28_000),
    )


def test_recruit_challenge_bonus():
    assert recruit_challenge_bonus(0) == 0
    assert recruit_challenge_bonus(1) == 3_000
    assert recruit_challenge_bonus(2) == 8_000
    assert recruit_challenge_bonus(5) == 23_000
    assert recruit_challenge_bonus(6) == 28_000
    assert recruit_challenge_bonus(9) == 28_000
    assert recruit_challenge_bonus("3") == 13_000
    assert recruit_challenge_bonus(None) == 0


def test_prior_mdrt_list():
    assert parse_prior_mdrt(None) == ["Tim"]
    assert parse_prior_mdrt("") == []
    assert parse_prior_mdrt(MDRT_PRIOR_NONE) == []
    assert parse_prior_mdrt("Tim，Oscar") == ["Tim", "Oscar"]
    assert encode_prior_mdrt([]) == MDRT_PRIOR_NONE
    assert encode_prior_mdrt(["Tim", "tim"]) == "Tim"
    assert is_prior_mdrt("Tim", ["Tim"])
    assert not is_prior_mdrt("Oscar", ["Tim"])


def test_leaderboard_copy_says_first_place():
    src = _app_src.app_source()
    assert "首位完成" in src
    assert "首次完成" not in src
    assert "之前做過 MDRT 唔計" in src
    assert "Q1 VA Challenge" in src
    assert "MDRT Challenge" in src
    assert "Recruitment Challenge" in src
    assert "6 個或以上" in src
    assert "最少交" in src
    assert 'get_data("MDRT_2027")' in src
    assert "往績 MDRT · 不計" in src
