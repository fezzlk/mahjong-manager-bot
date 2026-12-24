"""複数対戦対応のあとに残っていた、誤った精算・消せない対戦・統合漏れを防ぐ。"""

import pytest

from application_service import message_service, reply_service, request_info_service
from domain_model.entities.group import Group, GroupMode
from domain_model.entities.group_setting import EmbeddedGroupSettings
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.history_session import HistorySession
from domain_model.entities.match import Match, MatchStatus
from domain_model.entities.user import User
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_match import UserMatch
from line_models.event import Event
from repositories import (
    group_repository,
    hanchan_repository,
    history_session_repository,
    match_repository,
    user_group_repository,
    user_match_repository,
    user_repository,
)
from use_cases.group_line.drop_hanchan_by_index_use_case import (
    DropHanchanByIndexUseCase,
)
from use_cases.group_line.execute_history_use_case import ExecuteHistoryUseCase
from use_cases.group_line.exit_use_case import ExitUseCase
from use_cases.group_line.finish_input_chip_use_case import FinishInputChipUseCase
from use_cases.group_line.finish_match_use_case import FinishMatchUseCase
from use_cases.group_line.migrate_group_use_case import MigrateGroupUseCase
from use_cases.group_line.new_match_use_case import NewMatchUseCase
from use_cases.group_line.reply_ranking_table_use_case import ReplyRankingTableUseCase
from use_cases.group_line.select_history_target_use_case import (
    SelectHistoryTargetUseCase,
)
from use_cases.group_line.start_input_use_case import StartInputUseCase

GROUP_ID = "G0123456789abcdefghijklmnopqrstu1"
OLD_GROUP_ID = "G0123456789abcdefghijklmnopqrstu2"
USER_ID = "U0123456789abcdefghijklmnopqrstu1"
OLD_USER_ID = "U0123456789abcdefghijklmnopqrstu2"
CONVERTED = {"U1": 40, "U2": 10, "U3": -20, "U4": -30}


@pytest.fixture(autouse=True)
def _request(mocker):
    mocker.patch(
        "use_cases.group_line.finish_match_use_case.CreateMatchDetailGraphUseCase.execute",
        return_value=None,
    )
    mocker.patch.object(message_service, "create_show_match_result", return_value="結果")
    request_info_service.set_req_info(
        event=Event(
            type="message", source_type="group", user_id=USER_ID, group_id=GROUP_ID,
            message_type="text", text="_x",
        ),
    )


def _create_match(chip_rate=0, hanchan_count=2, **kwargs):
    match = match_repository.create(
        Match(
            line_group_id=GROUP_ID,
            settings=EmbeddedGroupSettings(rate=1, chip_rate=chip_rate),
            sum_scores={u: s * hanchan_count for u, s in CONVERTED.items()},
            **kwargs,
        ),
    )
    hanchans = [
        hanchan_repository.create(
            Hanchan(
                line_group_id=GROUP_ID,
                match_id=match._id,
                raw_scores={"U1": 40000, "U2": 30000, "U3": 20000, "U4": 10000},
                converted_scores=dict(CONVERTED),
            ),
        )
        for _ in range(hanchan_count)
    ]
    return match, hanchans


def _group():
    return group_repository.find({"line_group_id": GROUP_ID})[0]


def _match(match):
    return match_repository.find({"_id": match._id})[0]


@pytest.mark.parametrize("by_button", [True, False])
def test_dropped_hanchan_is_excluded_from_settlement(by_button):
    match, hanchans = _create_match()
    group_repository.create(Group(line_group_id=GROUP_ID, current_input_match_id=match._id))

    if by_button:
        request_info_service.params = {"to": str(hanchans[0]._id)}
        DropHanchanByIndexUseCase().select()
    else:
        DropHanchanByIndexUseCase().execute("1")
    FinishMatchUseCase().execute()

    settled = _match(match)
    assert settled.status == MatchStatus.settled.value
    assert settled.sum_prices == {u: s * 10 for u, s in CONVERTED.items()}


def test_exit_removes_match_without_any_hanchan():
    group_repository.create(Group(line_group_id=GROUP_ID))
    NewMatchUseCase().confirm()

    ExitUseCase().execute()

    assert not MigrateGroupUseCase._has_open_match(GROUP_ID)
    assert _group().current_input_match_id is None
    assert _group().mode == GroupMode.wait.value


def test_exit_keeps_match_whose_hanchan_is_being_confirmed():
    """確定処理中(得点の計算前)の半荘がある対戦は消さない。"""
    match = match_repository.create(Match(line_group_id=GROUP_ID))
    hanchan_repository.create(
        Hanchan(line_group_id=GROUP_ID, match_id=match._id, raw_scores={"U1": 25000}),
    )
    group_repository.create(
        Group(line_group_id=GROUP_ID, mode=GroupMode.input.value, current_input_match_id=match._id),
    )

    ExitUseCase().execute()

    assert _match(match).status == MatchStatus.open.value


def test_exit_does_not_remove_settled_match():
    match = match_repository.create(Match(line_group_id=GROUP_ID, status=MatchStatus.settled.value))
    group_repository.create(Group(line_group_id=GROUP_ID, current_input_match_id=match._id))

    ExitUseCase().execute()

    assert len(match_repository.find({"_id": match._id})) == 1


