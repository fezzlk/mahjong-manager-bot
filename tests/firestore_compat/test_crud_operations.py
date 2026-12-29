"""Firestore MongoDB API: CRUD operations via pymongo."""

from datetime import datetime, timezone

import pytest
from bson.objectid import ObjectId
from pymongo.errors import DuplicateKeyError


class TestInsert:
    def test_insert_one(self, collection):
        result = collection.insert_one({"name": "test", "value": 1})
        assert result.inserted_id is not None

        doc = collection.find_one({"_id": result.inserted_id})
        assert doc["name"] == "test"
        assert doc["value"] == 1

    def test_insert_many(self, collection):
        docs = [{"name": f"item_{i}", "value": i} for i in range(5)]
        result = collection.insert_many(docs)
        assert len(result.inserted_ids) == 5
        assert collection.count_documents({}) == 5

    def test_insert_same_string_id_is_rejected(self, collection):
        """Webhook の重複検出は、同じ _id の2件目が DuplicateKeyError になることに頼る。"""
        collection.insert_one({"_id": "01HXXXXXXXXXXXXXXXXXXXXXXX"})
        with pytest.raises(DuplicateKeyError):
            collection.insert_one({"_id": "01HXXXXXXXXXXXXXXXXXXXXXXX"})
        assert collection.count_documents({}) == 1

    def test_insert_with_objectid(self, collection):
        _id = ObjectId()
        collection.insert_one({"_id": _id, "name": "explicit_id"})
        doc = collection.find_one({"_id": _id})
        assert doc is not None
        assert isinstance(doc["_id"], ObjectId)

    def test_insert_with_datetime(self, collection):
        now = datetime.now(tz=timezone.utc)
        collection.insert_one({"created_at": now, "name": "datetime_test"})
        doc = collection.find_one({"name": "datetime_test"})
        assert isinstance(doc["created_at"], datetime)

    def test_insert_with_nested_dict(self, collection):
        collection.insert_one({
            "scores": {"U1": 25000, "U2": 30000},
            "meta": {"round": 1},
        })
        doc = collection.find_one({})
        assert doc["scores"]["U1"] == 25000

    def test_insert_with_objectid_reference(self, collection):
        """ObjectId cross-reference (like match_id in hanchans)."""
        ref_id = ObjectId()
        collection.insert_one({"match_id": ref_id, "name": "hanchan"})
        doc = collection.find_one({"match_id": ref_id})
        assert doc is not None
        assert doc["match_id"] == ref_id


class TestFind:
    def test_find_one(self, collection):
        collection.insert_one({"name": "target"})
        doc = collection.find_one({"name": "target"})
        assert doc is not None

    def test_find_multiple(self, collection):
        collection.insert_many([
            {"group": "A", "value": 1},
            {"group": "A", "value": 2},
            {"group": "B", "value": 3},
        ])
        results = list(collection.find({"group": "A"}))
        assert len(results) == 2

    def test_find_with_sort(self, collection):
        collection.insert_many([
            {"name": "c", "order": 3},
            {"name": "a", "order": 1},
            {"name": "b", "order": 2},
        ])
        results = list(collection.find().sort("order", 1))
        assert [r["name"] for r in results] == ["a", "b", "c"]

    def test_find_with_limit(self, collection):
        collection.insert_many([{"i": i} for i in range(10)])
        results = list(collection.find().limit(3))
        assert len(results) == 3

    def test_count_documents(self, collection):
        collection.insert_many([{"i": i} for i in range(7)])
        assert collection.count_documents({}) == 7
        assert collection.count_documents({"i": {"$gte": 5}}) == 2


