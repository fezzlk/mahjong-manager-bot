from copy import deepcopy

import pymongo.errors
import pytest

from application_service import (
    calculate_service,
    reply_service,
    request_info_service,
)
from domain_model.entities.group import Group, GroupMode
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.match import Match
from domain_model.entities.user import User, UserMode
from domain_model.entities.user_hanchan import UserHanchanResult
from domain_model.entities.user_match import UserMatch
from domain_service import hanchan_service, match_service
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_match_repository,
    user_repository,
)
from use_cases.group_line.submit_hanchan_use_case import (
    SubmitHanchanUseCase,
    _find_points_problem,
)

dummy_users = [
    User(
        line_user_name="test_user1",
        line_user_id="U0123456789abcdefghijklmnopqrstu1",
        mode=UserMode.wait.value,
        jantama_name="jantama_user1",
        _id=1,
    ),
    User(
        line_user_name="test_user2",
        line_user_id="U0123456789abcdefghijklmnopqrstu2",
        mode=UserMode.wait.value,
        jantama_name="jantama_user2",
        _id=2,
    ),
    User(
        line_user_name="test_user3",
        line_user_id="U0123456789abcdefghijklmnopqrstu3",
        mode=UserMode.wait.value,
        jantama_name="jantama_user3",
        _id=3,
    ),
    User(
        line_user_name="test_user4",
        line_user_id="U0123456789abcdefghijklmnopqrstu4",
        mode=UserMode.wait.value,
        jantama_name="jantama_user4",
        _id=4,
    ),
    User(
        line_user_name="test_user5",
        line_user_id="U0123456789abcdefghijklmnopqrstu5",
        mode=UserMode.wait.value,
        jantama_name="jantama_user5",
        _id=5,
    ),
]

dummy_group = Group(
    line_group_id="G0123456789abcdefghijklmnopqrstu1",
    mode=GroupMode.input.value,
    current_input_match_id=1,
    _id=1,
)

dummy_match = Match(
    line_group_id=dummy_group.line_group_id,
    _id=1,
)

dummy_archived_hanchan = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 40000,
        dummy_users[1].line_user_id: 30000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[3].line_user_id: 10000,
    },
    converted_scores={
        dummy_users[0].line_user_id: 50,
        dummy_users[1].line_user_id: 10,
        dummy_users[2].line_user_id: -20,
        dummy_users[3].line_user_id: -40,
    },
    match_id=1,
)

dummy_disabled_hanchan = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 40000,
        dummy_users[1].line_user_id: 30000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[3].line_user_id: 10000,
    },
    converted_scores={
        dummy_users[0].line_user_id: 50,
        dummy_users[1].line_user_id: 10,
        dummy_users[2].line_user_id: -20,
        dummy_users[3].line_user_id: -40,
    },
    match_id=1,
    is_deleted=True,
)

dummy_active_hanchan = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 40010,
        dummy_users[1].line_user_id: 30000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[3].line_user_id: 10000,
    },
    converted_scores={},
    match_id=1,
    _id=1,
)

dummy_active_hanchan_with_other_user = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 40000,
        dummy_users[1].line_user_id: 30000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[4].line_user_id: 10000,
    },
    converted_scores={},
    match_id=1,
)

dummy_active_hanchan_has_5_points = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 40000,
        dummy_users[1].line_user_id: 30000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[3].line_user_id: 10000,
        dummy_users[4].line_user_id: 0,
    },
    converted_scores={},
    match_id=1,
)

dummy_active_hanchan_has_invalid_sum_point = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 50000,
        dummy_users[1].line_user_id: 30000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[3].line_user_id: 10000,
    },
    converted_scores={},
    match_id=1,
)

dummy_active_hanchan_has_tai = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 35000,
        dummy_users[1].line_user_id: 35000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[3].line_user_id: 10000,
    },
    converted_scores={},
    match_id=1,
)

