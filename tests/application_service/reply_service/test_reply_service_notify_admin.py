"""管理者への通知(push)が送れないとき、利用者への返信まで止めないことのテスト。

無料プランの月間送信数を使い切ると push は失敗するが、reply は送れる。
"""
import pytest
from linebot.v3.messaging.exceptions import ApiException

from application_service import reply_service
from messaging_api_setting import line_bot_api


def _quota_exceeded(*_args, **_kwargs):
    raise ApiException(status=429, reason="You have reached your monthly limit.")


def test_notify_admin_does_not_raise_when_push_fails(mocker):
    # Purpose: 送信上限などで push が失敗しても、呼び出し元の処理を止めない
    # Input: push_message が 429 を返す状態で notify_admin を呼ぶ
    # Input rationale: 月間送信数を使い切ったときの LINE の応答
    # Expected output: 例外が出ない。push は1回試みる
    # reply_service: 変化なし
    # DB ops: なし
    mock_push = mocker.patch.object(line_bot_api, "push_message", side_effect=_quota_exceeded)

    reply_service.notify_admin("dummy")

    mock_push.assert_called_once()


def test_user_gets_error_reply_when_admin_push_fails(line, monkeypatch):
    # Purpose: 処理中の例外を管理者へ知らせられなくても、利用者には返信が届く
    # Input: コマンド処理が例外を出し、push も 429 で失敗する状態で発言する
    # Input rationale: 送信上限に達した後にシステムエラーが起きた場合
    # Expected output: 「システムエラーが発生しました。」が返信される
    # reply_service: texts
    # DB ops: グループの作成(招待時)
    taro = line.follow("太郎")
    group = line.invite("麻雀部")

    def _raise():
        raise RuntimeError("boom")

    monkeypatch.setattr("handle_event.routing_by_text_in_group_line", _raise)
    monkeypatch.setattr(line_bot_api, "push_message", _quota_exceeded)

    assert "システムエラーが発生しました。" in group.say(taro, "_help")


@pytest.mark.parametrize("push_fails", [True, False])
def test_reply_failure_does_not_raise(mocker, push_fails):
    # Purpose: 返信に失敗した後の管理者通知も失敗したとき、例外を外へ出さない
    # Input: reply_message が失敗する。push は失敗する場合と成功する場合
    # Input rationale: 例外が漏れると reply_service の後始末(reset)が行われない
    # Expected output: 例外が出ない
    # reply_service: texts
    # DB ops: なし
    from dummies import generate_dummy_text_message_event_from_user

    mocker.patch.object(line_bot_api, "reply_message", side_effect=ApiException(status=400))
    mock_push = mocker.patch.object(
        line_bot_api, "push_message", side_effect=_quota_exceeded if push_fails else None,
    )
    reply_service.add_message("dummy")

    reply_service.reply(generate_dummy_text_message_event_from_user())

    assert mock_push.call_count == 2  # 利用者への再送と管理者への通知
