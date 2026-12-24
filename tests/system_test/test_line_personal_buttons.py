"""システムテスト: 個人チャットのLINEトークを、実際の操作で通す。"""
from types import SimpleNamespace

from test_line_group_buttons import NAMES, play_and_settle, start_input

from repositories import group_repository


def test_removed_commands_are_unknown(line):
    user = line.follow("東田")
    talk = line.direct(user)
    for command in ("_payment", "_analysis"):
        assert talk.say(user, command).startswith("使い方がわからない場合は")
    # 廃止したアカウント連携の文面は、ふつうのメッセージとして扱う
    reply = talk.say(user, "アカウント連携 someone@example.com")
    assert reply
    assert "連携" not in reply


def test_help_does_not_mention_rich_menu(line):
    user = line.follow("東田")
    talk = line.direct(user)
    for command in ("_help", "_unknown"):
        assert "メニュー" not in talk.say(user, command), command


def test_merge_from_direct_message(line):
    users = [line.follow(name) for name in NAMES]
    rooms = [
        SimpleNamespace(line=line, talk=line.invite(name), users=users)
        for name in ("旧グループ", "新グループ")
    ]
    for room in rooms:
        play_and_settle(room)
    talk = line.direct(users[0])

    def merge():
        talk.say(users[0], "_personal_migrate")
        assert talk.labels == ["旧グループ", "新グループ"]
        talk.tap(users[0], "旧グループ")
        assert talk.labels == ["新グループ"]
        return talk.tap(users[0], "新グループ")

    for room in rooms:
        start_input(room)
        assert "進行中の対戦があるため統合できません" in merge()
        room.talk.tap(users[0], "中断する")

    assert "今後「新グループ」でまとめて" in merge()
    source = group_repository.find({"line_group_id": rooms[0].talk.group_id})[0]
    assert source.merged_into == rooms[1].talk.group_id
