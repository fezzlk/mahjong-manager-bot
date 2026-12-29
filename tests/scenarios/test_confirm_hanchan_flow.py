"""半荘の確定を、LINE での入力から保存・返信まで通しで確かめるテスト。

DB と計算は本物を使う。途中の失敗だけは、対象の1か所を失敗させて再現する。
"""
import pymongo.errors
import pytest
from line_chat import Button

from application_service import reply_service, request_info_service
from domain_model.entities.group import GroupMode
from domain_model.entities.group_setting import EmbeddedGroupSettings
from domain_service import hanchan_service, match_service
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_group_repository,
    user_match_repository,
)
from use_cases.group_line.submit_hanchan_use_case import SubmitHanchanUseCase

DONE = "一半荘お疲れ様でした。結果を表示します。"
SAVE_ERROR = "半荘結果の保存中にエラーが発生しました。管理者に連絡してください。"


@pytest.fixture
def room(line):
    return line.invite("麻雀部"), [line.follow(name) for name in ("東", "南", "西", "北", "中")]


def _start(room, **settings):
    """入力を始め、対戦の設定をテスト用に決める。"""
    talk, users = room
    talk.tap(users[0], "結果を入力")
    (match,) = match_repository.find()
    match_repository.update(
        {"_id": match._id}, {"settings": EmbeddedGroupSettings(**settings)},
    )
    return talk, users


def _enter(talk, users, points):
    for user, point in zip(users, points):
        reply = talk.say(user, str(point))
    return reply


def _state():
    (match,) = match_repository.find()
    (group,) = group_repository.find()
    return match, group


def _assert_still_entering(hanchan_count=1):
    match, group = _state()
    hanchans = hanchan_repository.find()
    assert len(hanchans) == hanchan_count
    assert hanchans[-1].converted_scores == {}
    assert match.active_hanchan_id == hanchans[-1]._id
    assert group.mode == GroupMode.input.value


# --- 確定できる点数か ---
@pytest.mark.parametrize(("last", "confirmed"), [
    (9999, False), (10000, True), (10099, True), (10100, False),
])
def test_total_of_four_players_may_exceed_by_99(room, last, confirmed):
    talk, users = _start(room)
    reply = _enter(talk, users, (40000, 30000, 20000, last))
    if confirmed:
        assert DONE in reply
        assert _state()[0].active_hanchan_id is None
    else:
        assert f"点数の合計が{90000 + last}点です。合計100000点+αになるように修正してください。" in reply
        _assert_still_entering()


@pytest.mark.parametrize(("last", "confirmed"), [
    (19999, False), (20000, True), (20099, True), (20100, False),
])
def test_total_of_three_players_may_exceed_by_99(room, last, confirmed):
    talk, users = _start(room, num_of_players=3)
    expected = EmbeddedGroupSettings(num_of_players=3).starting_points * 3
    reply = _enter(talk, users, (expected - 50000, 30000, last))
    if confirmed:
        assert DONE in reply
        (hanchan,) = hanchan_repository.find()
        assert len(hanchan.converted_scores) == 3
        assert sum(hanchan.converted_scores.values()) == 0
    else:
        assert f"合計{expected}点+αになるように修正してください。" in reply
        _assert_still_entering()


def test_corrected_points_are_confirmed(room):
    """同点・合計違いで止まっても、直せば続けて確定できる。"""
    talk, users = _start(room)
    assert "同点のユーザーがいます。" in _enter(talk, users, (35000, 35000, 20000, 10000))
    _assert_still_entering()
    assert "点数の合計が101000点です。" in talk.say(users[0], "36000")
    _assert_still_entering()
    assert DONE in talk.say(users[1], "34000")
    (hanchan,) = hanchan_repository.find()
    assert hanchan.raw_scores == dict(zip(users, (36000, 34000, 20000, 10000)))


# --- 飛び賞 ---
def test_zero_points_is_not_tobi(room):
    talk, users = _start(room, tobi_prize=10)
    assert DONE in _enter(talk, users, (50000, 30000, 20000, 0))


def test_tobi_menu_lists_only_players_with_plus_points(room):
    talk, users = _start(room, tobi_prize=10)
    _enter(talk, users, (80000, 30000, 0, -10000))
    assert {"東", "南"} <= set(talk.labels)
    assert not {"西", "北"} & set(talk.labels)
    _assert_still_entering()


