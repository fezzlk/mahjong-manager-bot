"""素点一覧の貼り付け登録を、LINE での発言から保存・返信まで通しで確かめるテスト。"""
import pymongo.errors
import pytest
from line_chat import Button

from domain_model.entities.group import GroupMode
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_group_repository,
)
from use_cases.group_line import add_hanchan_by_points_text_use_case as target

DONE = "一半荘お疲れ様でした。結果を表示します。"
NAMES = ("東", "南", "西", "北")
POINTS = (40000, 30000, 20000, 10000)


def _text(points=POINTS, names=NAMES):
    return "\n".join(f"{name}: {point}" for name, point in zip(names, points))


@pytest.fixture
def room(line):
    return line.invite("麻雀部"), [line.follow(name) for name in NAMES]


def _assert_nothing_is_saved():
    assert match_repository.find() == []
    assert hanchan_repository.find() == []


def _fail(*_args, **_kwargs):
    raise pymongo.errors.AutoReconnect("down")


# --- 登録できる点数か ---
@pytest.mark.parametrize(("last", "message"), [
    (9999, "点数の合計が99999点です。合計100000点+αを確認してください。登録していません。"),
    (10000, DONE),
    (10099, DONE),
    (10100, "点数の合計が100100点です。合計100000点+αを確認してください。登録していません。"),
])
def test_total_may_exceed_by_99(room, last, message):
    talk, users = room
    assert message in talk.say(users[0], _text((40000, 30000, 20000, last)))
    if message != DONE:
        _assert_nothing_is_saved()


@pytest.mark.parametrize(("text", "message"), [
    (_text(POINTS[:3]), "4人分の素点一覧を貼り付けてください。登録していません。"),
    (_text((*POINTS, 0), (*NAMES, "中")), "4人分の素点一覧を貼り付けてください。登録していません。"),
    (_text((35000, 35000, 20000, 10000)), "同点のユーザーがいます。上家が高くなるよう修正してください。登録していません。"),
    (_text(names=("東", "南", "西", "中")), "名前が未登録・同名・重複のため特定できません。通常の点数入力を使ってください。登録していません。"),
    (_text(names=("東", "南", "西", "西")), "名前が未登録・同名・重複のため特定できません。通常の点数入力を使ってください。登録していません。"),
    (_text(names=("東", "南", "西", "友達未登録")), "名前が未登録・同名・重複のため特定できません。通常の点数入力を使ってください。登録していません。"),
])
def test_reason_is_told_and_nothing_is_saved(room, text, message):
    talk, users = room
    assert talk.say(users[0], text) == message
    _assert_nothing_is_saved()


# --- どの対戦に登録するか ---
def test_paste_is_added_to_the_only_open_match(room):
    talk, users = room
    talk.say(users[0], _text())
    assert DONE in talk.say(users[1], _text(POINTS[::-1]))
    (match,) = match_repository.find()
    assert len(hanchan_repository.find({"match_id": match._id})) == 2
    assert set(match.sum_scores.values()) == {10, -10}
    assert {ug.line_user_id for ug in user_group_repository.find()} == set(users)


def test_paste_while_entering_fills_the_match_being_entered(room):
    """進行中の対戦が2つあっても、入力中の対戦に登録する。"""
    talk, users = room
    talk.say(users[0], _text())
    talk.press(users[0], Button({"label": "新しい対戦", "data": "_new_match_confirm"}))
    entering = next(m for m in match_repository.find() if m.active_hanchan_id)
    assert len(match_repository.find()) == 2

    assert DONE in talk.say(users[0], _text(POINTS[::-1]))
    (hanchan,) = hanchan_repository.find({"match_id": entering._id})
    assert hanchan._id == entering.active_hanchan_id
    assert hanchan.raw_scores == dict(zip(users, POINTS[::-1]))


def test_paste_while_someone_has_entered_points_is_refused(room):
    talk, users = room
    talk.tap(users[0], "結果を入力")
    talk.say(users[0], "12345")
    assert talk.say(users[0], _text()) == (
        "入力途中の半荘があります。先に現在の入力を完了してください。上書きしていません。"
    )
    (hanchan,) = hanchan_repository.find()
    assert hanchan.raw_scores == {users[0]: 12345}


# --- 同時の操作と、途中の失敗 ---
def test_paste_again_after_destination_changed(room, monkeypatch):
    """登録先を確かめている間にほかの入力が始まったら止め、貼り直せば登録できる。"""
    talk, users = room
    original = group_repository.update

    def lose(query, values):
        return 0 if "active_match_id" in query else original(query, values)

    with monkeypatch.context() as racing:
        racing.setattr(target.group_repository, "update", lose)
        assert talk.say(users[0], _text()) == (
            "入力先が変わりました。登録先を確認して貼り付け直してください。"
        )
    assert hanchan_repository.find() == []

    assert DONE in talk.say(users[0], _text())
    assert len(match_repository.find()) == 1


@pytest.mark.parametrize(("repository", "method"), [
    ("hanchan_repository", "create"),
    ("match_repository", "update_field"),
])
def test_paste_again_after_failed_save(line, room, monkeypatch, repository, method):
    talk, users = room
    with monkeypatch.context() as broken:
        broken.setattr(getattr(target, repository), method, _fail)
        with pytest.raises(AssertionError, match="AutoReconnect"):
            talk.say(users[0], _text())
    assert group_repository.find()[0].mode == GroupMode.input.value

    assert DONE in talk.say(users[0], _text())
    (match,) = match_repository.find()
    (confirmed,) = [h for h in hanchan_repository.find() if h.converted_scores]
    assert match.sum_scores == confirmed.converted_scores
