"""LINE が応答しないとき、待ち続けないことのテスト。"""
import socket
import time

import pytest
from linebot.v3.messaging import (
    Configuration,
    MessagingApi,
    PushMessageRequest,
    TextMessage,
)
from urllib3.exceptions import ReadTimeoutError

import messaging_api_setting


def test_call_gives_up_when_server_does_not_respond(monkeypatch):
    # Input: 接続は受け付けるが、応答を返さないサーバー
    # Expected output: 指定した時間で例外になる
    monkeypatch.setattr(messaging_api_setting, "LINE_API_TIMEOUT", (1, 0.3))
    with socket.create_server(("127.0.0.1", 0)) as server:
        config = Configuration(
            access_token="dummy", host=f"http://127.0.0.1:{server.getsockname()[1]}",
        )
        api = MessagingApi(messaging_api_setting._TimeoutApiClient(config))
        started = time.monotonic()
        with pytest.raises(ReadTimeoutError):
            api.push_message(PushMessageRequest(to="U", messages=[TextMessage(text="a")]))
    assert time.monotonic() - started < 5


def test_production_client_has_timeout():
    client = messaging_api_setting._api_client
    assert isinstance(client, messaging_api_setting._TimeoutApiClient)
    assert client.configuration.retries == 1
