"""Web の一覧・集計で、行ごとの DB 問い合わせを避ける共通処理。"""

from domain_model.entities.match import MatchStatus
from domain_service import group_service
from repositories import hanchan_repository, match_repository, user_repository

BATCH_SIZE = 500


def find_user_names(line_user_ids):
    ids = list(dict.fromkeys(line_user_ids))
    names = {}
    for start in range(0, len(ids), BATCH_SIZE):
        for user in user_repository.find({"line_user_id": {"$in": ids[start:start + BATCH_SIZE]}}):
            names[user.line_user_id] = user.display_name
    return names


def find_group_hanchans(line_group_id):
    """削除・シミュレーション対戦を除き、統合元を含む半荘をまとめて読む。"""
    effective_ids = group_service.get_effective_line_group_ids(line_group_id)
    matches = match_repository.find({
        "line_group_id": {"$in": effective_ids},
        "status": {"$ne": MatchStatus.sim.value},
    })
    match_ids = [m._id for m in matches]
    hanchans = []
    for start in range(0, len(match_ids), BATCH_SIZE):
        hanchans.extend(hanchan_repository.find({
            "match_id": {"$in": match_ids[start:start + BATCH_SIZE]},
            "converted_scores": {"$ne": {}},
        }))
    return sorted(hanchans, key=lambda h: (h.created_at, h._id))
