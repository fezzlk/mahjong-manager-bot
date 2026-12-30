"""作成日時と ID による、同時追加・削除でずれない履歴カーソル。"""

import base64
import binascii
import json
from datetime import datetime

from bson.errors import InvalidId
from bson.objectid import ObjectId


def encode_match_cursor(match):
    value = json.dumps([match.created_at.isoformat(), str(match._id)])
    return base64.urlsafe_b64encode(value.encode()).decode()


def match_page_args(args):
    limit = int(args.get("limit", "20"))
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    cursor = args.get("cursor")
    if cursor is None:
        return limit, {}
    if not cursor or len(cursor) > 256:
        raise ValueError("invalid cursor")
    try:
        value = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
    except (ValueError, TypeError, binascii.Error) as exc:
        raise ValueError("invalid cursor") from exc
    if not isinstance(value, list) or len(value) != 2 or not all(isinstance(v, str) for v in value):
        raise ValueError("invalid cursor")
    try:
        date, identity = value
        date = datetime.fromisoformat(date)
        identity = ObjectId(identity)
    except (ValueError, TypeError, InvalidId) as exc:
        raise ValueError("invalid cursor") from exc
    if date.tzinfo is not None:
        raise ValueError("invalid cursor")
    return limit, {"$or": [
        {"created_at": {"$lt": date}},
        {"created_at": date, "_id": {"$lt": identity}},
    ]}