dummy_active_hanchan_has_minus_point = Hanchan(
    line_group_id=dummy_group.line_group_id,
    raw_scores={
        dummy_users[0].line_user_id: 60000,
        dummy_users[1].line_user_id: 30000,
        dummy_users[2].line_user_id: 20000,
        dummy_users[3].line_user_id: -10000,
    },
    converted_scores={},
    match_id=1,
)


def test_success_uses_match_settings_snapshot_over_group_settings():
    """スコア計算はMatch自身が持つsettingsスナップショットのranking_prizeを使い、
    グループの現在の設定は使わない(FEZ-66 Phase D)。異なる設定の対戦が同時に
    進行していても、それぞれ自分自身の設定で正しく計算されることを保証する。
    """
    from domain_model.entities.group_setting import EmbeddedGroupSettings

    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    # グループの「現在の」順位点はデフォルト[20,10,-10,-20]だが、
    # 対戦自身の順位点は[30,10,-10,-30]
    match = Match(
        line_group_id=dummy_group.line_group_id,
        settings=EmbeddedGroupSettings(ranking_prize_4=[30, 10, -10, -30]),
        _id=1,
    )
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan)
    match.active_hanchan_id = dummy_active_hanchan._id
    match_repository.create(match)

    # Act
    use_case.execute()

    # Assert: 対戦自身のranking_prize[30,10,-10,-30]で計算されている
    # (グループの現在の設定[20,10,-10,-20]なら50/10/-20/-40になるところ)
    hanchan = hanchan_repository.find()[0]
    assert hanchan.converted_scores[dummy_users[0].line_user_id] == 60
    assert hanchan.converted_scores[dummy_users[1].line_user_id] == 10
    assert hanchan.converted_scores[dummy_users[2].line_user_id] == -20
    assert hanchan.converted_scores[dummy_users[3].line_user_id] == -50

    reply_service.reset()


def test_success_three_players():
    """3人麻雀設定(num_of_players=3)のグループでは、3人分の点数が揃った
    時点で半荘が確定し、3人麻雀用の開始点(35000)・順位点で計算されること。
    """
    from domain_model.entities.group_setting import EmbeddedGroupSettings

    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    match = Match(
        line_group_id=dummy_group.line_group_id,
        settings=EmbeddedGroupSettings(num_of_players=3),
        _id=1,
    )
    for dummy_user in dummy_users[:3]:
        user_repository.create(dummy_user)
    three_player_hanchan = Hanchan(
        line_group_id=dummy_group.line_group_id,
        raw_scores={
            dummy_users[0].line_user_id: 40000,
            dummy_users[1].line_user_id: 35000,
            dummy_users[2].line_user_id: 30000,
        },
        converted_scores={},
        match_id=1,
        _id=1,
    )
    hanchan_repository.create(three_player_hanchan)
    match.active_hanchan_id = three_player_hanchan._id
    match_repository.create(match)

    # Act
    use_case.execute()

    # Assert: 3人麻雀用の順位点[30,0,-30]・返し点40000で計算されている
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 3
    assert hanchan.converted_scores[dummy_users[0].line_user_id] == 45
    assert hanchan.converted_scores[dummy_users[1].line_user_id] == -5
    assert hanchan.converted_scores[dummy_users[2].line_user_id] == -40

    reply_service.reset()


