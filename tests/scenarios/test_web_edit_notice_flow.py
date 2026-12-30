"""Webでの編集を、push せずに次の返信でグループへ知らせるシナリオのテスト。"""
import pytest
from flask_jwt_extended import create_access_token
from linebot.v3.messaging.exceptions import ApiException

import server
from application_service import reply_service
from domain_model.entities.group import GroupMode
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.match import Match
from domain_model.entities.user_group import UserGroup
from domain_model.entities.web_user import WebUser
from domain_service import group_service
from messaging_api_setting import line_bot_api
from repositories import (
    hanchan_repository,
    match_repository,
    user_group_repository,
    user_repository,
    web_user_repository,
)

NOTICE = "[Web] 前回から成績が{}件編集されています。"


@pytest.fixture
def talk(line):
    """(利用者ID, グループのトーク)。Botの友だちが1人いるグループ。"""
    taro = line.follow("太郎")
    return taro, line.invite("麻雀部")


def _texts(talk_room):
    return [m.get("text") for m in talk_room.last]


def test_web_edits_are_told_once_in_next_reply(line, talk):
    # Purpose: Webの編集APIから、グループで次に操作したときのお知らせまでを通しで確認する
    # Input: チップをWebで2回修正した後、グループで _help を2回送る
    # Input rationale: 編集のたびに push すると、人数分の月間送信数を使う
    # Expected output: 編集時は push なし。1回目の返信の先頭にだけ「2件」が載る
    # reply_service: texts
    # DB ops: groups.pending_web_edits を加算し、返信時に取り除く
    taro, group = talk
    if not user_group_repository.find({"line_user_id": taro, "line_group_id": group.group_id}):
        user_group_repository.create(UserGroup(line_user_id=taro, line_group_id=group.group_id))
    assert user_repository.find({"line_user_id": taro})
    web_user = web_user_repository.create(
        WebUser(user_code="taro", name="太郎", linked_line_user_id=taro),
    )
    match = match_repository.create(Match(line_group_id=group.group_id))
    hanchan_repository.create(Hanchan(
        line_group_id=group.group_id, match_id=match._id, raw_scores={"U1": 60000, "U2": 40000},
    ))
    with server.app.app_context():
        token = create_access_token(identity=str(web_user._id))

    line.pushes.clear()
    for chips in ({"U1": 1, "U2": -1}, {"U1": 2, "U2": -2}):
        response = line.client.put(
            f"/api/v1/matches/{match._id}/chips",
            json={"chip_scores": chips},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
    assert line.pushes == []

    group.say(taro, "_help")
    assert _texts(group)[0] == NOTICE.format(2)
    assert len(group.last) >= 2  # 本来の返信も届く

    group.say(taro, "_help")
    assert NOTICE.format(2) not in _texts(group)


def test_notice_is_kept_until_bot_replies_in_the_group(line, talk):
    # Purpose: 知らせる機会がない間は件数を失わない
    # Input: Botが返信しない雑談、個人トークでの操作、その後のグループでの操作
    # Input rationale: 返信のないイベントで取り出すと、お知らせが誰にも届かず消える
    # Expected output: グループで Bot が返信したときに初めて載る
    # reply_service: texts
    # DB ops: groups.pending_web_edits
    taro, group = talk
    group_service.add_pending_web_edits(group.group_id)

    group.say(taro, "今日何時から？")
    assert group.last == []
    line.direct(taro).say(taro, "_help")
    assert group_service.get_mode(group.group_id) == GroupMode.wait.value

    group.say(taro, "_help")
    assert _texts(group)[0] == NOTICE.format(1)


def test_notice_survives_group_update(talk):
    # Purpose: グループ全体を書き戻す更新と並行しても、件数が失われない
    # Input: 取得済みの Group を、件数の加算後に group_service.update() で保存する
    # Input rationale: Group に件数を載せると、この更新で古い値に戻る
    # Expected output: 件数が残っている
    # reply_service: なし
    # DB ops: groups を更新
    _taro, group = talk
    stale = group_service.find_one_by_line_group_id(group.group_id)
    group_service.add_pending_web_edits(group.group_id)
    group_service.update(stale)

    assert group_service.take_pending_web_edits(group.group_id) == 1


def test_pending_notice_moves_to_destination_when_groups_are_merged(line, talk):
    # Purpose: 知らせる前にグループが統合されても、統合先で知らせる
    # Input: 統合元に2件、統合先に1件の編集がある状態で、統合元を統合する
    # Input rationale: 個人トークからの統合では、統合元のグループに返信する機会がない
    # Expected output: 統合先の次の返信に、合計の3件が載る。統合元には残らない
    # reply_service: texts
    # DB ops: groups.pending_web_edits を統合元から統合先へ移す
    taro, source = talk
    destination = line.invite("新麻雀部")
    group_service.add_pending_web_edits(source.group_id, 2)
    group_service.add_pending_web_edits(destination.group_id, 1)

    group_service.set_merged_into(source.group_id, destination.group_id)

    destination.say(taro, "_help")
    assert _texts(destination)[0] == NOTICE.format(3)
    assert group_service.take_pending_web_edits(source.group_id) == 0


@pytest.mark.parametrize(("count", "told"), [(4, True), (5, False)])
def test_notice_waits_when_reply_is_full(mocker, talk, count, told):
    # Purpose: 1回の返信の上限(5通)を超えず、入らないときは次に回す
    # Input: 本来の返信が4通と5通
    # Input rationale: 6通送ると LINE に拒否され、本来の返信まで届かない
    # Expected output: 4通なら先頭に載せて5通。5通ならそのまま送り、件数を残す
    # reply_service: texts
    # DB ops: groups.pending_web_edits
    _taro, group = talk
    group_service.add_pending_web_edits(group.group_id)
    reply = mocker.patch.object(line_bot_api, "reply_message")
    for i in range(count):
        reply_service.add_message(str(i))

    reply_service.reply(_group_event(mocker, group.group_id))

    sent = reply.call_args.args[0].messages
    assert len(sent) == 5
    assert (sent[0].text == NOTICE.format(1)) is told
    assert group_service.take_pending_web_edits(group.group_id) == (0 if told else 1)


def test_count_is_restored_when_reply_fails(mocker, talk):
    # Purpose: 返信に失敗したら、次の返信で知らせられるよう件数を戻す
    # Input: reply_message が失敗する状態で返信する
    # Input rationale: reply_token の期限切れ
    # Expected output: 件数が元のまま。再送の push にはお知らせを含めない
    # reply_service: texts
    # DB ops: groups.pending_web_edits
    _taro, group = talk
    group_service.add_pending_web_edits(group.group_id, 3)
    mocker.patch.object(line_bot_api, "reply_message", side_effect=ApiException(status=400))
    push = mocker.patch.object(line_bot_api, "push_message")
    reply_service.add_message("本来の返信")

    reply_service.reply(_group_event(mocker, group.group_id))

    assert [m.text for m in push.call_args_list[0].args[0].messages] == ["本来の返信"]
    assert group_service.take_pending_web_edits(group.group_id) == 3


def test_reply_is_sent_even_if_count_is_unavailable(mocker, talk):
    # Purpose: お知らせの都合で本来の返信を止めない
    # Input: 件数の取り出しが例外を出す
    # Input rationale: DBの一時的な障害
    # Expected output: 本来の返信だけが送られる
    # reply_service: texts
    # DB ops: なし
    _taro, group = talk
    mocker.patch.object(group_service, "take_pending_web_edits", side_effect=RuntimeError("db"))
    reply = mocker.patch.object(line_bot_api, "reply_message")
    reply_service.add_message("本来の返信")

    reply_service.reply(_group_event(mocker, group.group_id))

    assert [m.text for m in reply.call_args.args[0].messages] == ["本来の返信"]


def _group_event(mocker, group_id):
    source = mocker.Mock(spec=["group_id"], group_id=group_id)
    return mocker.Mock(spec=["reply_token", "source"], reply_token="token", source=source)
