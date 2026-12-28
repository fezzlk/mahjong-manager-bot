# Auth
import logging
import re

import requests
from authlib.integrations.base_client import OAuthError
from flask import (
    Blueprint,
    abort,
    jsonify,
    make_response,
    redirect,
    request,
    session,
    url_for,
)
from flask_jwt_extended import create_access_token
from linebot.v3.webhook import WebhookHandler

import env_var
from extensions import limiter
from oauth_client import oauth
from repositories import user_repository, web_user_repository

logger = logging.getLogger(__name__)

handler = WebhookHandler(env_var.YOUR_CHANNEL_SECRET)
auth_blueprint = Blueprint("auth_blueprint", __name__, url_prefix="/auth")


@auth_blueprint.route("/login", methods=["POST"])
@limiter.limit("10/minute")
def api_login():
    # 本番環境ではパスワード認証なし /auth/login を無効化（LINE Login のみ使用）
    if env_var.FLASK_ENV == "production":
        abort(404)
    body = request.get_json(silent=True) or {}
    user_id = body.get("user_id")
    if not user_id:
        return make_response(jsonify({"error": "user_id is required"}), 400)
    try:
        access_token = authenticate(line_user_id=user_id)
    except ValueError:
        return make_response(jsonify({"error": "Unauthorized"}), 401)
    return make_response(jsonify({"access_token": access_token}), 200)


def authenticate(line_user_id: str) -> str:
    users = user_repository.find({"line_user_id": line_user_id})
    if len(users) == 0:
        raise ValueError("ユーザーがいないか、複数存在します。")
    return create_access_token(identity=users[0].line_user_id)


# セッションに残すログイン途中の state の数。Cookie の上限(約4KB)を超えると
# ブラウザに捨てられてログインできなくなるため、古いものから消す。
_MAX_PENDING_LOGINS = 3


def _start_line_login(**params):
    """ログイン途中の state をセッションに保存し、LINE の認可URLへのリダイレクトを返す。"""
    # 直接LINEアプリを開くURL・通常転送のどちらでも、半荘編集への戻り先を保つ。
    next_path = request.args.get("next")
    if next_path is not None:
        session["next_page_url"] = next_path if re.fullmatch(
            r"/groups/[a-f0-9]{24}/matches/[a-f0-9]{24}(?:\?edit_hanchan=[a-f0-9]{24})?",
            next_path,
        ) else "/"
    pending = sorted(
        (key for key in session if key.startswith("_state_line_")),
        key=lambda key: session[key].get("exp", 0),
        reverse=True,
    )
    for key in pending[_MAX_PENDING_LOGINS - 1:]:
        session.pop(key)
    redirect_uri = url_for("auth_blueprint.line_authorize", _external=True)
    return oauth.create_client("line").authorize_redirect(redirect_uri, **params)


@auth_blueprint.route("/line/url")
def line_login_url():
    """ログインボタンに直接入れる認可URLを返す。

    iPhone では、自サイトからの転送や JavaScript での移動を挟むと LINE アプリが
    起動しないことがある。利用者が認可URLそのものをタップできるようにする。
    """
    response = jsonify({"url": _start_line_login().location})
    response.headers["Cache-Control"] = "no-store"
    return response


@auth_blueprint.route("/line/login")
@limiter.limit("10/minute")
def line_login():
    # web=1: LINE アプリを起動せず、ブラウザの中でメールアドレスか QR コードで入る
    if request.args.get("web") == "1":
        return _start_line_login(disable_auto_login="true")
    return _start_line_login()


@auth_blueprint.route("/line/authorize")
@limiter.limit("10/minute")
def line_authorize():
    line = oauth.create_client("line")
    try:
        token = line.authorize_access_token()
    except OAuthError as e:
        # LINE アプリでの自動ログインに失敗したときや、別のブラウザへ戻ったときは
        # state が一致しない。キャンセルも含め、ログイン画面でやり直してもらう。
        logger.warning("LINE login failed: %r", e.error)
        return redirect("/login?error=line")

    # LINE Profile API でユーザー情報取得
    resp = requests.get(
        "https://api.line.me/v2/profile",
        headers={"Authorization": f"Bearer {token['access_token']}"},
        timeout=10,
    )
    resp.raise_for_status()
    profile = resp.json()
    line_user_id = profile["userId"]
    display_name = profile.get("displayName", "")

    # 初回ログインならその場でアカウントを作り、そのままログインする
    web_user = web_user_repository.find_or_create_by_line_user_id(
        line_user_id, display_name,
    )
    session["access_token"] = token["access_token"]
    # ObjectId のままではセッション(JSON)に保存できない
    session["login_user_id"] = str(web_user._id)

    # JWT を発行してフロントエンドへ渡す。ブラウザ履歴・Referrer・アクセスログへの
    # 平文JWT漏洩を避けるため、URLクエリではなく短命(60秒)のhttpOnly Cookieで
    # 一度だけ橋渡しする。SPA は起動時に GET /api/v1/auth/exchange でこの
    # Cookie を読み取り、以後は通常どおり Authorization ヘッダーで認証する。
    jwt_token = create_access_token(identity=str(web_user._id))
    redirect_to = session.pop("next_page_url", "/")
    response = make_response(redirect(redirect_to))
    response.set_cookie(
        "pending_token",
        jwt_token,
        max_age=60,
        httponly=True,
        secure=env_var.FLASK_ENV == "production",
        samesite="Lax",
    )
    return response