def test_two_players_below_zero_pay_the_receiver(room):
    talk, users = _start(room, tobi_prize=10)
    _enter(talk, users, (90000, 30000, -5000, -15000))
    assert DONE in talk.tap(users[0], "南")
    (hanchan,) = hanchan_repository.find()
    assert sum(hanchan.converted_scores.values()) == 0
    # 南: 順位点+10 と、2人分の飛び賞+20
    assert hanchan.converted_scores[users[1]] == 30
    # 西: -35-10-10、北: -45-20-10
    assert hanchan.converted_scores[users[2]] == -55
    assert hanchan.converted_scores[users[3]] == -75


def test_old_tobi_button_after_confirmation_changes_nothing(room):
    talk, users = _start(room, tobi_prize=10)
    _enter(talk, users, (60000, 30000, 20000, -10000))
    button = talk.button("東")
    talk.press(users[0], button)
    before = hanchan_repository.find()[0].converted_scores
    assert "入力対象が変わったため自動確定を中止しました。" in talk.press(users[0], button)
    (hanchan,) = hanchan_repository.find()
    assert hanchan.converted_scores == before


# --- 保存される内容 ---
def test_results_are_saved_in_rank_order(room):
    talk, users = _start(room)
    _enter(talk, users, (10000, 40000, 20000, 30000))
    (hanchan,) = hanchan_repository.find()
    assert [(r.rank, r.line_user_id, r.point) for r in hanchan.results] == [
        (1, users[1], 40000), (2, users[3], 30000), (3, users[2], 20000), (4, users[0], 10000),
    ]


def test_total_covers_all_hanchans_when_a_member_is_replaced(room):
    """途中で1人入れ替わっても、累計は全員分になり、参加の記録は重複しない。"""
    talk, users = _start(room)
    _enter(talk, users, (40000, 30000, 20000, 10000))
    match, group = _state()
    assert group.mode == GroupMode.wait.value
    talk.press(users[0], Button({"label": "次へ", "data": f"_input_select?to={match._id}"}))
    second = [users[4], *users[:3]]
    assert DONE in _enter(talk, second, (40000, 30000, 20000, 10000))

    match, _ = _state()
    expected = dict.fromkeys(users, 0)
    for hanchan in hanchan_repository.find():
        for user, score in hanchan.converted_scores.items():
            expected[user] += score
    assert match.sum_scores == expected
    assert sorted(ug.line_user_id for ug in user_group_repository.find()) == sorted(users)
    assert len(user_match_repository.find()) == 5


def test_person_who_is_not_a_friend_is_recorded(line, room):
    talk, users = _start(room)
    guest = line.stranger("白")
    assert DONE in _enter(talk, [*users[:3], guest], (40000, 30000, 20000, 10000))
    assert "白" in talk.text
    assert guest in {ug.line_user_id for ug in user_group_repository.find()}
    assert len(user_match_repository.find()) == 4


# --- 途中で保存に失敗したとき ---
@pytest.mark.parametrize(("target", "method"), [
    (hanchan_service, "update"),
    (user_group_repository, "create"),
    (user_match_repository, "create"),
    (match_service, "update_sum_scores"),
    (hanchan_service, "set_results"),
])
def test_retry_after_failed_save_gives_the_same_result(room, monkeypatch, target, method):
    """どの保存で失敗しても入力中に戻り、やり直すと重複なく確定する。"""
    talk, users = _start(room)
    _enter(talk, users, (40000, 30000, 20000))
    (hanchan,) = hanchan_repository.find()
    hanchan_service.add_or_drop_raw_score(hanchan._id, users[3], 10000)
    request_info_service.req_line_group_id = talk.group_id
    told = []

    def fail(*_args, **_kwargs):
        raise pymongo.errors.AutoReconnect("down")

    with monkeypatch.context() as broken:
        broken.setattr(target, method, fail)
        broken.setattr(reply_service, "notify_admin", told.append)
        SubmitHanchanUseCase().execute()

    assert [t.text for t in reply_service.texts] == [SAVE_ERROR]
    assert told == ["submit_hanchan DB書き込みエラー: AutoReconnect: down"]
    match, group = _state()
    assert match.active_hanchan_id == hanchan._id
    assert group.mode == GroupMode.input.value

    reply_service.reset()
    request_info_service.delete_req_info()
    assert DONE in talk.say(users[3], "10000")
    match, _ = _state()
    (hanchan,) = hanchan_repository.find()
    assert match.sum_scores == hanchan.converted_scores
    assert len(hanchan.results) == 4
    assert len(user_group_repository.find()) == 4
    assert len(user_match_repository.find()) == 4