class TestUpdate:
    def test_update_one_set(self, collection):
        _id = collection.insert_one({"name": "old"}).inserted_id
        result = collection.update_one({"_id": _id}, {"$set": {"name": "new"}})
        assert result.modified_count == 1
        assert collection.find_one({"_id": _id})["name"] == "new"

    def test_add_to_set_with_set_skips_duplicates(self, collection):
        """成績推移で押された人を加えるときに使う。"""
        collection.insert_one({"name": "a", "ids": []})
        for value in ("U1", "U2", "U1"):
            result = collection.update_one(
                {"name": "a"}, {"$addToSet": {"ids": value}, "$set": {"last": value}},
            )
            assert result.matched_count == 1
        doc = collection.find_one({"name": "a"})
        assert doc["ids"] == ["U1", "U2"]
        assert doc["last"] == "U1"

    def test_update_many(self, collection):
        collection.insert_many([
            {"group": "A", "done": False},
            {"group": "A", "done": False},
            {"group": "B", "done": False},
        ])
        result = collection.update_many(
            {"group": "A"},
            {"$set": {"done": True}},
        )
        assert result.modified_count == 2

    def test_update_unset(self, collection):
        _id = collection.insert_one({"name": "test", "old_field": 123}).inserted_id
        collection.update_one({"_id": _id}, {"$unset": {"old_field": ""}})
        doc = collection.find_one({"_id": _id})
        assert "old_field" not in doc

    def test_update_set_and_unset_combined(self, collection):
        """Migration pattern: set new field + unset old field."""
        _id = collection.insert_one({"status": 0}).inserted_id
        collection.update_one(
            {"_id": _id},
            {"$set": {"is_deleted": True}, "$unset": {"status": ""}},
        )
        doc = collection.find_one({"_id": _id})
        assert doc["is_deleted"] is True
        assert "status" not in doc


class TestConditionalUpdate:
    """半荘の確定で、素点が計算に使ったときのままの場合だけ得点を書くための条件。"""

    @staticmethod
    def _hanchan(collection) -> dict:
        # アプリと同じく1人分ずつ書く。キーの並びはあえて順不同にする
        _id = collection.insert_one({"raw_scores": {}, "converted_scores": {}}).inserted_id
        for user, point in (("Ub", 30000), ("Uz", 1), ("Ua", 40000), ("Uc", -5000)):
            collection.update_one({"_id": _id}, {"$set": {f"raw_scores.{user}": point}})
        collection.update_one({"_id": _id}, {"$unset": {"raw_scores.Uz": ""}})
        return collection.find_one({"_id": _id})

    def test_same_subdocument_matches(self, collection):
        doc = self._hanchan(collection)
        result = collection.find_one_and_update(
            {"_id": doc["_id"], "raw_scores": doc["raw_scores"]},
            {"$set": {"converted_scores": {"Ua": 50}}},
        )
        assert result is not None
        assert collection.find_one({"_id": doc["_id"]})["converted_scores"] == {"Ua": 50}

    def test_changed_subdocument_does_not_match(self, collection):
        doc = self._hanchan(collection)
        for change in ({"$set": {"raw_scores.Ua": 1}}, {"$set": {"raw_scores.Ud": 1}}):
            collection.update_one({"_id": doc["_id"]}, change)
            assert collection.find_one_and_update(
                {"_id": doc["_id"], "raw_scores": doc["raw_scores"]},
                {"$set": {"converted_scores": {"Ua": 50}}},
            ) is None

    def test_scores_are_not_changed_after_confirmation(self, collection):
        doc = self._hanchan(collection)
        query = {"_id": doc["_id"], "converted_scores": {}}
        change = {"$set": {"raw_scores.Ua": 1}}
        assert collection.update_one(query, change).matched_count == 1
        collection.update_one({"_id": doc["_id"]}, {"$set": {"converted_scores": {"Ua": 50}}})
        assert collection.update_one(query, change).matched_count == 0


class TestDelete:
    def test_delete_one(self, collection):
        _id = collection.insert_one({"name": "to_delete"}).inserted_id
        result = collection.delete_one({"_id": _id})
        assert result.deleted_count == 1
        assert collection.find_one({"_id": _id}) is None

    def test_delete_many(self, collection):
        collection.insert_many([
            {"group": "del", "i": 1},
            {"group": "del", "i": 2},
            {"group": "keep", "i": 3},
        ])
        result = collection.delete_many({"group": "del"})
        assert result.deleted_count == 2
        assert collection.count_documents({}) == 1
