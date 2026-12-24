"""代理送信プラグインが覚えておく、グループ・架空ユーザー・会話の記録"""

import secrets
import time
from typing import List, Optional

import env_var
from mongo_client import mongo_client

_db = mongo_client[env_var.DATABASE_NAME]
_groups = _db.playground_groups
_users = _db.playground_users
_log = _db.playground_log

# 架空ユーザーの ID は LINE と同じ33文字で、必ずこの文字列で始まる
USER_ID_PREFIX = "Uplayground"


def now_ms() -> int:
    return int(time.time() * 1000)


def is_playground_user_id(user_id: str) -> bool:
    return user_id.startswith(USER_ID_PREFIX)


def find_group(group_id: str) -> Optional[dict]:
    return _groups.find_one({"groupId": group_id}, {"_id": 0})


def list_groups() -> List[dict]:
    return list(_groups.find({}, {"_id": 0}))


def save_group(group: dict) -> None:
    _groups.update_one({"groupId": group["groupId"]}, {"$set": group}, upsert=True)


def list_users(group_id: str) -> List[dict]:
    return list(_users.find({"groupId": group_id}, {"_id": 0}))


def find_user(user_id: str) -> Optional[dict]:
    return _users.find_one({"userId": user_id}, {"_id": 0})


def add_user(group_id: str, name: str) -> dict:
    user = {
        "userId": USER_ID_PREFIX + secrets.token_hex(11),
        "groupId": group_id,
        "name": name,
    }
    _users.insert_one(dict(user))
    return user


def rename_user(user_id: str, name: str) -> None:
    _users.update_one({"userId": user_id}, {"$set": {"name": name}})


def append_log(group_id: str, entry: dict) -> None:
    _log.insert_one({"groupId": group_id, "at": now_ms(), **entry})


def list_log(group_id: str, limit: int) -> List[dict]:
    """新しいものから limit 件を、古い順に返す。"""
    latest = _log.find({"groupId": group_id}, {"_id": 0, "groupId": 0})
    return list(latest.sort([("at", -1), ("_id", -1)]).limit(limit))[::-1]
