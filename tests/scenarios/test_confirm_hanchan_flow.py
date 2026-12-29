"""半荘の確定を、LINE での入力から保存・返信まで通しで確かめるテスト。

DB と計算は本物を使う。途中の失敗だけは、対象の1か所を失敗させて再現する。
"""
import contextlib
import threading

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
def _enter_all_without_confirming(room, **settings):
    """4人目の点数だけ直接保存し、確定の直前の状態にする。"""
    talk, users = _start(room, **settings)
    _enter(talk, users, (40000, 30000, 20000))
    (hanchan,) = hanchan_repository.find()
    hanchan_service.add_or_drop_raw_score(hanchan._id, users[3], 10000)
    request_info_service.req_line_group_id = talk.group_id
    return talk, users, hanchan._id


@pytest.mark.parametrize("error", [pymongo.errors.AutoReconnect("down"), RuntimeError("down")])
@pytest.mark.parametrize(("target", "method"), [
    (hanchan_service, "save_converted_scores"),
    (user_group_repository, "create"),
    (user_match_repository, "create"),
    (match_service, "update_sum_scores"),
    (hanchan_service, "set_results"),
])
def test_retry_after_failed_save_gives_the_same_result(room, monkeypatch, target, method, error):
    """どの保存で失敗しても、計算前の状態で入力中に戻り、やり直すと重複なく確定する。"""
    talk, users, hanchan_id = _enter_all_without_confirming(room)
    told = []

    def fail(*_args, **_kwargs):
        raise error

    with monkeypatch.context() as broken:
        broken.setattr(target, method, fail)
        broken.setattr(reply_service, "notify_admin", told.append)
        SubmitHanchanUseCase().execute()

    assert [t.text for t in reply_service.texts] == [SAVE_ERROR]
    assert told == [f"submit_hanchan 保存エラー: {type(error).__name__}: down"]
    _assert_still_entering()

    reply_service.reset()
    request_info_service.delete_req_info()
    assert DONE in talk.say(users[3], "10000")
    match, _ = _state()
    (hanchan,) = hanchan_repository.find()
    assert hanchan._id == hanchan_id
    assert match.sum_scores == hanchan.converted_scores
    assert len(hanchan.results) == 4
    assert len(user_group_repository.find()) == 4
    assert len(user_match_repository.find()) == 4


def test_hanchan_returns_to_input_when_points_match_but_are_not_saved(room, monkeypatch):
    """やり直しても保存できない状態で、いつまでも繰り返さない。"""
    _enter_all_without_confirming(room)
    monkeypatch.setattr(hanchan_service, "save_converted_scores", lambda *_args: False)
    monkeypatch.setattr(reply_service, "notify_admin", lambda _text: None)
    SubmitHanchanUseCase().execute()

    assert [t.text for t in reply_service.texts] == [SAVE_ERROR]
    _assert_still_entering()


def test_total_is_restored_when_the_last_save_fails(room, monkeypatch):
    """累計を保存した後に失敗したら、累計も確定前に戻る。"""
    _enter_all_without_confirming(room)

    def fail(*_args, **_kwargs):
        raise RuntimeError("down")

    monkeypatch.setattr(hanchan_service, "set_results", fail)
    monkeypatch.setattr(reply_service, "notify_admin", lambda _text: None)
    SubmitHanchanUseCase().execute()

    assert _state()[0].sum_scores == {}


# --- 確定と同時に点数が変わったとき ---
def _change_points_at_claim(monkeypatch, change):
    """確定の権利を取る直前に、別の人の入力が1回だけ割り込んだ状態を作る。"""
    original = match_service.try_clear_active_hanchan
    pending = [change]

    def claim(*args):
        if pending:
            pending.pop()()
        return original(*args)

    monkeypatch.setattr(match_service, "try_clear_active_hanchan", claim)


