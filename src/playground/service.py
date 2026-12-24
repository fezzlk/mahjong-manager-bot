"""架空ユーザーとしての送信と、会話の記録"""

import base64
import hashlib
import hmac
import json
import logging
import secrets
from typing import List, Optional

from linebot.v3.messaging import ApiException, PushMessageRequest, TextMessage

import env_var
from playground import store
from playground.line_api import REPLY_TOKEN_PREFIX, PlaygroundMessagingApi

logger = logging.getLogger(__name__)

# LINE の push 1回に入るメッセージの上限と、テキスト1件の文字数の上限
_MAX_MESSAGES_PER_PUSH = 5
_MAX_TEXT_LENGTH = 5000


class PlaygroundError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _sign(body: str) -> str:
    digest = hmac.new(env_var.YOUR_CHANNEL_SECRET.encode(), body.encode(), hashlib.sha256)
    return base64.b64encode(digest.digest()).decode()


def _source(group_id: str, user_id: Optional[str]) -> dict:
    source = (
        {"type": "room", "roomId": group_id}
        if group_id.startswith("R")
        else {"type": "group", "groupId": group_id}
    )
    return {**source, "userId": user_id} if user_id else source


def _event_of(group_id: str, user_id: str, action: dict) -> dict:
    """LINE が送ってくるものと同じ形のイベント本体。"""
    kind = action["type"]
    if kind == "memberJoined":
        return {
            "type": "memberJoined",
            "source": _source(group_id, None),
            "joined": {"members": [{"type": "user", "userId": user_id}]},
        }
    source = _source(group_id, user_id)
    if kind == "postback":
        postback = {"data": action["data"]}
        if action.get("params"):
            postback["params"] = action["params"]
        return {"type": "postback", "source": source, "postback": postback}

    message = {"id": str(secrets.randbelow(9 * 10**17) + 10**17), "type": kind, "quoteToken": "q"}
    if kind == "text":
        message["text"] = action["text"]
    else:
        # この Bot は画像の中身を取りに行かないため、届いたことだけを伝える
        message["contentProvider"] = {"type": "line"}
    return {"type": "message", "source": source, "message": message}


def _action_text(action: dict) -> str:
    return {
        "text": action.get("text"),
        "image": "［画像を送信］",
        "postback": action.get("displayText") or "［ボタンを押した］",
        "memberJoined": "［グループに参加］",
    }[action["type"]]


def _real_event_text(event: dict) -> Optional[str]:
    if event["type"] == "postback":
        return f"［ボタン］{event['postback']['data']}"
    if event["type"] != "message":
        return None
    message = event["message"]
    return message["text"] if message["type"] == "text" else f"［{message['type']}］"


class PlaygroundService:
    def __init__(self, line_api: PlaygroundMessagingApi, webhook_handler):
        self._line_api = line_api
        self._webhook_handler = webhook_handler
        self._recorded = set()

    def require_allowed(self, group_id: str) -> None:
        if group_id not in env_var.PLAYGROUND_ALLOWED_GROUPS:
            raise PlaygroundError(403, "This group is not in PLAYGROUND_ALLOWED_GROUPS")

    def list_groups(self) -> List[dict]:
        groups = store.list_groups()
        known = {g["groupId"] for g in groups}
        # まだ何も届いていないグループも、許可済みなら選べるようにする
        groups += [
            {"groupId": group_id, "name": None, "realUserIds": [], "lastSeenAt": 0}
            for group_id in sorted(env_var.PLAYGROUND_ALLOWED_GROUPS - known)
        ]
        return [
            {**g, "allowed": g["groupId"] in env_var.PLAYGROUND_ALLOWED_GROUPS} for g in groups
        ]

    def record_real_events(self, body: str) -> None:
        """処理済みの本物の webhook から、グループと会話を記録する。

        記録に失敗しても、Bot の動作には影響させない。
        """
        try:
            for event in json.loads(body)["events"]:
                self._record_real_event(event)
        except Exception:
            logger.exception("Failed to record playground events")

    def _record_real_event(self, event: dict) -> None:
        replies = self._line_api.pop_real_reply(event.get("replyToken") or "")
        source = event.get("source") or {}
        group_id = source.get("groupId") or source.get("roomId")
        if not group_id:
            return
        user_id = source.get("userId")
        if (group_id, user_id) not in self._recorded:
            self._record_group(group_id, user_id)
            self._recorded.add((group_id, user_id))

        text = _real_event_text(event)
        if group_id not in env_var.PLAYGROUND_ALLOWED_GROUPS or not user_id or text is None:
            return
        store.append_log(group_id, {"kind": "real", "userId": user_id, "text": text})
        if replies:
            store.append_log(group_id, {"kind": "bot", "replyTo": user_id, "messages": replies})

    def _record_group(self, group_id: str, user_id: Optional[str]) -> None:
        group = store.find_group(group_id) or {
            "groupId": group_id, "name": None, "realUserIds": [],
        }
        if group["name"] is None and group_id.startswith("C"):
            try:
                group["name"] = self._line_api.get_group_summary(group_id).group_name
            except ApiException:
                logger.warning("Failed to get the group name: %s", group_id)
        if user_id and user_id not in group["realUserIds"]:
            group["realUserIds"].append(user_id)
        store.save_group({**group, "lastSeenAt": store.now_ms()})

    def send(self, group_id: str, user_id: str, action: dict) -> dict:
        """架空ユーザーとして操作し、その操作と Bot の返信をグループに push する。"""
        self.require_allowed(group_id)
        user = store.find_user(user_id)
        if user is None or user["groupId"] != group_id:
            raise PlaygroundError(404, "Unknown playground user for this group")

        reply_token = REPLY_TOKEN_PREFIX + secrets.token_hex(16)
        event = {
            "mode": "active",
            "timestamp": store.now_ms(),
            "webhookEventId": f"playground-{secrets.token_hex(8)}",
            "deliveryContext": {"isRedelivery": False},
            "replyToken": reply_token,
            **_event_of(group_id, user_id, action),
        }
        text = _action_text(action)
        store.append_log(
            group_id,
            {"kind": "fictional", "userId": user_id, "name": user["name"], "text": text},
        )

        # 本物の webhook と同じ入口に渡し、署名の検証から先をすべて通す
        body = json.dumps({"destination": "U" + "0" * 32, "events": [event]})
        self._line_api.start_capture(reply_token)
        try:
            self._webhook_handler.handle(body, _sign(body))
        finally:
            messages = self._line_api.finish_capture(reply_token)
        replies = [m.to_dict() for m in messages]
        if replies:
            store.append_log(group_id, {"kind": "bot", "replyTo": user_id, "messages": replies})

        echo = (
            f"🧪{user['name']}がグループに参加しました"
            if action["type"] == "memberJoined"
            else f"🧪{user['name']}: {text}"
        )
        # Quick Reply は残す。最新のメッセージにだけ表示されるグループ全員向けのボタンのため
        to_push = [TextMessage(text=echo[:_MAX_TEXT_LENGTH]), *messages]
        chunks = [
            to_push[i : i + _MAX_MESSAGES_PER_PUSH]
            for i in range(0, len(to_push), _MAX_MESSAGES_PER_PUSH)
        ]
        try:
            for chunk in chunks:
                self._line_api.push_message(PushMessageRequest(to=group_id, messages=chunk))
        except ApiException as err:
            logger.exception("Failed to push the playground messages")
            raise PlaygroundError(
                502, f"操作は処理しましたが、グループへの送信に失敗しました(LINE: {err.status})",
            ) from err
        return {"replies": replies, "pushes": len(chunks)}
