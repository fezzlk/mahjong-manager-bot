import pytest
from dummies import (
    generate_dummy_follow_event,
)

from application_service.request_info_service import RequestInfoService
from line_models.event import Event


def test_follow_event():
    # Arrange
    request_info_service = RequestInfoService()
    follow_event = generate_dummy_follow_event()

    # Act
    request_info_service.set_req_info(follow_event)

    # Assert
    assert request_info_service.req_line_user_id == follow_event.source.user_id


def test_message_event_from_user():
    # Arrange
    request_info_service = RequestInfoService()
    message_event = Event(
        type="message",
        source_type="user",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text="dummy_text",
    )

    # Act
    request_info_service.set_req_info(message_event)

    # Assert
    assert request_info_service.req_line_user_id == message_event.source.user_id
    assert request_info_service.req_line_group_id is None
    assert request_info_service.mention_line_ids == []
    assert request_info_service.message == "dummy_text"
    assert request_info_service.command is None
    assert request_info_service.params == {}
    assert request_info_service.body is None


def test_postback_event_from_user():
    # Arrange
    request_info_service = RequestInfoService()
    message_event = Event(
        type="postback",
        source_type="user",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text="dummy_text",
        postback_data="dummy_postback",
    )

    # Act
    request_info_service.set_req_info(message_event)

    # Assert
    assert request_info_service.req_line_user_id == message_event.source.user_id
    assert request_info_service.req_line_group_id is None
    assert request_info_service.mention_line_ids == []
    assert request_info_service.message == "dummy_postback"
    assert request_info_service.command is None
    assert request_info_service.params == {}
    assert request_info_service.body is None


def test_message_event_from_room(mocker):
    # Arrange
    from application_service import reply_service

    mock = mocker.patch.object(reply_service, "push_a_message")
    request_info_service = RequestInfoService()
    message_event = Event(
        type="message",
        source_type="room",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        group_id="G0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text="dummy_text",
    )
    # Act
    request_info_service.set_req_info(message_event)

    # Assert
    assert request_info_service.req_line_user_id == message_event.source.user_id
    assert request_info_service.req_line_group_id == message_event.source.room_id
    assert request_info_service.mention_line_ids == []
    assert request_info_service.message == "dummy_text"
    assert request_info_service.command is None
    assert request_info_service.params == {}
    assert request_info_service.body is None
    # 発言のたびに月間送信数を使わないよう、管理者へは push しない
    mock.assert_not_called()


def test_message_event_from_group():
    # Arrange
    request_info_service = RequestInfoService()
    message_event = Event(
        type="message",
        source_type="group",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        group_id="G0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text="dummy_text",
    )
    # Act
    request_info_service.set_req_info(message_event)

    # Assert
    assert request_info_service.req_line_user_id == message_event.source.user_id
    assert request_info_service.req_line_group_id == message_event.source.group_id
    assert request_info_service.mention_line_ids == []
    assert request_info_service.message == "dummy_text"
    assert request_info_service.command is None
    assert request_info_service.params == {}
    assert request_info_service.body is None


def test_postback_event_from_group():
    # Arrange
    request_info_service = RequestInfoService()
    message_event = Event(
        type="postback",
        source_type="group",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        group_id="G0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text="dummy_text",
        postback_data="dummy_postback",
    )

    # Act
    request_info_service.set_req_info(message_event)
    # Assert
    assert request_info_service.req_line_user_id == message_event.source.user_id
    assert request_info_service.req_line_group_id == message_event.source.group_id
    assert request_info_service.mention_line_ids == []
    assert request_info_service.message == "dummy_postback"
    assert request_info_service.command is None
    assert request_info_service.params == {}
    assert request_info_service.body is None


def test_message_event_from_group_with_mention_self():
    # Arrange
    request_info_service = RequestInfoService()
    message_event = Event(
        type="message",
        source_type="group",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        group_id="G0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text="dummy_text",
        mention_self=True,
    )

    # Act
    request_info_service.set_req_info(message_event)

    # Assert
    assert request_info_service.is_mention_self is True


def test_message_event_from_group_without_mention_self():
    # Arrange
    request_info_service = RequestInfoService()
    message_event = Event(
        type="message",
        source_type="group",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        group_id="G0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text="dummy_text",
    )

    # Act
    request_info_service.set_req_info(message_event)

    # Assert
    assert request_info_service.is_mention_self is False


# def test_message_event_from_group_with_mention():
#     # Arrange
#     request_info_service = RequestInfoService()
#     message_event = Event(
#         type='message',
#         source_type='group',
#         user_id='U0123456789abcdefghijklmnopqrstu1',
#         group_id='G0123456789abcdefghijklmnopqrstu1',
#         message_type='text',
#         text='dummy_text',
#         mention_ids=['U0123456789abcdefghijklmnopqrstu2', 'U0123456789abcdefghijklmnopqrstu3']
#     )
#     # Act
#     request_info_service.set_req_info(message_event)

#     # Assert
#     assert request_info_service.req_line_user_id == message_event.source.user_id
#     assert request_info_service.req_line_group_id == message_event.source.group_id
#     assert request_info_service.mention_line_ids ==
#     ['U0123456789abcdefghijklmnopqrstu2', 'U0123456789abcdefghijklmnopqrstu3']
#     assert request_info_service.message == 'dummy_text'
#     assert request_info_service.command is None
#     assert request_info_service.params == {}
#     assert request_info_service.body is None


@pytest.mark.parametrize(("text", "spans", "expected"), [
    ("@Taro 2", [(0, 7)], True),
    ("@Taro 2 ", [(0, 7)], True),
    ("@Taro 2 1000", [(0, 7)], False),
    ("@Taro1000", [(0, 5)], False),
    ("@😀太郎", [(0, 5)], True),  # 絵文字は UTF-16 で2文字分
    ("@A @B", [(0, 2), (3, 2)], True),
    ("1000", [], False),
])
def test_is_mention_only(text, spans, expected):
    service = RequestInfoService()
    event = Event(
        type="message",
        source_type="group",
        user_id="U0123456789abcdefghijklmnopqrstu1",
        group_id="G0123456789abcdefghijklmnopqrstu1",
        message_type="text",
        text=text,
        mention_ids=[f"U{i}" for i in range(len(spans))],
    )
    for mentionee, (index, length) in zip(event.message.mention.mentionees if spans else [], spans):
        mentionee.index = index
        mentionee.length = length

    service.set_req_info(event)
    assert service.is_mention_only is expected

    service.delete_req_info()
    assert service.is_mention_only is False
