"""架空ユーザーの操作が最後まで通るように、LINE Messaging API を包む"""

import logging
from typing import Dict, List

from linebot.v3.messaging import (
    Message,
    MessagingApi,
    ReplyMessageRequest,
    UserProfileResponse,
)

from playground import store

logger = logging.getLogger(__name__)

REPLY_TOKEN_PREFIX = "playground:"
_MAX_KEPT_REPLIES = 500


class PlaygroundMessagingApi:
    """架空ユーザー宛ての返信とプロフィール取得だけを肩代わりし、ほかは本物の API に渡す。"""

    def __init__(self, inner: MessagingApi):
        self._inner = inner
        self._captures: Dict[str, List[Message]] = {}
        # 本物のユーザーへの返信。イベントの処理が終わったあと、会話の記録に使う
        self._real_replies: Dict[str, List[dict]] = {}

    def __getattr__(self, name):
        """包んでいない呼び出しは、そのまま本物の API に渡す。"""
        return getattr(self._inner, name)

    def start_capture(self, reply_token: str) -> None:
        self._captures[reply_token] = []

    def finish_capture(self, reply_token: str) -> List[Message]:
        return self._captures.pop(reply_token, [])

    def pop_real_reply(self, reply_token: str) -> List[dict]:
        return self._real_replies.pop(reply_token, [])

    def reply_message(self, request: ReplyMessageRequest):
        token = request.reply_token
        if token.startswith(REPLY_TOKEN_PREFIX):
            if token in self._captures:
                self._captures[token] += request.messages
            else:
                logger.warning("Dropped a reply to an expired playground reply token")
            return None

        response = self._inner.reply_message(request)
        self._real_replies[token] = request.to_dict()["messages"]
        if len(self._real_replies) > _MAX_KEPT_REPLIES:
            self._real_replies.pop(next(iter(self._real_replies)), None)
        return response

    def get_profile(self, user_id: str):
        if not store.is_playground_user_id(user_id):
            return self._inner.get_profile(user_id)
        user = store.find_user(user_id)
        if user is None:
            raise LookupError(f"Unknown playground user: {user_id}")
        return UserProfileResponse(display_name=user["name"], user_id=user_id)

    def get_group_member_profile(self, group_id: str, user_id: str):
        if not store.is_playground_user_id(user_id):
            return self._inner.get_group_member_profile(group_id, user_id)
        return self.get_profile(user_id)
