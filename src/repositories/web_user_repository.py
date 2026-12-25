import copy
from datetime import datetime
from typing import Dict, List, Tuple

from bson.objectid import ObjectId
from pymongo import ASCENDING, ReturnDocument

from domain_model.entities.web_user import WebUser
from domain_model.i_repositories.i_web_user_repository import IWebUserRepository
from mongo_client import web_users_collection


class WebUserRepository(IWebUserRepository):

    def create(
        self,
        new_record: WebUser,
    ) -> WebUser:
        if len(self.find(query={"user_code": new_record.user_code})) != 0:
            raise Exception(f"User Code: {new_record.user_code} のWeb Userはすでに存在しています。")

        new_dict = copy.deepcopy(new_record.__dict__)
        if new_record._id is None:
            new_dict.pop("_id")
        result = web_users_collection.insert_one(new_dict)
        new_record._id = result.inserted_id
        return new_record

    def find_or_create_by_line_user_id(self, line_user_id: str, name: str) -> WebUser:
        """LINE に紐づく WebUser を返す。なければ作る(TOCTOU レースフリーな upsert)。"""
        query = {"linked_line_user_id": line_user_id}
        found = self.find(query, limit=1)
        if found:
            return found[0]

        new_user = WebUser(user_code=line_user_id, name=name, linked_line_user_id=line_user_id)
        record = web_users_collection.find_one_and_update(
            filter=query,
            # query のキーは upsert 時に自動で入る
            update={"$setOnInsert": {
                k: v for k, v in new_user.__dict__.items()
                if k not in ("_id", "linked_line_user_id")
            }},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return self._mapping_record_to_domain(record)

    def update(
        self,
        query: Dict[str, any],
        new_values: Dict[str, any],
    ) -> int:
        new_values["updated_at"] = datetime.now()
        result = web_users_collection.update_one(query, {"$set": new_values})
        return result.matched_count

    def find(
        self,
        query: Dict[str, any] = None,
        sort: List[Tuple[str, any]] = [("_id", ASCENDING)],
        limit: int = 0,
    ) -> List[WebUser]:
        records = web_users_collection\
            .find(filter=dict(query) if query is not None else {})\
            .sort(sort)\
            .limit(limit)
        return [self._mapping_record_to_domain(record) for record in records]

    def delete(
        self,
        query: Dict[str, any] = None,
    ) -> int:
        if not query:
            raise ValueError("delete() requires a non-empty query to prevent accidental full-collection deletion")
        result = web_users_collection.delete_many(filter=query)
        return result.deleted_count

    def find_by_id(self, _id) -> WebUser:
        """_id で検索する。セッションに保存した文字列の ObjectId も受け付ける。"""
        if isinstance(_id, str) and ObjectId.is_valid(_id):
            _id = ObjectId(_id)
        records = self.find(query={"_id": _id})
        return records[0] if len(records) > 0 else None

    def update_linked_line_user_id(
        self,
        _id,
        line_user_id: str,
    ) -> int:
        return self.update(
            query={"_id": _id},
            new_values={"linked_line_user_id": line_user_id},
        )

    def _mapping_record_to_domain(self, record: Dict[str, any]) -> WebUser:
        return WebUser(
            _id=record.get("_id"),
            user_code=record.get("user_code"),
            name=record.get("name"),
            linked_line_user_id=record.get("linked_line_user_id"),
            created_at=record.get("created_at"),
            updated_at=record.get("updated_at"),
        )
