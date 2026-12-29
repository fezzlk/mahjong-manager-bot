import copy
import logging
from typing import Dict, List, Optional

from bson.objectid import ObjectId
from pymongo import ASCENDING

from domain_model.entities.hanchan import Hanchan
from domain_model.entities.user_hanchan import UserHanchanResult
from repositories import hanchan_repository

from .interfaces.i_hanchan_service import IHanchanService

logger = logging.getLogger(__name__)

class HanchanService(IHanchanService):

    def add_or_drop_raw_score(
        self,
        hanchan_id: ObjectId,
        line_user_id: str,
        raw_score: Optional[int],
    ) -> Hanchan:
        """素点を1人分だけ書き換える。確定済みの半荘は、得点と食い違うため書き換えない。"""
        if line_user_id is None:
            raise ValueError("fail to add_or_drop_raw_score: line_user_id is required")

        field = f"raw_scores.{line_user_id}"
        query = {"_id": hanchan_id, "converted_scores": {}}
        if raw_score is None:
            target = hanchan_repository.update_field(
                query,
                unset_fields=[field],
            )
        else:
            target = hanchan_repository.update_field(
                query,
                set_values={field: raw_score},
            )

        if target is None:
            raise ValueError("fail to add_or_drop_raw_score: Not found hanchan")

        return target

    def find_one_by_id(self, _id: ObjectId) -> Optional[Hanchan]:
        matches = hanchan_repository.find(
            {"_id": _id},
        )
        if len(matches) == 0:
            return None
        return matches[0]

    def create_with_line_group_id_and_match_id(self, line_group_id: str, match_id: ObjectId) -> Hanchan:
        new_match = Hanchan(
            line_group_id=line_group_id,
            match_id=match_id,
        )
        hanchan_repository.create(new_match)

        logger.info('create hanchan: group "%s"', line_group_id)
        return new_match

    def find_all_archived_by_match_id(self, match_id: ObjectId) -> List[Hanchan]:
        return hanchan_repository.find(
            {
                "match_id": match_id,
                "converted_scores": {"$ne": {}},
            },
            [("_id", ASCENDING)],
        )

    def sum_converted_scores_by_match_id(self, match_id: ObjectId) -> Dict[str, int]:
        """対戦の確定済み半荘の得点を、参加者ごとに合計する。"""
        sum_scores: Dict[str, int] = {}
        for hanchan in self.find_all_archived_by_match_id(match_id):
            for line_user_id, score in hanchan.converted_scores.items():
                sum_scores[line_user_id] = sum_scores.get(line_user_id, 0) + score
        return sum_scores

    def has_any_by_match_id(self, match_id: ObjectId) -> bool:
        """対戦に、削除されていない半荘(確定処理中のものも含む)があるか。"""
        return len(hanchan_repository.find({"match_id": match_id})) > 0

    def find_all_archived_by_match_ids(self, match_ids: List[ObjectId]) -> List[Hanchan]:
        return hanchan_repository.find(
            {
                "match_id": {"$in": match_ids},
                "converted_scores": {"$ne": {}},
            },
            [("_id", ASCENDING)],
        )

    def update(self, target: Hanchan) -> None:
        # UC-11: use copy to avoid mutating entity.__dict__ during dict comprehension
        # Exclude "results" — use set_results() to update embedded results separately
        entity_dict = copy.copy(target).__dict__
        hanchan_repository.update(
            {"_id": target._id},
            {k: v for k, v in entity_dict.items() if k not in ("_id", "results")},
        )

    def save_converted_scores(
        self, hanchan_id: ObjectId, raw_scores: Dict[str, int], converted_scores: Dict[str, int],
    ) -> bool:
        """素点が計算に使ったときのままなら、得点を保存する。素点が変わっていれば False を返す。

        確認と保存を1回の操作で行い、素点と得点が食い違う記録を残さない。
        """
        target = hanchan_repository.update_field(
            {"_id": hanchan_id, "raw_scores": raw_scores},
            set_values={"converted_scores": converted_scores},
        )
        return target is not None

    def clear_converted_scores(self, hanchan_id: ObjectId) -> None:
        """得点を消し、点数を入力できる状態に戻す。"""
        hanchan_repository.update({"_id": hanchan_id}, {"converted_scores": {}})

    def set_results(self, hanchan_id: ObjectId, results: List[UserHanchanResult]) -> None:
        """半荘の results(embedded UserHanchanResult リスト)を保存する"""
        hanchan_repository.update(
            {"_id": hanchan_id},
            {"results": results},
        )

    def disable_by_match_id(self, match_id: ObjectId) -> None:
        hanchan_repository.update_many(
            {"match_id": match_id},
            {"is_deleted": True},
        )
