"""line-bot-playground のコントローラーから呼ばれる API

約束事: https://github.com/fezzlk/line-bot-playground/blob/main/docs/protocol.md
"""

import hashlib
import hmac

from flask import Blueprint, jsonify, request

import env_var
from domain_service.user_service import _cached_get_profile_name
from handle_event import handler
from messaging_api_setting import line_bot_api
from playground import store
from playground.service import PlaygroundError, PlaygroundService

PROTOCOL_VERSION = 1

playground_blueprint = Blueprint("playground_blueprint", __name__, url_prefix="/playground")
service = PlaygroundService(line_bot_api, handler)


@playground_blueprint.before_request
def _authorize():
    if not env_var.PLAYGROUND_ENABLED:
        raise PlaygroundError(404, "Not found")
    given = request.headers.get("Authorization", "").removeprefix("Bearer ")
    # 長さの違いも時間に表れないよう、ハッシュ同士を比べる
    digests = [hashlib.sha256(t.encode()).digest() for t in (given, env_var.PLAYGROUND_TOKEN)]
    if not hmac.compare_digest(*digests):
        raise PlaygroundError(401, "Invalid playground token")


@playground_blueprint.errorhandler(PlaygroundError)
def _on_error(err: PlaygroundError):
    return jsonify({"error": str(err)}), err.status


def _json_body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise PlaygroundError(400, "Invalid JSON body")
    return body


def _required_str(body: dict, key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise PlaygroundError(400, f"{key} is required")
    return value


def _parse_action(raw) -> dict:
    action = raw if isinstance(raw, dict) else {}
    required = {"text": "text", "image": "base64", "postback": "data", "memberJoined": None}
    kind = action.get("type")
    if not isinstance(kind, str) or kind not in required:
        raise PlaygroundError(400, "Invalid action")
    if required[kind]:
        _required_str(action, required[kind])
    return action


@playground_blueprint.get("/info")
def info():
    return jsonify({"protocol": PROTOCOL_VERSION, "bot": "mahjong-manager-bot"})


@playground_blueprint.get("/groups")
def groups():
    return jsonify({"groups": service.list_groups()})


@playground_blueprint.get("/groups/<group_id>/users")
def users(group_id: str):
    return jsonify({"users": store.list_users(group_id)})


@playground_blueprint.post("/groups/<group_id>/users")
def add_user(group_id: str):
    service.require_allowed(group_id)
    return jsonify(store.add_user(group_id, _required_str(_json_body(), "name").strip()))


@playground_blueprint.patch("/groups/<group_id>/users/<user_id>")
def rename_user(group_id: str, user_id: str):
    name = _required_str(_json_body(), "name").strip()
    user = store.find_user(user_id)
    if user is None or user["groupId"] != group_id:
        raise PlaygroundError(404, "Unknown playground user")
    store.rename_user(user_id, name)
    _cached_get_profile_name.cache_clear()
    return jsonify({**user, "name": name})


@playground_blueprint.get("/groups/<group_id>/messages")
def messages(group_id: str):
    service.require_allowed(group_id)
    limit = min(max(request.args.get("limit", 30, type=int), 1), 100)
    return jsonify({"messages": store.list_log(group_id, limit)})


@playground_blueprint.post("/send")
def send():
    body = _json_body()
    return jsonify(
        service.send(
            _required_str(body, "groupId"),
            _required_str(body, "userId"),
            _parse_action(body.get("action")),
        ),
    )
