"""返信に失敗したとき・入りきらないときに、何を送り直すかのテスト。"""
import pytest
from dummies import (
    generate_dummy_text_message_event_from_group,
    generate_dummy_text_message_event_from_user,
)
from linebot.v3.messaging.exceptions import ApiException
from urllib3.exceptions import (
    ConnectTimeoutError,
    MaxRetryError,
    ProtocolError,
    ReadTimeoutError,
)

import env_var
from application_service.reply_service import ReplyService
from messaging_api_setting import line_bot_api

IMAGE_URL = "https://example.com/a.png"


@pytest.fixture
def service(mocker):
    # 件数のお知らせは別のテストで見る
    mocker.patch(
        "application_service.reply_service.group_service.take_pending_web_edits", return_value=0,
    )
    return ReplyService()


def _pushes(mock_push, to):
    return [c.args[0].messages for c in mock_push.call_args_list if c.args[0].to == to]


@pytest.mark.parametrize(
    "error",
    [
        ApiException(status=400),
        MaxRetryError(None, "/", ConnectTimeoutError()),
    ],
)
def test_undelivered_reply_is_pushed_with_image_and_button(mocker, service, error):
    # Purpose: 確実に届いていない返信は、画像とボタンも含めて送り直す
    # Expected output: グループ宛ての push 1回に、文字・ボタン・画像がそろう
    event = generate_dummy_text_message_event_from_group()
    mocker.patch.object(line_bot_api, "reply_message", side_effect=error)
    push = mocker.patch.object(line_bot_api, "push_message")
    service.add_message("dummy")
    service.add_start_menu()
    service.add_image(IMAGE_URL)

    service.reply(event)

    (messages,) = _pushes(push, event.source.group_id)
    assert messages == service.texts + service.buttons + service.images
    assert len(_pushes(push, env_var.SERVER_ADMIN_LINE_USER_ID)) == 1


@pytest.mark.parametrize(
    "error",
    [ReadTimeoutError(None, "/", "timeout"), ProtocolError("Connection aborted.")],
)
def test_possibly_delivered_reply_is_not_sent_twice(mocker, service, error):
    # Purpose: 届いた可能性がある返信は送り直さず、管理者にだけ知らせる
    event = generate_dummy_text_message_event_from_group()
    mocker.patch.object(line_bot_api, "reply_message", side_effect=error)
    push = mocker.patch.object(line_bot_api, "push_message")
    service.add_message("dummy")

    service.reply(event)

    assert _pushes(push, event.source.group_id) == []
    assert len(_pushes(push, env_var.SERVER_ADMIN_LINE_USER_ID)) == 1


def test_messages_over_the_limit_are_pushed(mocker, service):
    # Purpose: 1回の返信の上限(5通)を超えても、全部届く
    event = generate_dummy_text_message_event_from_user()
    reply = mocker.patch.object(line_bot_api, "reply_message")
    push = mocker.patch.object(line_bot_api, "push_message")
    for i in range(7):
        service.add_message(str(i))

    service.reply(event)

    assert [m.text for m in reply.call_args.args[0].messages] == ["0", "1", "2", "3", "4"]
    (rest,) = _pushes(push, event.source.user_id)
    assert [m.text for m in rest] == ["5", "6"]


def test_no_push_when_everything_fits(mocker, service):
    mocker.patch.object(line_bot_api, "reply_message")
    push = mocker.patch.object(line_bot_api, "push_message")
    service.add_message("dummy")

    service.reply(generate_dummy_text_message_event_from_user())

    push.assert_not_called()