def test_success():
    # 目的: test_success の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: hanchan.converted_scores[k] が v である / hanchan.status が 2 である / um の件数が 4 件 / reply_service.texts の件数が 3 件 / reply_service.buttons の件数が 1 件 / ( / groups[0].mode が GroupMode.wait.value である / matches[0].active_hanchan_id is None / matches[0].sum_scores の件数が 4 件 / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu1"] が 50 である / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu2"] が 10 である / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu3"] が -20 である / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu4"] が -40 である / uhs[i].line_user_id が expected_uhs[i].line_user_id である / uhs[i].hanchan_id が expected_uhs[i].hanchan_id である / uhs[i].point が expected_uhs[i].point である / uhs[i].rank が expected_uhs[i].rank である / uhs[i].yakuman_count が expected_uhs[i].yakuman_count である
    # reply_service: buttons, texts
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_active_hanchan); match_repository.create(dummy_match); hanchan = hanchan_repository.find()[0]; um = user_match_repository.find(; groups = group_repository.find({"line_group_id": dummy_group.line_group_id}); matches = match_repository.find({"_id": 1}); uhs = user_hanchan_repository.find(sort=[("rank", ASCENDING)])
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan)
    dummy_match.active_hanchan_id = dummy_active_hanchan._id
    match_repository.create(dummy_match)

    # Act
    use_case.execute()

    # Assert
    expected_c_scores = {
        dummy_users[0].line_user_id: 50,
        dummy_users[1].line_user_id: 10,
        dummy_users[2].line_user_id: -20,
        dummy_users[3].line_user_id: -40,
    }
    hanchan = hanchan_repository.find()[0]
    for k, v in expected_c_scores.items():
        assert hanchan.converted_scores[k] == v
    assert not hanchan.is_deleted
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 4
    assert len(reply_service.texts) == 3
    assert len(reply_service.buttons) == 1
    assert (
        reply_service.texts[1].text
        == "test_user1: +50 (+50)\ntest_user2: +10 (+10)\ntest_user3: -20 (-20)\ntest_user4: -40 (-40)"
    )
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.wait.value
    matches = match_repository.find({"_id": 1})
    assert matches[0].active_hanchan_id is None
    assert len(matches[0].sum_scores) == 4
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu1"] == 50
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu2"] == 10
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu3"] == -20
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu4"] == -40

    expected_results = [
        UserHanchanResult(line_user_id="U0123456789abcdefghijklmnopqrstu1", point=40010, rank=1),
        UserHanchanResult(line_user_id="U0123456789abcdefghijklmnopqrstu2", point=30000, rank=2),
        UserHanchanResult(line_user_id="U0123456789abcdefghijklmnopqrstu3", point=20000, rank=3),
        UserHanchanResult(line_user_id="U0123456789abcdefghijklmnopqrstu4", point=10000, rank=4),
    ]
    active = hanchan_repository.find({"_id": dummy_active_hanchan._id})[0]
    results = sorted(active.results, key=lambda r: r.rank)
    for result, expected in zip(results, expected_results):
        assert result.line_user_id == expected.line_user_id
        assert result.point == expected.point
        assert result.rank == expected.rank
        assert result.yakuman_count == expected.yakuman_count

    reply_service.reset()


def test_success_assert_sum_point_in_match():
    # 目的: test_success_assert_sum_point_in_match の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: ( / matches[0].active_hanchan_id is None / matches[0].sum_scores の件数が 5 件 / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu1"] が 100 である / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu2"] が 20 である / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu3"] が -40 である / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu4"] が -40 である / matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu5"] が -40 である
    # reply_service: なし
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_archived_hanchan); hanchan_repository.create(dummy_disabled_hanchan); hanchan_repository.create(dummy_active_hanchan_with_other_user); match_repository.create(dm); hanchan_repository.find(); matches = match_repository.find({"_id": 1})
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    dm = deepcopy(dummy_match)
    hanchan_repository.create(dummy_archived_hanchan)
    hanchan_repository.create(dummy_disabled_hanchan)
    hanchan_repository.create(dummy_active_hanchan_with_other_user)
    dm.active_hanchan_id = dummy_active_hanchan_with_other_user._id
    match_repository.create(dm)

    # Act
    use_case.execute()

    # Assert
    hanchan_repository.find()
    assert (
        reply_service.texts[1].text
        == "test_user1: +50 (+100)\ntest_user2: +10 (+20)\ntest_user3: -20 (-40)\ntest_user5: -40 (-40)"
    )
    matches = match_repository.find({"_id": 1})
    assert matches[0].active_hanchan_id is None
    assert len(matches[0].sum_scores) == 5
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu1"] == 100
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu2"] == 20
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu3"] == -40
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu4"] == -40
    assert matches[0].sum_scores["U0123456789abcdefghijklmnopqrstu5"] == -40

    reply_service.reset()