def test_correction_during_confirmation_is_used(room, monkeypatch):
    _, users, hanchan_id = _enter_all_without_confirming(room)
    corrected = dict(zip(users, (10000, 30000, 20000, 40000)))

    def correct():
        for user, point in corrected.items():
            hanchan_service.add_or_drop_raw_score(hanchan_id, user, point)

    _change_points_at_claim(monkeypatch, correct)
    SubmitHanchanUseCase().execute()

    (hanchan,) = hanchan_repository.find()
    assert hanchan.raw_scores == corrected
    assert hanchan.converted_scores[users[3]] == 50
    assert hanchan.converted_scores[users[0]] == -40
    assert hanchan.results[0].line_user_id == users[3]
    assert reply_service.texts[0].text == DONE


@pytest.mark.parametrize(("who", "point", "reason"), [
    (3, None, "4人分の点数を入力してください。"),
    (4, 5000, "4人分の点数を入力してください。"),
    (0, 41000, "点数の合計が101000点です。"),
])
def test_correction_that_breaks_the_points_stops_confirmation(room, monkeypatch, who, point, reason):
    _, users, hanchan_id = _enter_all_without_confirming(room)
    _change_points_at_claim(
        monkeypatch,
        lambda: hanchan_service.add_or_drop_raw_score(hanchan_id, users[who], point),
    )
    SubmitHanchanUseCase().execute()

    assert len(reply_service.texts) == 1
    assert reason in reply_service.texts[0].text
    _assert_still_entering()
    assert hanchan_repository.find()[0].raw_scores.get(users[who]) == point


def test_hanchan_deleted_during_confirmation(room, monkeypatch):
    _, _, hanchan_id = _enter_all_without_confirming(room)
    _change_points_at_claim(
        monkeypatch, lambda: hanchan_repository.update({"_id": hanchan_id}, {"is_deleted": True}),
    )
    SubmitHanchanUseCase().execute()

    assert [t.text for t in reply_service.texts] == ["計算対象の半荘が見つかりません。"]
    assert _state()[0].sum_scores == {}


@pytest.mark.parametrize("text", ["12000", "-"])
def test_correction_just_after_confirmation_is_told(room, monkeypatch, text):
    """入力の途中で、ほかの人の入力により半荘が確定したら、素点を変えずに伝える。"""
    talk, users = _start(room)
    _enter(talk, users, (40000, 30000, 20000))
    original = hanchan_service.add_or_drop_raw_score
    pending = [True]

    def write_after_confirmation(hanchan_id, line_user_id, raw_score):
        if pending:
            pending.clear()
            original(hanchan_id, users[3], 10000)
            SubmitHanchanUseCase().execute()
            reply_service.reset()
        return original(hanchan_id, line_user_id, raw_score)

    monkeypatch.setattr(hanchan_service, "add_or_drop_raw_score", write_after_confirmation)

    assert talk.say(users[2], text) == "半荘が確定または中断されたため、点数を変えていません。"
    (hanchan,) = hanchan_repository.find()
    assert hanchan.raw_scores == dict(zip(users, (40000, 30000, 20000, 10000)))
    assert _state()[0].sum_scores == hanchan.converted_scores


def test_simultaneous_inputs_never_leave_a_mismatch(room):
    """4人目の入力と訂正を同時に送っても、素点と得点が食い違わない。"""
    talk, users = _start(room)
    _enter(talk, users, (40000, 30000, 20000))
    (hanchan,) = hanchan_repository.find()
    barrier = threading.Barrier(3)

    def send(user, point):
        barrier.wait()
        with contextlib.suppress(ValueError):
            hanchan_service.add_or_drop_raw_score(hanchan._id, user, point)
        request_info_service.req_line_group_id = talk.group_id
        SubmitHanchanUseCase().execute()

    inputs = [(users[3], 10000), (users[0], 40050), (users[1], 30020)]
    threads = [threading.Thread(target=send, args=item) for item in inputs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    match, _ = _state()
    (hanchan,) = hanchan_repository.find()
    assert match.active_hanchan_id is None
    assert match.sum_scores == hanchan.converted_scores
    assert {r.line_user_id: r.point for r in hanchan.results} == hanchan.raw_scores
