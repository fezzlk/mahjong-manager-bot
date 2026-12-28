"""本人だけのセット・フリー横断参照。グループの集計経路からは呼ばない。"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from repositories import group_repository, hanchan_repository, user_hanchan_repository
from repositories.free_play_repository import free_play_repository

KINDS = {"all": "全体", "set": "セットのみ", "free": "フリーのみ"}


@dataclass
class PersonalResult:
    record_id: str
    kind: str
    created_at: datetime
    rank: int
    raw_score: int
    point: Optional[int]
    shop: str = ""


def personal_results(owner, kind="all", from_dt=None, to_dt=None, group_ids=None):
    if kind not in KINDS:
        raise ValueError("集計対象を選び直してください。")
    rows = []
    if kind != "free":
        legacy = user_hanchan_repository.find({"line_user_id": owner})
        legacy_by_id = {r.hanchan_id: r for r in legacy}
        query = {"$or": [
            {f"converted_scores.{owner}": {"$exists": True}},
            {"results": {"$elemMatch": {"line_user_id": owner}}},
            {"_id": {"$in": list(legacy_by_id)}},
        ]}
        if group_ids is not None:
            query["line_group_id"] = {"$in": group_ids}
        else:
            excluded = group_repository.find_test_line_group_ids()
            if excluded:
                query["line_group_id"] = {"$nin": excluded}
        for h in hanchan_repository.find(query):
            result = next((r for r in h.results if r.line_user_id == owner), legacy_by_id.get(h._id))
            if result is None or not 1 <= result.rank <= 4:
                continue
            rows.append(PersonalResult(str(h._id), "set", h.created_at, result.rank,
                                       h.raw_scores.get(owner, result.point), h.converted_scores.get(owner)))
    if kind != "set" and group_ids is None:
        rows.extend(PersonalResult(str(r["_id"]), "free", r["created_at"], r["rank"],
                                   r["raw_score"], r["point"], r.get("shop", ""))
                    for r in free_play_repository.list_records(owner, from_dt, to_dt))
    return sorted((r for r in rows if (from_dt is None or r.created_at >= from_dt)
                   and (to_dt is None or r.created_at <= to_dt)),
                  key=lambda r: (r.created_at, r.record_id))
