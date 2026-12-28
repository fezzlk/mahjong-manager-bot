"""代理送信プラグイン: 架空の参加者の操作が、本物の webhook と同じ経路で処理される"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from linebot.v3.messaging import ApiException

import env_var
from messaging_api_setting import line_bot_api
from playground import api
from playground.line_api import PlaygroundMessagingApi
from repositories import user_repository

TOKEN = "test-token"


@pytest.fixture
def group(line, monkeypatch):
    """プラグインが有効で、許可されたテスト用グループ。"""
    wrapper = PlaygroundMessagingApi(line)
    for name in ("reply_message", "get_profile", "get_group_member_profile"):
        monkeypatch.setattr(line_bot_api, name, getattr(wrapper, name))
    monkeypatch.setattr(api.service, "_line_api", wrapper)
    monkeypatch.setattr(api.service, "_recorded", set())
    monkeypatch.setattr(env_var, "PLAYGROUND_TOKEN", TOKEN)
    monkeypatch.setattr(env_var, "PLAYGROUND_ENABLED", True)
    talk = line.invite("テスト用グループ")
    monkeypatch.setattr(env_var, "PLAYGROUND_ALLOWED_GROUPS", frozenset([talk.group_id]))
    return talk


class Controller:
    def __init__(self, line, group_id):
        self.line = line
        self.group_id = group_id

    def call(self, method, path, body=None, token=TOKEN):
        return self.line.client.open(
            f"/playground{path}", method=method, json=body,
            headers={"Authorization": f"Bearer {token}"},
        )

    def add_user(self, name):
        res = self.call("POST", f"/groups/{self.group_id}/users", {"name": name})
        assert res.status_code == 200
        return res.json["userId"]

    def act(self, user_id, **action):
        """操作し、グループに届いた push の一覧を返す。"""
        self.line.pushes.clear()
        body = {"groupId": self.group_id, "userId": user_id, "action": action}
        res = self.call("POST", "/send", body)
        assert res.status_code == 200, res.json
        assert all(to == self.group_id for to, _ in self.line.pushes)
        assert res.json["pushes"] == len(self.line.pushes)
        return [messages for _, messages in self.line.pushes]

    def log(self):
        return self.call("GET", f"/groups/{self.group_id}/messages").json["messages"]


@pytest.fixture
def controller(line, group):
    return Controller(line, group.group_id)



def test_disabled_plugin_is_hidden(line):
    assert env_var.PLAYGROUND_ENABLED is False
    assert not isinstance(line_bot_api, PlaygroundMessagingApi)
    res = line.client.get("/playground/info", headers={"Authorization": "Bearer "})
    assert res.status_code == 404


def test_server_starts_with_the_plugin_enabled():
    """有効化は起動時に決まるため、別プロセスで起動して確かめる。"""
    code = (
        "import server; from messaging_api_setting import line_bot_api;"
        "c = server.app.test_client();"
        "r = c.get('/playground/info', headers={'Authorization': 'Bearer t'});"
        "print(type(line_bot_api).__name__, r.status_code)"
    )
    env = {**os.environ, "PLAYGROUND_ENABLED": "true", "PLAYGROUND_TOKEN": "t"}
    src = Path(__file__).parents[2] / "src"
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=src, env=env, capture_output=True, text=True, check=False,
    )
    assert result.stdout.split() == ["PlaygroundMessagingApi", "200"], result.stderr


@pytest.mark.parametrize("token", ["", "wrong", TOKEN + "x"])
def test_wrong_token_is_rejected(controller, token):
    assert controller.call("GET", "/info", token=token).status_code == 401


def test_info(controller):
    assert controller.call("GET", "/info").json == {"protocol": 1, "bot": "mahjong-manager-bot"}


def test_four_players_settle_with_one_real_user(line, group, controller):
    """本物の1人と架空の3人で、入力から精算まで進める。"""
    real = line.follow("本人")
    fictional = [controller.add_user(n) for n in ("Bさん", "Cさん", "Dさん")]

    group.say(real, "_start")
    start = next(e for e in controller.log()[::-1] if e["kind"] == "bot")["messages"]
    # 本物のユーザーに出たボタンを、架空の参加者が押す
    pressed = group.button("結果を入力")
    assert "結果を入力" in str(start)
    controller.act(fictional[0], type="postback", data=pressed.data, displayText="結果を入力")

    group.say(real, "40000")
    pushes = []
    for user_id, points in zip(fictional, ("30000", "20000", "10000")):
        pushes = controller.act(user_id, type="text", text=points)
    # 精算の返信は5通あり、代理表示と合わせると push 1回の上限(5通)を超える
    assert [len(messages) for messages in pushes] == [5, 1]
    assert pushes[0][0]["text"] == "🧪Dさん: 10000"
    assert pushes[0][1]["text"] == "本人: 40000\nBさん: 30000\nCさん: 20000\nDさん: 10000"
    menu = pushes[1][0]["template"]
    assert menu["title"] == "半荘を登録しました"
    assert [action["label"] for action in menu["actions"]] == [
        "次の半荘を入力", "途中経過を確認", "登録した半荘を修正(Web)", "精算",
    ]
    assert menu["actions"][2]["type"] == "uri"


def test_fictional_users_are_registered_with_their_names(line, group, controller):
    users = [controller.add_user(name) for name in ("東田", "南野", "西川", "北村")]
    controller.act(users[0], type="postback", data="_input")
    for user, score in zip(users, ("40000", "30000", "20000", "10000")):
        controller.act(user, type="text", text=score)

    names = [user_repository.find_one_by_line_user_id(u).line_user_name for u in users]
    assert names == ["東田", "南野", "西川", "北村"]


def test_log_keeps_order_and_buttons(line, group, controller):
    real = line.follow("本人")
    user_id = controller.add_user("Bさん")
    group.say(real, "_start")
    controller.act(user_id, type="text", text="_start")

    log = controller.log()
    assert [e["kind"] for e in log] == ["real", "bot", "fictional", "bot"]
    assert log[0]["text"] == "_start"
    assert log[1]["replyTo"] == real
    assert log[1]["messages"] == group.last
    assert log[2]["name"] == "Bさん"
    assert log[3]["replyTo"] == user_id
    limited = controller.call("GET", f"/groups/{group.group_id}/messages?limit=1").json
    assert limited["messages"] == log[-1:]


def test_ignored_message_is_echoed_only(controller):
    user_id = controller.add_user("Bさん")
    for action, echo in (
        ({"type": "text", "text": "こんにちは"}, "🧪Bさん: こんにちは"),
        ({"type": "image", "base64": "AA=="}, "🧪Bさん: ［画像を送信］"),
        ({"type": "memberJoined"}, "🧪Bさんがグループに参加しました"),
    ):
        assert controller.act(user_id, **action) == [[{"type": "text", "text": echo}]]


def test_groups_and_real_members_are_remembered(line, group, controller):
    real = line.follow("本人")
    other = line.invite("別のグループ")
    other.say(real, "こんにちは")
    group.say(real, "こんにちは")

    found = {g["groupId"]: g for g in controller.call("GET", "/groups").json["groups"]}
    assert found[group.group_id]["name"] == "テスト用グループ"
    assert found[group.group_id]["realUserIds"] == [real]
    assert found[group.group_id]["allowed"] is True
    assert found[other.group_id]["allowed"] is False
    path = f"/groups/{other.group_id}"
    assert controller.call("GET", f"{path}/messages").status_code == 403
    assert controller.call("POST", f"{path}/users", {"name": "X"}).status_code == 403


def test_overlapping_first_messages_keep_both_members(line, group, controller, monkeypatch):
    """1人目の記録の途中に2人目の記録が割り込んでも、どちらも残る。"""
    first, second = line.follow("本人"), line.follow("友人")
    has_name = api.store.has_group_name

    def interrupted(group_id):
        result = has_name(group_id)
        api.store.record_group(group_id, second, None)
        return result

    monkeypatch.setattr(api.store, "has_group_name", interrupted)
    group.say(first, "こんにちは")

    found = controller.call("GET", "/groups").json["groups"]
    assert len(found) == 1
    assert sorted(found[0]["realUserIds"]) == sorted([first, second])
    assert found[0]["name"] == "テスト用グループ"


def test_rename_user(controller):
    user_id = controller.add_user("Bさん")
    path = f"/groups/{controller.group_id}/users"
    assert controller.call("PATCH", f"{path}/{user_id}", {"name": "太郎"}).json["name"] == "太郎"
    assert controller.call("GET", path).json["users"] == [
        {"userId": user_id, "groupId": controller.group_id, "name": "太郎"},
    ]
    assert controller.call("PATCH", f"{path}/Uplaygroundx", {"name": "太郎"}).status_code == 404
    assert len(user_id) == 33


@pytest.mark.parametrize(
    "action",
    [None, {}, {"type": "x"}, {"type": []}, {"type": "text", "text": ""}, {"type": "postback"}],
)
def test_invalid_action_is_rejected(controller, action):
    user_id = controller.add_user("Bさん")
    body = {"groupId": controller.group_id, "userId": user_id, "action": action}
    assert controller.call("POST", "/send", body).status_code == 400


def test_unknown_user_and_group_are_rejected(controller):
    action = {"type": "text", "text": "a"}
    body = {"groupId": controller.group_id, "userId": "Uplaygroundx", "action": action}
    assert controller.call("POST", "/send", body).status_code == 404
    body["groupId"] = "Cother"
    assert controller.call("POST", "/send", body).status_code == 403


def test_push_failure_is_reported(controller, line, monkeypatch):
    user_id = controller.add_user("Bさん")

    def fail(_request):
        raise ApiException(status=429)

    monkeypatch.setattr(line, "push_message", fail)
    body = {
        "groupId": controller.group_id, "userId": user_id,
        "action": {"type": "text", "text": "a"},
    }
    res = controller.call("POST", "/send", body)
    assert res.status_code == 502
    assert "429" in res.json["error"]


def test_recording_failure_does_not_break_the_bot(line, group, controller, monkeypatch):
    real = line.follow("本人")

    def fail(*_args):
        raise RuntimeError

    monkeypatch.setattr(api.store, "append_log", fail)
    assert group.say(real, "_start") is not None
    assert group.last
