"""LINEのトークを模擬し、利用者と同じボタン操作で /callback を叩くためのヘルパー。

LINEへの送信だけを差し替え、署名検証・ルーティング・DB・画像生成は本物を通す。
ボタンは「Botが実際に返信に付けたもの」しか押せないため、postback の文字列を
テストに直接書かずに導線そのものを検証できる。
"""
import base64
import hashlib
import hmac
import itertools
import json
import re
from types import SimpleNamespace

from linebot.v3.messaging.exceptions import ApiException

import env_var

_event_ids = itertools.count(1)
BOT_USER_ID = "U" + "0" * 32


class Button:
    def __init__(self, action: dict):
        self.label = action["label"]
        self.data = action.get("data")
        self.uri = action.get("uri")
        self.display_text = action.get("displayText")

    def __repr__(self):  # noqa: D105
        return f"<{self.label}: {self.data}>"


class LineServer:
    """LINEプラットフォームの代わり。利用者・グループの情報と、Botの送信内容を持つ。"""

    def __init__(self, client):
        self.client = client
        self.names = {}
        self.group_names = {}
        self.not_friends = set()  # Botを友だち追加していない人。グループ経由でだけ名前が分かる
        self.replies = []
        self.pushes = []

    # --- Bot から呼ばれる Messaging API ---
    def reply_message(self, request):
        self.replies.append(_validated(request.to_dict()["messages"]))

    def push_message(self, request):
        body = request.to_dict()
        self.pushes.append((body["to"], _validated(body["messages"])))

    def get_profile(self, user_id):
        if user_id in self.not_friends:
            raise ApiException(status=404, reason="Not found")
        return self.get_group_member_profile(None, user_id)

    def get_group_member_profile(self, group_id, user_id):
        return SimpleNamespace(
            display_name=self.names[user_id], user_id=user_id, picture_url=None,
        )

    def get_group_summary(self, group_id):
        return SimpleNamespace(
            group_id=group_id, group_name=self.group_names[group_id], picture_url=None,
        )

    # --- 利用者側の操作 ---
    def follow(self, name: str) -> str:
        """Botを友だち追加し、LINEユーザーIDを返す。"""
        user_id = f"U{len(self.names) + 1:032x}"
        self.names[user_id] = name
        reply = self.direct(user_id).send(
            user_id, {"type": "follow", "follow": {"isUnblocked": False}},
        )
        assert name in reply
        return user_id

    def stranger(self, name: str) -> str:
        """Botを友だち追加しないままグループにいる人の、LINEユーザーIDを返す。"""
        user_id = f"U{len(self.names) + 1:032x}"
        self.names[user_id] = name
        self.not_friends.add(user_id)
        return user_id

    def direct(self, user_id: str) -> "LineTalk":
        return LineTalk(self, user_id=user_id)

    def invite(self, group_name: str) -> "LineTalk":
        """Botをグループに招待する。"""
        group_id = f"C{len(self.group_names) + 1:032x}"
        self.group_names[group_id] = group_name
        talk = LineTalk(self, group_id=group_id)
        talk.send(None, {"type": "join"})
        return talk

    def post(self, event: dict) -> list:
        """イベントを署名付きで送り、Botの返信(メッセージの一覧)を返す。"""
        body = json.dumps({"destination": BOT_USER_ID, "events": [event]}).encode()
        signature = base64.b64encode(
            hmac.new(env_var.YOUR_CHANNEL_SECRET.encode(), body, hashlib.sha256).digest(),
        ).decode()
        self.replies.clear()
        self.pushes.clear()
        response = self.client.post(
            "/callback",
            data=body,
            headers={"X-Line-Signature": signature, "Content-Type": "application/json"},
        )
        assert response.status_code == 200
        # 例外は handle_event が握りつぶして管理者へ push するため、ここで検出する
        assert self.pushes == [], self.pushes
        assert len(self.replies) <= 1
        return self.replies[0] if self.replies else []


