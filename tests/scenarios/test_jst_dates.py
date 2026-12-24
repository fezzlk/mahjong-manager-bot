"""日本時間の0〜9時(UTCでは前日)の対戦が、当日の日付で扱われることを確認する。"""

from datetime import datetime

import pytest

from application_service import message_service
from domain_model.entities.match import Match
from domain_service import match_service
from repositories import match_repository
from use_cases.group_line import execute_history_use_case

GROUP_ID = "G_jst_dates_0001"


def test_default_match_name_uses_japanese_date(mocker):
    """同じ日本時間の日付なら連番になり、前日の対戦は数えない。"""
    mocker.patch("domain_service.match_service.now_jst", return_value=datetime(2026, 12, 24, 1, 0))
    # 12/23 23:30 JST と 12/24 0:30 JST
    for created_at in (datetime(2026, 12, 23, 14, 30), datetime(2026, 12, 23, 15, 30)):
        match_repository.create(Match(line_group_id=GROUP_ID, created_at=created_at))

    assert match_service.create_with_line_group_id(GROUP_ID).name == "12/24 (2)"


@pytest.mark.parametrize(
    ("period", "expected"),
    [
        ("month", (datetime(2026, 11, 30, 15), None)),
        ("last_month", (datetime(2026, 10, 31, 15), datetime(2026, 11, 30, 15))),
        ("all", (None, None)),
    ],
)
def test_history_period_starts_at_japanese_midnight(mocker, period, expected):
    """UTCではまだ11月30日でも、日本時間の12月1日なら「今月」は12月になる。"""
    mocker.patch.object(execute_history_use_case, "now_jst", return_value=datetime(2026, 12, 1, 3, 0))

    assert execute_history_use_case._period_to_date_range(period) == expected


def test_typed_date_range_is_japanese_midnight():
    from_dt, to_dt, is_valid = message_service.parse_date_range_from_params(
        {"from": "20261201", "to": "20261224"},
    )

    assert is_valid
    assert (from_dt, to_dt) == (datetime(2026, 11, 30, 15), datetime(2026, 12, 23, 15))
    assert message_service.create_range_message(from_dt, to_dt) == (
        "範囲指定: 2026年12月01日0時から2026年12月24日0時まで"
    )


def test_unrepresentable_date_is_reported_as_invalid():
    assert message_service.parse_date_range_from_params({"from": "00010101"}) == (None, None, False)