def test_success_update_user_matches():
    # 目的: test_success_update_user_matches の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: um の件数が 5 件
    # reply_service: なし
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_archived_hanchan); hanchan_repository.create(dummy_active_hanchan_with_other_user); match_repository.create(dummy_match); user_match_repository.create(um); um = user_match_repository.find(
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_archived_hanchan)
    hanchan_repository.create(dummy_active_hanchan_with_other_user)
    dummy_match.active_hanchan_id = dummy_active_hanchan_with_other_user._id
    match_repository.create(dummy_match)
    for user_id in [1, 2, 3, 4]:
        um = UserMatch(user_id, dummy_match._id)
        user_match_repository.create(um)

    # Act
    use_case.execute()

    # Assert
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4, 5]}},
    )
    assert len(um) == 5

    reply_service.reset()


def test_success_not_active_hanchan(mocker):
    # 目的: test_success_not_active_hanchan の挙動を検証する。
    # 入力: mocker
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: mock.call_count が 0 である / um の件数が 0 件 / reply_service.texts の件数が 1 件 / reply_service.texts[0].text が "計算対象の半荘が見つかりません。" である / groups[0].mode が GroupMode.input.value である
    # reply_service: texts
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_archived_hanchan); hanchan_repository.create(dummy_disabled_hanchan); match_repository.create(dummy_match); um = user_match_repository.find(; groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_archived_hanchan)
    hanchan_repository.create(dummy_disabled_hanchan)
    match_repository.create(dummy_match)

    mock = mocker.patch.object(
        calculate_service,
        "run",
        return_value=None,
    )

    # Act
    use_case.execute()

    # Assert
    assert mock.call_count == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    assert len(reply_service.texts) == 1
    assert reply_service.texts[0].text == "計算対象の半荘が見つかりません。"
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.input.value

    reply_service.reset()


def test_success_does_not_have_4_points():
    # 目的: test_success_does_not_have_4_points の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: hanchan.converted_scores の件数が 0 件 / um の件数が 0 件 / reply_service.texts の件数が 1 件 / ( / groups[0].mode が GroupMode.input.value である / matches[0].active_hanchan_id が dummy_active_hanchan_has_5_points._id である
    # reply_service: texts
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_active_hanchan_has_5_points); match_repository.create(dummy_match); hanchan = hanchan_repository.find()[0]; um = user_match_repository.find(; groups = group_repository.find({"line_group_id": dummy_group.line_group_id}); matches = match_repository.find({"_id": 1})
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan_has_5_points)
    dummy_match.active_hanchan_id = dummy_active_hanchan_has_5_points._id
    match_repository.create(dummy_match)

    # Act
    use_case.execute()

    # Assert
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    assert len(reply_service.texts) == 1
    assert (
        reply_service.texts[0].text
        == "4人分の点数を入力してください。点数を取り消したい場合は @[ユーザー名] と送ってください。"
    )
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.input.value
    matches = match_repository.find({"_id": 1})
    assert matches[0].active_hanchan_id == dummy_active_hanchan_has_5_points._id

    reply_service.reset()


def test_success_does_invalid_sum_point():
    # 目的: test_success_does_invalid_sum_point の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: hanchan.converted_scores の件数が 0 件 / um の件数が 0 件 / reply_service.texts の件数が 1 件 / ( / groups[0].mode が GroupMode.input.value である / (
    # reply_service: texts
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_active_hanchan_has_invalid_sum_point); match_repository.create(dummy_match); hanchan = hanchan_repository.find()[0]; um = user_match_repository.find(; groups = group_repository.find({"line_group_id": dummy_group.line_group_id}); matches = match_repository.find({"_id": 1})
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan_has_invalid_sum_point)
    dummy_match.active_hanchan_id = dummy_active_hanchan_has_invalid_sum_point._id
    match_repository.create(dummy_match)

    # Act
    use_case.execute()

    # Assert
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    assert len(reply_service.texts) == 1
    assert (
        reply_service.texts[0].text
        == "点数の合計が110000点です。合計100000点+αになるように修正してください。"
    )
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.input.value
    matches = match_repository.find({"_id": 1})
    assert (
        matches[0].active_hanchan_id == dummy_active_hanchan_has_invalid_sum_point._id
    )

    reply_service.reset()


