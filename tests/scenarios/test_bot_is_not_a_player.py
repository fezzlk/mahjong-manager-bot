"""Bot にメンションして数値を送っても、Bot が参加者にならないことのテスト。"""
import pytest
from line_chat import BOT_USER_ID

from domain_model.entities.group import GroupMode
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_group_repository,
    user_repository,
)

MESSAGE = "Botの分は入力できません。入力する人をメンションしてください。"


@pytest.fixture
def room(line):
    return line.invite("麻雀部"), [line.follow(name) for name in ("東", "南", "西", "北")]


@pytest.mark.parametrize("text", ["@麻雀Bot 10000", "@麻雀Bot -10000", "@麻雀Bot -", "@麻雀Bot"])
def test_points_for_the_bot_are_not_recorded(room, text):
    talk, users = room
    talk.tap(users[0], "結果を入力")
    for user, point in zip(users, ("40000", "30000", "20000")):
        talk.say(user, point)

    assert talk.say(users[0], text, mention_bot=True) == MESSAGE

    (hanchan,) = hanchan_repository.find()
    assert hanchan.raw_scores == dict(zip(users, (40000, 30000, 20000)))
    # 入力は続けられ、参加者は4人だけになる
    talk.say(users[3], "10000")
    assert {ug.line_user_id for ug in user_group_repository.find()} == set(users)
    assert user_repository.find({"line_user_id": BOT_USER_ID}) == []


def test_chips_for_the_bot_are_not_recorded(room):
    talk, users = room
    talk.tap(users[0], "結果を入力")
    for user, point in zip(users, ("40000", "30000", "20000", "10000")):
        talk.say(user, point)
    (match,) = match_repository.find()
    group_repository.update(
        {"line_group_id": talk.group_id},
        {"mode": GroupMode.chip_input.value, "active_match_id": match._id},
    )

    assert talk.say(users[0], "@麻雀Bot 5", mention_bot=True) == MESSAGE
    assert match_repository.find()[0].chip_scores == {}


def test_points_for_a_member_are_still_recorded(room):
    talk, users = room
    talk.tap(users[0], "結果を入力")
    talk.say(users[0], "@南 30000", mention=users[1])
    (hanchan,) = hanchan_repository.find()
    assert hanchan.raw_scores == {users[1]: 30000}
