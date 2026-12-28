import logging
from datetime import datetime, timedelta

from pymongo.errors import DuplicateKeyError

from mongo_client import webhook_events_collection

logger = logging.getLogger(__name__)

# 再送の間隔と回数は LINE が公開していないため、余裕を持って残す
_KEEP = timedelta(days=7)


class WebhookEventRepository:

    def claim(self, webhook_event_id: str) -> bool:
        """このイベントを自分が処理してよいか。同時に2つ届いても、True になるのは1つだけ。"""
        now = datetime.now()
        try:
            webhook_events_collection.insert_one({"_id": webhook_event_id, "created_at": now})
        except DuplicateKeyError:
            return False
        try:
            webhook_events_collection.delete_many({"created_at": {"$lt": now - _KEEP}})
        except Exception:
            # 片付けは次のイベントでもう一度試すので、処理は止めない
            logger.exception("古いイベントの番号を消せませんでした")
        return True