def test_success_has_tai():
    # 目的: test_success_has_tai の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: hanchan.converted_scores の件数が 0 件 / um の件数が 0 件 / reply_service.texts の件数が 1 件 / ( / groups[0].mode が GroupMode.input.value である / matches[0].active_hanchan_id が dummy_active_hanchan_has_tai._id である
    # reply_service: texts
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_active_hanchan_has_tai); match_repository.create(dummy_match); hanchan = hanchan_repository.find()[0]; um = user_match_repository.find(; groups = group_repository.find({"line_group_id": dummy_group.line_group_id}); matches = match_repository.find({"_id": 1})
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan_has_tai)
    dummy_match.active_hanchan_id = dummy_active_hanchan_has_tai._id
    match_repository.create(dummy_match)

    # Act
    use_case.execute()

    # Assert
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    assert len(reply_service.texts) == 1
    assert (
        reply_service.texts[0].text
        == "同点のユーザーがいます。上家が1点でも高くなるよう修正してください。"
    )
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.input.value
    matches = match_repository.find({"_id": 1})
    assert matches[0].active_hanchan_id == dummy_active_hanchan_has_tai._id

    reply_service.reset()


def test_success_reply_tobi_menu():
    # 目的: test_success_reply_tobi_menu の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: reply_service.buttons の件数が 1 件 / hanchan.converted_scores の件数が 0 件 / um の件数が 0 件 / groups[0].mode が GroupMode.input.value である / matches[0].active_hanchan_id が dummy_active_hanchan_has_minus_point._id である
    # reply_service: buttons
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_active_hanchan_has_minus_point); match_repository.create(dummy_match); hanchan = hanchan_repository.find()[0]; um = user_match_repository.find(; groups = group_repository.find({"line_group_id": dummy_group.line_group_id}); matches = match_repository.find({"_id": 1})
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan_has_minus_point)
    dummy_match.active_hanchan_id = dummy_active_hanchan_has_minus_point._id
    match_repository.create(dummy_match)

    # Act
    use_case.execute()

    # Assert
    assert len(reply_service.buttons) == 1
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.input.value
    matches = match_repository.find({"_id": 1})
    assert matches[0].active_hanchan_id == dummy_active_hanchan_has_minus_point._id

    reply_service.reset()


def test_fail_no_active_match():
    # 目的: test_fail_no_active_match の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: hanchan.converted_scores の件数が 0 件 / um の件数が 0 件 / reply_service.texts の件数が 1 件 / reply_service.texts[0].text が "計算対象の試合が見つかりません。" である / groups[0].mode が GroupMode.input.value である
    # reply_service: texts
    # DB操作: group_repository.create(dummy_group); user_repository.create(dummy_user); hanchan_repository.create(dummy_active_hanchan); match_repository.create(dummy_match); hanchan = hanchan_repository.find()[0]; um = user_match_repository.find(; groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    dummy_group.current_input_match_id = None
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan)
    match_repository.create(dummy_match)

    # Act
    use_case.execute()

    # Assert
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    assert len(reply_service.texts) == 1
    assert reply_service.texts[0].text == "計算対象の試合が見つかりません。"
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.input.value

    reply_service.reset()


