"""LINEログインの開始からコールバックまでを、LINE側の応答だけ差し替えて通す。"""

import json
from urllib.parse import parse_qs, urlparse

import jwt
import requests

import server
from domain_model.entities.web_user import WebUser
from mongo_client import web_users_collection
from repositories import web_user_repository

LINE_USER_ID = "U_line_login_0001"


def _fake_line(mocker):
    """LINEのトークン・プロフィールAPIの代わり。openid を要求されたら id_token も返す。"""
    asked = {}

    def send(self, request, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "application/json"
        response.request = request
        response.url = request.url
        if request.url.startswith("https://api.line.me/oauth2/v2.1/token"):
            body = {"access_token": "line-token", "token_type": "Bearer", "expires_in": 3600}
            if "openid" in asked["scope"]:
                body["id_token"] = jwt.encode(
                    {
                        "iss": "https://access.line.me",
                        "sub": LINE_USER_ID,
                        "aud": asked["client_id"],
                        "exp": 4102444800,
                        "iat": 1700000000,
                        "nonce": asked["nonce"],
                    },
                    "line-channel-secret-0123456789abcdef",
                    algorithm="HS256",
                )
        elif request.url == "https://api.line.me/v2/profile":
            assert request.headers["Authorization"] == "Bearer line-token"
            body = {"userId": LINE_USER_ID, "displayName": "太郎"}
        else:
            raise AssertionError(f"unexpected request: {request.url}")
        response._content = json.dumps(body).encode()
        return response

    mocker.patch("requests.Session.send", send)
    return asked


def _login(client, asked):
    location = client.get("/auth/line/login").headers["Location"]
    assert location.startswith("https://access.line.me/oauth2/v2.1/authorize?")
    query = {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}
    asked.update(scope=query["scope"], client_id=query.get("client_id"), nonce=query.get("nonce"))
    assert "profile" in query["scope"].split()
    return client.get(f"/auth/line/authorize?code=abc&state={query['state']}")


def test_registered_user_can_log_in_and_call_api(mocker):
    web_user_repository.create(
        WebUser(user_code="line-login@example.com", name="太郎", linked_line_user_id=LINE_USER_ID),
    )
    asked = _fake_line(mocker)
    client = server.app.test_client()

    response = _login(client, asked)

    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    token = client.get("/api/v1/auth/exchange").get_json()["access_token"]
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200

    # 旧画面(セッション認証)もログイン済みとして扱われる
    mocker.patch("use_cases.web.view_user_info_use_case.line_bot_api")
    assert client.get("/web_user/me").status_code == 200


def _me(client):
    token = client.get("/api/v1/auth/exchange").get_json()["access_token"]
    return client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).get_json()


def test_first_login_registers_and_logs_in_without_extra_step(mocker):
    asked = _fake_line(mocker)
    client = server.app.test_client()

    response = _login(client, asked)

    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    me = _me(client)
    assert me["name"] == "太郎"
    assert me["line_user_id"] == LINE_USER_ID
    assert "email" not in me


def test_login_again_uses_the_same_account(mocker):
    asked = _fake_line(mocker)
    ids = []
    for _ in range(2):
        client = server.app.test_client()
        _login(client, asked)
        ids.append(_me(client)["id"])

    assert ids[0] == ids[1]
    assert len(web_user_repository.find({"linked_line_user_id": LINE_USER_ID})) == 1


def test_account_registered_with_email_is_kept(mocker):
    """以前の登録画面で作ったアカウント(user_code と email がメールアドレス)を使い続ける。"""
    created_id = web_users_collection.insert_one({
        "user_code": "old@example.com", "email": "old@example.com",
        "name": "旧登録", "linked_line_user_id": LINE_USER_ID,
    }).inserted_id
    client = server.app.test_client()

    _login(client, _fake_line(mocker))

    me = _me(client)
    assert (me["id"], me["name"]) == (str(created_id), "旧登録")
    assert len(web_user_repository.find({"linked_line_user_id": LINE_USER_ID})) == 1


def test_registration_page_is_gone():
    # 画面をビルド済みの環境では、未知の URL への GET は SPA のトップ画面を返す
    assert "/web_user/register" not in [r.rule for r in server.app.url_map.iter_rules()]


def test_callback_url_is_https_behind_cloud_run():
    """Cloud Run は TLS を終端して http で渡す。http の戻り先は LINE に 400 で拒否される。"""
    response = server.app.test_client().get(
        "/auth/line/login",
        base_url="http://app.example.com",
        headers={"X-Forwarded-Proto": "https"},
    )

    query = parse_qs(urlparse(response.headers["Location"]).query)
    assert query["redirect_uri"] == ["https://app.example.com/auth/line/authorize"]
