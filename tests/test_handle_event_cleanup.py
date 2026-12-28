"""1つのイベントの返信や送信元が、次のイベントに持ち越されないことのテスト。"""
import pytest
from dummies import generate_dummy_text_message_event_from_group

import handle_event
from application_service import reply_service, request_info_service


@pytest.mark.parametrize("failing", ["routing", "reply"])
def test_state_is_cleared_even_when_reply_raises(monkeypatch, failing):
    # Purpose: 返信の処理が例外を出しても、返信の中身と送信元を残さない
    # Expected output: 例外が外へ出ず、どちらも空になる
    def _route():
        reply_service.add_message("前の人への返信")
        reply_service.add_image("https://example.com/a.png")
        if failing == "routing":
            raise RuntimeError("boom")

    def _reply(_event):
        raise RuntimeError("reply failed")

    monkeypatch.setattr(handle_event, "routing_by_text_in_group_line", _route)
    monkeypatch.setattr(reply_service, "reply", _reply)
    monkeypatch.setattr(reply_service, "notify_admin", lambda _message: None)

    handle_event.handle_text_message(generate_dummy_text_message_event_from_group())

    assert reply_service.texts + reply_service.buttons + reply_service.images == []
    assert request_info_service.req_line_group_id is None
    assert request_info_service.req_line_user_id is None
