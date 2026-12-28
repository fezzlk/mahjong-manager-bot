"""フリー専用の保存先。すべての読み書きを本人IDで絞る。"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from pymongo import ReturnDocument

from mongo_client import db_name, mongo_client


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class FreePlayRepository:
    @property
    def rules(self):
        return mongo_client[db_name].free_play_rules

    @property
    def records(self):
        return mongo_client[db_name].free_play_records

    @property
    def sessions(self):
        return mongo_client[db_name].free_play_sessions

    def list_rules(self, owner):
        return list(self.rules.find({"owner": owner, "is_deleted": {"$ne": True}}).sort("_id", 1))

    def get_rule(self, owner, rule_id):
        if not ObjectId.is_valid(rule_id):
            return None
        return self.rules.find_one({"_id": ObjectId(rule_id), "owner": owner, "is_deleted": {"$ne": True}})

    def save_rule(self, owner, token, rule):
        self.rules.update_one({"_id": ObjectId(token), "owner": owner}, {"$setOnInsert": {
            **rule, "owner": owner, "created_at": utcnow(),
        }}, upsert=True)

    def list_records(self, owner, from_dt=None, to_dt=None):
        query = {"owner": owner, "is_deleted": {"$ne": True}}
        if from_dt is not None or to_dt is not None:
            query["created_at"] = {}
            if from_dt is not None:
                query["created_at"]["$gte"] = from_dt
            if to_dt is not None:
                query["created_at"]["$lte"] = to_dt
        return list(self.records.find(query).sort([("created_at", 1), ("_id", 1)]))

    def save_record(self, owner, token, record):
        self.records.update_one({"_id": ObjectId(token), "owner": owner}, {"$setOnInsert": {
            **record, "owner": owner, "created_at": utcnow(), "is_deleted": False,
        }}, upsert=True)

    def get_record(self, owner, token):
        if not ObjectId.is_valid(token):
            return None
        return self.records.find_one({"_id": ObjectId(token), "owner": owner})

    def delete_record(self, owner, token):
        if not ObjectId.is_valid(token):
            return False
        return bool(self.records.update_one({"_id": ObjectId(token), "owner": owner, "is_deleted": False},
                                            {"$set": {"is_deleted": True, "updated_at": utcnow()}}).modified_count)

    def start(self, owner, stage, **data):
        draft = {"token": str(ObjectId()), "stage": stage, "revision": 0,
                 "expires_at": utcnow() + timedelta(minutes=30), **data}
        self.sessions.replace_one({"_id": owner}, {"_id": owner, **draft}, upsert=True)
        return draft

    def active(self, owner):
        return self.sessions.find_one({"_id": owner, "expires_at": {"$gt": utcnow()}})

    def advance(self, owner, draft, values, event_id=None):
        seen = list(draft.get("processed_event_ids", []))
        if event_id and event_id not in seen:
            seen.append(event_id)
        return self.sessions.find_one_and_update(
            {"_id": owner, "token": draft["token"], "revision": draft["revision"],
             "expires_at": {"$gt": utcnow()}},
            {"$set": {**values, "last_event_id": event_id, "processed_event_ids": seen, "expires_at": utcnow() + timedelta(minutes=30)},
             "$inc": {"revision": 1}}, return_document=ReturnDocument.AFTER,
        )

    def cancel(self, owner, token=None):
        query = {"_id": owner}
        if token:
            query["token"] = token
        self.sessions.delete_one(query)


free_play_repository = FreePlayRepository()