class LineTalk:
    """1つのトークルーム。会話履歴に残るボタンと、最後の返信だけに出る Quick Reply を区別する。"""

    def __init__(self, server: LineServer, user_id=None, group_id=None):
        self.server = server
        self.user_id = user_id
        self.group_id = group_id
        self.last = []
        self.history_buttons = []

    # --- 操作 ---
    def say(self, user_id: str, text: str, mention=None, mention_bot=False) -> str:
        message = {"type": "text", "id": "1", "text": text, "quoteToken": "q"}
        if mention or mention_bot:
            target = {"index": 0, "length": len(text.split(maxsplit=1)[0]), "type": "user"}
            # 本物と同じく、Bot へのメンションにも Bot の ID を入れる
            target.update({"userId": mention or BOT_USER_ID, "isSelf": mention_bot})
            message["mention"] = {"mentionees": [target]}
        return self.send(user_id, {"type": "message", "message": message})

    def tap(self, user_id: str, label: str) -> str:
        """今見えているボタンを押す。同じ名前のボタンがあれば新しいものを押す。"""
        return self.press(user_id, self.button(label))

    def press(self, user_id: str, button: Button) -> str:
        """取っておいたボタンを押す(会話履歴に残った古いボタンの確認用)。"""
        assert button.data is not None, "Webボタンはブラウザで開いてください"
        return self.send(user_id, {"type": "postback", "postback": {"data": button.data}})

    def send(self, user_id, event: dict) -> str:
        source = (
            {"type": "group", "groupId": self.group_id}
            if self.group_id
            else {"type": "user"}
        )
        if user_id:
            source["userId"] = user_id
        n = next(_event_ids)
        self.last = self.server.post({
            "mode": "active",
            "timestamp": 1700000000000 + n,
            "webhookEventId": f"{n:026d}",
            "deliveryContext": {"isRedelivery": False},
            "replyToken": f"token{n}",
            "source": source,
            **event,
        })
        for message in self.last:
            self.history_buttons += _message_buttons(message)
        return self.text

    # --- 見えているもの ---
    @property
    def text(self) -> str:
        return "\n".join(m["text"] for m in self.last if m["type"] == "text")

    @property
    def images(self) -> list:
        return [m["originalContentUrl"] for m in self.last if m["type"] == "image"]

    @property
    def quick_replies(self) -> list:
        """Quick Reply。LINEと同じく、最後のメッセージに付いたものだけが見える。"""
        return _quick_replies(self.last[-1]) if self.last else []

    @property
    def labels(self) -> list:
        """直前の返信で見えているボタンの名前。"""
        shown = [b for m in self.last for b in _message_buttons(m)]
        return [b.label for b in shown + self.quick_replies]

    def button(self, label: str) -> Button:
        for b in self.quick_replies + self.history_buttons[::-1]:
            if b.label == label:
                return b
        raise AssertionError(f"ボタン「{label}」がありません。表示中: {self.labels}")


def _quick_replies(message: dict) -> list:
    return [Button(i["action"]) for i in (message.get("quickReply") or {}).get("items", [])]


def _message_buttons(message: dict) -> list:
    if message["type"] == "template":
        return [Button(a) for a in message["template"]["actions"]]
    if message["type"] == "flex":
        return [Button(c["action"]) for c in _flex_nodes(message["contents"]) if c["type"] == "button"]
    return []


def _flex_nodes(node):
    if isinstance(node, list):
        for child in node:
            yield from _flex_nodes(child)
    elif isinstance(node, dict):
        if "type" in node:
            yield node
        for key in ("contents", "header", "hero", "body", "footer"):
            yield from _flex_nodes(node.get(key))


def _validated(messages: list) -> list:
    """LINEが400で拒否する、または利用者に見えなくなる返信を検出する。"""
    assert 1 <= len(messages) <= 5, f"1回の返信は5通まで: {len(messages)}通"
    for i, m in enumerate(messages):
        if m["type"] == "text":
            assert 1 <= len(m["text"]) <= 5000
        elif m["type"] == "image":
            assert re.match(r"https?://\S+$", m["originalContentUrl"]), m
        elif m["type"] == "template":
            t = m["template"]
            assert len(t["title"]) <= 40, t["title"]
            assert 1 <= len(t["text"]) <= 60, t["text"]
            assert 1 <= len(t["actions"]) <= 4
        elif m["type"] == "flex":
            assert m["contents"]["type"] == "carousel"
            assert 1 <= len(m["contents"]["contents"]) <= 12

        quick = _quick_replies(m)
        assert len(quick) <= 13
        assert not quick or i == len(messages) - 1, "最後以外のメッセージのQuick Replyは表示されない"
        for b in _message_buttons(m) + quick:
            assert 1 <= len(b.label) <= 20, b
            if b.uri is not None:
                assert re.match(r"https?://\S+$", b.uri), b
            else:
                assert b.data is not None, b
                assert 1 <= len(b.data) <= 300, b
            assert b.display_text is None or 1 <= len(b.display_text) <= 300, b
    return messages