@pytest.mark.parametrize("action", ["execute", "confirm", "input_select"])
def test_chip_input_is_not_interrupted_by_another_match(action):
    match, _ = _create_match(chip_rate=1)
    other, _ = _create_match()
    group_repository.create(
        Group(line_group_id=GROUP_ID, mode=GroupMode.chip_input.value, current_input_match_id=match._id),
    )

    if action == "input_select":
        request_info_service.params = {"to": str(other._id)}
        StartInputUseCase().select()
    else:
        getattr(NewMatchUseCase(), action)()

    assert _group().mode == GroupMode.chip_input.value
    assert _group().current_input_match_id == match._id
    assert len(match_repository.find()) == 2
    message = reply_service.texts[0]
    assert "チップの入力中です" in message.text
    assert message.quick_reply.items[0].action.data == "_exit"


@pytest.mark.parametrize("mode", [GroupMode.input.value, GroupMode.wait.value, GroupMode.sim.value])
def test_old_chip_button_does_not_settle_outside_chip_input(mode):
    match, _ = _create_match(chip_rate=1)
    group_repository.create(
        Group(line_group_id=GROUP_ID, mode=mode, current_input_match_id=match._id),
    )

    FinishInputChipUseCase().execute()

    assert _match(match).status == MatchStatus.open.value
    assert _group().mode == mode
    assert "チップ入力中ではありません" in reply_service.texts[0].text


def test_chip_button_settles_only_its_own_match():
    match, _ = _create_match(chip_rate=1)
    other, _ = _create_match(chip_rate=1)
    group_repository.create(Group(line_group_id=GROUP_ID, current_input_match_id=match._id))
    request_info_service.params = {"to": str(match._id)}
    FinishMatchUseCase().select()
    assert reply_service.buttons[0].template.actions[0].data == f"_chip_ok?m={match._id}"

    request_info_service.params = {"m": str(other._id)}
    FinishInputChipUseCase().execute()
    assert _match(match).status == MatchStatus.open.value

    request_info_service.params = {"m": str(match._id)}
    FinishInputChipUseCase().execute()
    assert _match(match).status == MatchStatus.settled.value
    assert _match(other).status == MatchStatus.open.value


def _create_merged_groups():
    """旧グループにだけ参加した人を含む、統合済みの2グループを作る。"""
    group_repository.create(Group(line_group_id=GROUP_ID))
    group_repository.create(Group(line_group_id=OLD_GROUP_ID, merged_into=GROUP_ID))
    for user_id, group_id, score in ((USER_ID, GROUP_ID, 10), (OLD_USER_ID, OLD_GROUP_ID, 20)):
        user = user_repository.create(User(line_user_id=user_id, line_user_name=user_id[-2:]))
        user_group_repository.create(UserGroup(line_user_id=user_id, line_group_id=group_id))
        match = match_repository.create(
            Match(line_group_id=group_id, status=MatchStatus.settled.value, sum_scores={user_id: score}),
        )
        user_match_repository.create(UserMatch(user_id=user._id, match_id=match._id))


def test_ranking_includes_merged_group():
    _create_merged_groups()
    use_case = ReplyRankingTableUseCase()

    user_ids, line_user_ids = use_case._resolve_users()
    matches, hanchans, user_hanchans = use_case._fetch_data(user_ids, line_user_ids, None, None)
    stats = use_case._aggregate_stats(matches, hanchans, user_hanchans, line_user_ids)

    assert stats.sorted_total_dict == [(OLD_USER_ID, 20), (USER_ID, 10)]


def test_history_includes_merged_group(mocker):
    _create_merged_groups()
    request_info_service.params = {"t": "all"}
    SelectHistoryTargetUseCase().execute()
    session = history_session_repository.find_active_by_group_id(GROUP_ID)
    assert set(session.selected_line_ids) == {USER_ID, OLD_USER_ID}

    build = mocker.patch(
        "use_cases.group_line.execute_history_use_case.graph_service.build_history_step_graph",
    )
    mocker.patch(
        "use_cases.group_line.execute_history_use_case.graph_service.save_figure",
        return_value=("https://example.com/a.png", None),
    )
    request_info_service.params = {"p": "all"}
    ExecuteHistoryUseCase().execute()

    histories = build.call_args.kwargs["histories"]
    assert {u: list(h.values()) for u, h in histories.items()} == {USER_ID: [10], OLD_USER_ID: [20]}


def test_history_member_carousel_fits_line_limit():
    """LINEのカルーセルは12枚まで。最後の1枚は確定ボタンに使う。"""
    members = [User(line_user_id=f"U{i}", line_user_name=f"user{i}") for i in range(15)]

    reply_service.add_history_user_select_carousel(members, [])

    assert len(reply_service.buttons[0].contents.contents) == 12


def test_history_session_is_kept_per_group():
    """統合元の履歴セッションとは混ざらない。"""
    history_session_repository.create(
        HistorySession(line_group_id=OLD_GROUP_ID, requester_line_id=USER_ID, selected_line_ids=[]),
    )
    assert history_session_repository.find_active_by_group_id(GROUP_ID) is None
