"""選んだ期間に対戦がない人が混ざっていても、ほかの人のグラフを返すことのテスト。"""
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
from use_cases.group_line.execute_history_use_case import ExecuteHistoryUseCase

GROUP_ID = "G1"


@pytest.fixture
def execute(mocker):
    """太郎・花子・次郎を選び、scores にいる人だけが参加した対戦で全期間のグラフを頼む。"""
    build = mocker.spy(graph_service, "build_history_step_graph")
    mocker.patch.object(graph_service, "save_figure", return_value=("https://example.com/a.png", None))

    def _execute(scores):
        group_repository.create(Group(line_group_id=GROUP_ID))
        users = [
            user_repository.create(User(line_user_id=i, line_user_name=n))
            for i, n in (("U1", "太郎"), ("U2", "花子"), ("U3", "次郎"))
        ]
        match = match_repository.create(Match(
            line_group_id=GROUP_ID, status=MatchStatus.settled.value, sum_scores=scores,
        ))
        user_match_repository.create(UserMatch(user_id=users[0]._id, match_id=match._id))
        history_session_repository.create(HistorySession(
            line_group_id=GROUP_ID, requester_line_id="U1", selected_line_ids=["U1", "U2", "U3"],
        ))
        request_info_service.req_line_group_id = GROUP_ID
        request_info_service.req_line_user_id = "U1"
        request_info_service.params = {"p": "all"}
        ExecuteHistoryUseCase().execute()
        return build, [t.text for t in reply_service.texts]

    return _execute


def test_members_without_matches_are_left_out_and_named(execute):
    build, texts = execute({"U1": 10, "U2": -10})
    assert set(build.call_args.kwargs["histories"]) == {"U1", "U2"}
    assert texts == ["この期間に対戦がないため、グラフに出していません: 次郎"]
    assert len(reply_service.images) == 1


def test_name_is_still_shown_when_only_one_member_is_left(execute):
    build, texts = execute({"U1": 10})
    assert build.call_args.kwargs["line_id_name_dict"]["U1"] == "太郎"
    assert texts == ["この期間に対戦がないため、グラフに出していません: 花子、次郎"]
    assert len(reply_service.images) == 1


def test_no_graph_when_nobody_has_scores(execute):
    build, texts = execute({})
    build.assert_not_called()
    assert texts == ["対局履歴がありません。"]
    assert reply_service.images == []
