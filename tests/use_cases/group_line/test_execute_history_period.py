"""成績推移のグラフに、選んだ期間がそのまま表れることを確かめる。"""
from datetime import datetime

import pytest

from application_service import graph_service, reply_service, request_info_service
from domain_model.entities.group import Group
from domain_model.entities.history_session import HistorySession
from domain_model.entities.match import Match, MatchStatus
from domain_model.entities.user import User
from domain_model.entities.user_match import UserMatch
from repositories import (
    group_repository,
    history_session_repository,
    match_repository,
    user_match_repository,
    user_repository,
)
from use_cases.group_line import execute_history_use_case
from use_cases.group_line.execute_history_use_case import ExecuteHistoryUseCase

GROUP_ID = "G0123456789abcdefghijklmnopqrstu1"
USER_ID = "U0123456789abcdefghijklmnopqrstu1"


@pytest.mark.parametrize(
    ("period", "match_at", "linked_at", "start_date", "label"),
    [
        # 期間内の最初の対戦が遅くても、期間の始まりから描く
        ("6months", datetime(2026, 9, 19, 12), datetime(2026, 9, 19, 12),
         datetime(2026, 6, 30, 15), "半年 (2026/07/01〜)"),
        ("last_month", datetime(2026, 11, 10), datetime(2026, 11, 10),
         datetime(2026, 10, 31, 15), "先月 (2026/11/01〜11/30)"),
        # 期間の始まりをまたいだ対戦は、その対戦から描く
        ("month", datetime(2026, 11, 30, 14), datetime(2026, 11, 30, 16),
         datetime(2026, 11, 30, 14), "今月 (2026/12/01〜)"),
        ("all", datetime(2026, 9, 19, 12), datetime(2026, 9, 19, 12),
         datetime(2026, 9, 19, 12), "全期間"),
    ],
)
def test_graph_shows_selected_period(mocker, period, match_at, linked_at, start_date, label):
    mocker.patch.object(execute_history_use_case, "now_jst", return_value=datetime(2026, 12, 28, 12))
    group_repository.create(Group(line_group_id=GROUP_ID))
    user = user_repository.create(User(line_user_id=USER_ID, line_user_name="a"))
    match = match_repository.create(Match(
        line_group_id=GROUP_ID, status=MatchStatus.settled.value,
        sum_scores={USER_ID: 10}, created_at=match_at,
    ))
    user_match_repository.create(UserMatch(user_id=user._id, match_id=match._id, created_at=linked_at))
    history_session_repository.create(
        HistorySession(line_group_id=GROUP_ID, requester_line_id=USER_ID, selected_line_ids=[USER_ID]),
    )
    build = mocker.patch.object(graph_service, "build_history_step_graph")
    mocker.patch.object(graph_service, "save_figure", return_value=("https://example.com/a.png", None))
    request_info_service.req_line_group_id = GROUP_ID
    request_info_service.req_line_user_id = USER_ID
    request_info_service.params = {"p": period}

    ExecuteHistoryUseCase().execute()

    assert len(reply_service.images) == 1
    assert build.call_args.kwargs["start_date"] == start_date
    assert build.call_args.kwargs["period_label"] == label