def test_success_aborts_when_already_claimed_by_concurrent_request(mocker):
    """4人分の得点がほぼ同時に揃い、複数リクエストが並行して確定処理に到達した場合、
    所有権(active_hanchan_idのクリア)を得られなかった側は精算・メッセージ送信を
    一切行わずに中断することを確認する(FEZ-49)
    """
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    dummy_group.current_input_match_id = dummy_match._id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan)
    dummy_match.active_hanchan_id = dummy_active_hanchan._id
    match_repository.create(dummy_match)

    mocker.patch.object(match_service, "try_clear_active_hanchan", return_value=False)

    # Act
    use_case.execute()

    # Assert
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    assert len(reply_service.texts) == 0
    assert len(reply_service.buttons) == 0
    matches = match_repository.find({"_id": 1})
    assert matches[0].active_hanchan_id == dummy_active_hanchan._id
    groups = group_repository.find({"line_group_id": dummy_group.line_group_id})
    assert groups[0].mode == GroupMode.input.value

    reply_service.reset()


def test_success_restores_active_hanchan_on_db_error(mocker):
    """精算処理中にDBエラーが発生した場合、所有権クレームで消したactive_hanchan_idを
    復元し、その半荘を再試行可能な状態に戻すことを確認する(FEZ-49、Codex review指摘)
    """
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    dummy_group.current_input_match_id = dummy_match._id
    group_repository.create(dummy_group)
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan)
    dummy_match.active_hanchan_id = dummy_active_hanchan._id
    match_repository.create(dummy_match)

    mocker.patch.object(
        hanchan_service,
        "update_converted_scores",
        side_effect=pymongo.errors.PyMongoError("boom"),
    )
    mock_push = mocker.patch.object(reply_service, "push_a_message")

    # Act
    use_case.execute()

    # Assert
    matches = match_repository.find({"_id": 1})
    assert matches[0].active_hanchan_id == dummy_active_hanchan._id
    assert mock_push.call_count == 1
    assert len(reply_service.texts) == 1
    assert (
        reply_service.texts[0].text
        == "半荘結果の保存中にエラーが発生しました。管理者に連絡してください。"
    )

    reply_service.reset()


def test_fail_no_group():
    # 目的: test_fail_no_group の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: hanchan.converted_scores の件数が 0 件 / um の件数が 0 件 / reply_service.texts の件数が 1 件 / (
    # reply_service: texts
    # DB操作: user_repository.create(dummy_user); hanchan_repository.create(dummy_active_hanchan); match_repository.create(dummy_match); hanchan = hanchan_repository.find()[0]; um = user_match_repository.find(
    # Arrange
    use_case = SubmitHanchanUseCase()
    request_info_service.req_line_group_id = dummy_group.line_group_id
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan_repository.create(dummy_active_hanchan)
    match_repository.create(dummy_match)

    # Act
    use_case.execute()

    # Assert
    hanchan = hanchan_repository.find()[0]
    assert len(hanchan.converted_scores) == 0
    um = user_match_repository.find(
        {"user_id": {"$in": [1, 2, 3, 4]}},
    )
    assert len(um) == 0
    assert len(reply_service.texts) == 1
    assert (
        reply_service.texts[0].text
        == "グループが登録されていません。招待し直してください。"
    )

    reply_service.reset()


TARGET_CHANGED_MESSAGE = (
    "入力対象が変わったため自動確定を中止しました。登録先の半荘を確認してください。"
)


def _arrange_tobi_menu_shown():
    """飛びが発生し、飛び賞メニューを出した直後の状態を作る(FEZ-225)"""
    from domain_model.entities.group_setting import EmbeddedGroupSettings

    request_info_service.req_line_group_id = dummy_group.line_group_id
    group_repository.create(deepcopy(dummy_group))
    for dummy_user in dummy_users:
        user_repository.create(dummy_user)
    hanchan = deepcopy(dummy_active_hanchan_has_minus_point)
    hanchan_repository.create(hanchan)
    match = Match(
        line_group_id=dummy_group.line_group_id,
        active_hanchan_id=hanchan._id,
        settings=EmbeddedGroupSettings(tobi_prize=10),
        _id=1,
    )
    match_repository.create(match)
    return match, hanchan


