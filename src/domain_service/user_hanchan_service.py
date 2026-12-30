"""user_hanchan_service: hanchan.results に embedded された結果を UserHanchan として返す"""

from collections import defaultdict
from datetime import datetime
from typing import List

from bson.objectid import ObjectId
from pymongo import ASCENDING

from domain_model.entities.hanchan import Hanchan
from domain_model.entities.user_hanchan import UserHanchan
from repositories import (
    group_repository,
    hanchan_repository,
    user_hanchan_repository,
)

from .interfaces.i_user_hanchan_service import IUserHanchanService


class UserHanchanService(IUserHanchanService):

    def find_all_each_line_user_id(
        self,
        line_user_ids: List[str],
        from_dt: datetime = None,
        to_dt: datetime = None,
    ) -> List[UserHanchan]:
        """個人の全グループ通算の成績用。テスト用グループの半荘は除く。"""
        query_list = [
            {"results": {"$elemMatch": {"line_user_id": {"$in": line_user_ids}}}},
        ]
        test_group_ids = group_repository.find_test_line_group_ids()
        if test_group_ids:
            query_list.append({"line_group_id": {"$nin": test_group_ids}})
        if from_dt is not None:
            query_list.append({"created_at": {"$gte": from_dt}})
        if to_dt is not None:
            query_list.append({"created_at": {"$lte": to_dt}})
        hanchans = hanchan_repository.find(
            query={"$and": query_list},
            sort=[("_id", ASCENDING)],
        )
        line_user_ids_set = set(line_user_ids)
        result = []
        for h in hanchans:
            for r in h.results:
                if r.line_user_id in line_user_ids_set:
                    result.append(UserHanchan(
                        line_user_id=r.line_user_id,
                        hanchan_id=h._id,
                        point=r.point,
                        rank=r.rank,
                        yakuman_count=r.yakuman_count,
                        created_at=h.created_at,
                    ))
        return result

    def find_all_with_line_user_ids_and_hanchan_ids(
        self,
        line_user_ids: List[str],
        hanchan_ids: List[ObjectId],
        from_dt: datetime = None,
        to_dt: datetime = None,
    ) -> List[UserHanchan]:
        query_list = [{
            "_id": {"$in": hanchan_ids},
            "results": {"$elemMatch": {"line_user_id": {"$in": line_user_ids}}},
        }]
        if from_dt is not None:
            query_list.append({"created_at": {"$gte": from_dt}})
        if to_dt is not None:
            query_list.append({"created_at": {"$lte": to_dt}})
        hanchans = hanchan_repository.find(
            query={"$and": query_list},
            sort=[("_id", ASCENDING)],
        )
        line_user_ids_set = set(line_user_ids)
        result = []
        for h in hanchans:
            for r in h.results:
                if r.line_user_id in line_user_ids_set:
                    result.append(UserHanchan(
                        line_user_id=r.line_user_id,
                        hanchan_id=h._id,
                        point=r.point,
                        rank=r.rank,
                        yakuman_count=r.yakuman_count,
                        created_at=h.created_at,
                    ))
        return result

    def find_all_scored_by_hanchans(self, hanchans: List[Hanchan]) -> List[UserHanchan]:
        """Web版の表示用に、確定済み半荘の1人ごとの結果を返す。

        他のメソッドと違い、point は素点ではなく順位点込みの得点
        (hanchan.converted_scores。LINE の累計得点と同じ)。
        順位は hanchan.results から取り、移行前で results が無い半荘は
        user_hanchans コレクションから取る。返り値は引数の半荘順・順位順。
        """
        legacy_ids = [h._id for h in hanchans if not h.results]
        legacy_results = defaultdict(list)
        for start in range(0, len(legacy_ids), 500):
            for uh in user_hanchan_repository.find({"hanchan_id": {"$in": legacy_ids[start:start + 500]}}):
                legacy_results[uh.hanchan_id].append(uh)

        scored = []
        for h in hanchans:
            scores = h.converted_scores or {}
            for r in sorted(h.results or legacy_results[h._id], key=lambda r: r.rank):
                if r.line_user_id not in scores:
                    continue
                scored.append(UserHanchan(
                    line_user_id=r.line_user_id,
                    hanchan_id=h._id,
                    point=scores[r.line_user_id],
                    rank=r.rank,
                    yakuman_count=r.yakuman_count,
                    created_at=h.created_at,
                ))
        return scored
