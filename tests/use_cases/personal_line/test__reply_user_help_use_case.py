from dummies import (
    generate_dummy_text_message_event_from_user,
)

import env_var
from application_service import (
    reply_service,
    request_info_service,
)
from use_cases.personal_line.reply_user_help_use_case import ReplyUserHelpUseCase


def test_execute():
    # 目的: test_execute の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: reply_service.texts の件数が 1 件。規約とポリシーの URL を含む
    # reply_service: texts
    # DB操作: なし
    # Arrange
    dummy_event = generate_dummy_text_message_event_from_user()
    request_info_service.set_req_info(event=dummy_event)

    use_case = ReplyUserHelpUseCase()

    # Act
    use_case.execute()

    # Assert
    assert len(reply_service.texts) == 1
    assert f"{env_var.SERVER_URL}terms" in reply_service.texts[0].text
    assert f"{env_var.SERVER_URL}privacy" in reply_service.texts[0].text
