"""LINEログインの開始からコールバックまでを、LINE側の応答だけ差し替えて通す。"""

import json
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
import requests

import server
from domain_model.entities.web_user import WebUser
from extensions import limiter
from mongo_client import web_users_collection
from repositories import web_user_repository

LINE_USER_ID = "U_line_login_0001"


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    """ログインは1分10回まで。ほかのテストの回数を持ち越さない。"""
    limiter.reset()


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


def test_login_button_url_goes_straight_to_line(mocker):
    """IPhone で LINE アプリが起動するよう、転送を挟まない認可URLを画面に渡す。"""
    asked = _fake_line(mocker)
    client = server.app.test_client()

    response = client.get("/auth/line/url")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    url = response.get_json()["url"]
    assert url.startswith("https://access.line.me/oauth2/v2.1/authorize?")
    query = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert "disable_auto_login" not in query
    asked.update(scope=query["scope"])
    response = client.get(f"/auth/line/authorize?code=abc&state={query['state']}")
    assert response.headers["Location"] == "/"
    assert _me(client)["name"] == "太郎"


def test_web_login_does_not_open_line_app(mocker):
    asked = _fake_line(mocker)
    client = server.app.test_client()

    location = client.get("/auth/line/login?web=1").headers["Location"]

    query = {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}
    assert query["disable_auto_login"] == "true"
    asked.update(scope=query["scope"])
    response = client.get(f"/auth/line/authorize?code=abc&state={query['state']}")
    assert response.headers["Location"] == "/"
    assert _me(client)["name"] == "太郎"


@pytest.mark.parametrize("query", [
    "code=abc&state=other",  # 自動ログインの失敗、別のブラウザへ戻った
    "error=access_denied&state=other",  # 利用者がキャンセルした
    "",
])
def test_failed_login_returns_to_login_page(query):
    client = server.app.test_client()
    client.get("/auth/line/login")

    response = client.get(f"/auth/line/authorize?{query}")

    assert response.status_code == 302
    assert response.headers["Location"] == "/login?error=line"
    assert client.get("/api/v1/auth/exchange").status_code == 204


def test_reopening_login_page_keeps_cookie_small(mocker):
    """ログイン画面を何度開いても、Cookie の上限(4KB)を超えず、最新のURLで入れる。"""
    asked = _fake_line(mocker)
    client = server.app.test_client()

    for _ in range(30):
        response = client.get("/auth/line/url")
        assert len(response.headers["Set-Cookie"]) < 4000

    query = {k: v[0] for k, v in parse_qs(urlparse(response.get_json()["url"]).query).items()}
    asked.update(scope=query["scope"])
    response = client.get(f"/auth/line/authorize?code=abc&state={query['state']}")
    assert response.headers["Location"] == "/"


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


def test_login_from_old_page_returns_to_that_page(mocker):
    """未ログインで旧画面を開くと、今のログイン画面を経て、開こうとした画面へ戻る。"""
    asked = _fake_line(mocker)
    client = server.app.test_client()

    response = client.get("/web_user/me", follow_redirects=False)
    response = client.get(response.headers["Location"])
    assert response.headers["Location"] == "/login"

    query = {k: v[0] for k, v in parse_qs(urlparse(client.get("/auth/line/url").get_json()["url"]).query).items()}
    asked.update(scope=query["scope"])
    response = client.get(f"/auth/line/authorize?code=abc&state={query['state']}")
    assert urlparse(response.headers["Location"]).path == "/web_user/me"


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


@pytest.mark.parametrize(("entry", "web_login"), [
    ("/auth/line/login", False), ("/auth/line/url", False), ("/auth/line/login", True),
])
def test_hanchan_edit_link_returns_to_same_hanchan(mocker, entry, web_login):
    target = "/groups/000000000000000000000001/matches/000000000000000000000002?edit_hanchan=000000000000000000000003"
    asked = _fake_line(mocker)
    client = server.app.test_client()
    params = {"next": target}
    if web_login:
        params["web"] = "1"
    response = client.get(entry, query_string=params)
    url = response.get_json()["url"] if entry.endswith("/url") else response.headers["Location"]
    query = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    asked.update(scope=query["scope"])
    if web_login:
        assert query["disable_auto_login"] == "true"
    response = client.get(f"/auth/line/authorize?code=abc&state={query['state']}")
    assert response.headers["Location"] == target
    assert _me(client)["name"] == "太郎"
    with client.session_transaction() as session:
        assert "next_page_url" not in session


@pytest.mark.parametrize("entry", ["/auth/line/login", "/auth/line/url"])
def test_hanchan_login_rejects_external_redirect(entry):
    client = server.app.test_client()
    for target in ["https://example.invalid", "//example.invalid", "/\\example.invalid", "/groups/not-an-id/matches/not-an-id"]:
        client.get(entry, query_string={"next": target})
        with client.session_transaction() as session:
            assert session["next_page_url"] == "/"