def _assert_not_settled(hanchan):
    assert reply_service.texts[0].text == TARGET_CHANGED_MESSAGE
    assert len(hanchan_repository.find({"_id": hanchan._id})[0].converted_scores) == 0
    assert match_repository.find({"_id": 1})[0].active_hanchan_id == hanchan._id


def test_select_tobi_success():
    """ボタンを出した半荘のまま受取人を押すと、飛び賞込みで確定し合計がゼロになる"""
    # Arrange
    match, hanchan = _arrange_tobi_menu_shown()
    request_info_service.params = {"m": str(match._id), "h": str(hanchan._id)}
    request_info_service.body = dummy_users[0].line_user_id

    # Act
    SubmitHanchanUseCase().select_tobi()

    # Assert
    settled = hanchan_repository.find({"_id": hanchan._id})[0]
    assert sum(settled.converted_scores.values()) == 0
    assert settled.converted_scores[dummy_users[3].line_user_id] == -70
    assert match_repository.find({"_id": 1})[0].active_hanchan_id is None


def test_select_tobi_success_nobody_tobashita():
    """「誰も飛ばしていません」(受取人なし)は飛び賞なしで確定する"""
    # Arrange
    match, hanchan = _arrange_tobi_menu_shown()
    request_info_service.params = {"m": str(match._id), "h": str(hanchan._id)}
    request_info_service.body = ""

    # Act
    SubmitHanchanUseCase().select_tobi()

    # Assert
    settled = hanchan_repository.find({"_id": hanchan._id})[0]
    assert sum(settled.converted_scores.values()) == 0
    assert settled.converted_scores[dummy_users[3].line_user_id] == -60
    assert match_repository.find({"_id": 1})[0].active_hanchan_id is None


def test_select_tobi_rejects_button_of_other_hanchan():
    """別の半荘で出た古いボタンを押しても確定しない"""
    # Arrange
    match, hanchan = _arrange_tobi_menu_shown()
    request_info_service.params = {"m": str(match._id), "h": "644c838186bbd9e20a91b785"}
    request_info_service.body = dummy_users[0].line_user_id

    # Act
    SubmitHanchanUseCase().select_tobi()

    # Assert
    _assert_not_settled(hanchan)


def test_select_tobi_rejects_legacy_button_without_ids():
    """半荘IDを持たない旧形式のボタン(`_tobi <player_id>`)は検証できないため確定しない"""
    # Arrange
    _, hanchan = _arrange_tobi_menu_shown()
    request_info_service.body = dummy_users[0].line_user_id

    # Act
    SubmitHanchanUseCase().select_tobi()

    # Assert
    _assert_not_settled(hanchan)


def test_select_tobi_rejects_receiver_not_in_plus_players():
    """受取人が今の半荘のプラスの参加者でない(メニュー表示後に点数が訂正された等)場合は確定しない"""
    # Arrange
    match, hanchan = _arrange_tobi_menu_shown()
    request_info_service.params = {"m": str(match._id), "h": str(hanchan._id)}
    request_info_service.body = dummy_users[4].line_user_id

    # Act
    SubmitHanchanUseCase().select_tobi()

    # Assert
    _assert_not_settled(hanchan)


@pytest.mark.parametrize(("values", "problem"), [
    ([], "4人分の点数を"),
    ([50000, 30000, 20000], "4人分の点数を"),
    ([40000, 30000, 20000, 10000, 0], "4人分の点数を"),
    ([40000, 30000, 20000, 9999], "点数の合計が99999点です。合計100000点"),
    ([40000, 30000, 20000, 10100], "点数の合計が100100点です。合計100000点"),
    ([25000, 25000, 25000, 25000], "同点"),
    ([40000, 30000, 20000, 10000], None),
    ([40000, 30000, 20000, 10099], None),
    ([90000, 30000, 0, -20000], None),
])
def test_find_points_problem(values, problem):
    points = {f"U{i}": value for i, value in enumerate(values)}
    actual = _find_points_problem(points, num_of_players=4, starting_points=25000)
    if problem is None:
        assert actual is None
    else:
        assert problem in actual
