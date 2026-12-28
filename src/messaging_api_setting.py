from linebot.v3.messaging import ApiClient, Configuration, MessagingApi

import env_var

if not env_var.YOUR_CHANNEL_ACCESS_TOKEN:
    raise RuntimeError('env var "YOUR_CHANNEL_ACCESS_TOKEN" is not set.')

# (接続, 応答) を待つ秒数。SDK の既定は無制限で、LINE が応答しないとスレッドがふさがり続ける
LINE_API_TIMEOUT = (3, 10)


class _TimeoutApiClient(ApiClient):
    """時間制限の指定がない呼び出しに、既定の時間制限を付ける。"""

    def call_api(self, *args, **kwargs):
        if kwargs.get("_request_timeout") is None:
            kwargs["_request_timeout"] = LINE_API_TIMEOUT
        return super().call_api(*args, **kwargs)


_configuration = Configuration(access_token=env_var.YOUR_CHANNEL_ACCESS_TOKEN)
# urllib3 の既定は3回の再試行で、待ち時間が最大4倍になる
_configuration.retries = 1
_api_client = _TimeoutApiClient(_configuration)
line_bot_api: MessagingApi = MessagingApi(_api_client)
if env_var.PLAYGROUND_ENABLED:
    from playground.line_api import PlaygroundMessagingApi

    line_bot_api = PlaygroundMessagingApi(line_bot_api)
