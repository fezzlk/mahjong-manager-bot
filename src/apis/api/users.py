from flask import jsonify, make_response, request

from domain_model.jst import to_jst
from domain_service import group_service, user_hanchan_service
from domain_service.personal_stats_service import KINDS, personal_results
from repositories import (
    group_repository,
    hanchan_repository,
    user_group_repository,
    web_user_repository,
)

from . import api_blueprint
from ._auth import require_web_user
from ._history import history_indices


@api_blueprint.route("/me", methods=["GET"])
@require_web_user
def get_me(web_user):
    return jsonify({
        "id": str(web_user._id),
        "name": web_user.name,
        "line_user_id": web_user.linked_line_user_id,
    })


def _find_web_user(user_id: str):
    from bson.objectid import ObjectId  # noqa: PLC0415

    try:
        found = web_user_repository.find({"_id": ObjectId(user_id)})
    except Exception:
        return None
    return found[0] if found else None


def _shared_line_group_ids(viewer, target) -> list:
    """閲覧者と相手の両方が参加しているグループの line_group_id 一覧。

    グループ統合はメンバーシップ(UserGroup)を引き継がないため、統合先で比較し、
    統合元を含む系列全体の ID を返す。共通のグループがなければ空。
    """
    def destinations(web_user) -> set:
        line_user_id = web_user.linked_line_user_id
        if not line_user_id:
            return set()
        return {
            group_service.get_final_merge_destination(ug.line_group_id)
            for ug in user_group_repository.find({"line_user_id": line_user_id})
        }

    return [
        line_group_id
        for destination in destinations(viewer) & destinations(target)
        for line_group_id in group_service.get_effective_line_group_ids(destination)
    ]


@api_blueprint.route("/users/<user_id>", methods=["GET"])
@require_web_user
def get_user(web_user, user_id):
    """ユーザー情報。他人は共通のグループがある場合に名前だけ返す。"""
    target = _find_web_user(user_id)
    if not target:
        return make_response(jsonify({"error": "Not found"}), 404)

    if target._id == web_user._id:
        return jsonify({
            "id": str(target._id),
            "name": target.name,
            "line_user_id": target.linked_line_user_id,
        })

    if not _shared_line_group_ids(web_user, target):
        return make_response(jsonify({"error": "Forbidden"}), 403)
    return jsonify({"id": str(target._id), "name": target.name})


@api_blueprint.route("/users/<user_id>/stats", methods=["GET"])
@require_web_user
def get_user_stats(web_user, user_id):
    """ユーザー個人統計。user_id='me' の場合はログインユーザー。

    他人の統計は、共通のグループの半荘だけを集計する。
    """
    target = web_user if user_id == "me" else _find_web_user(user_id)
    if not target:
        return make_response(jsonify({"error": "Not found"}), 404)

    kind = request.args.get("kind", "all")
    if kind not in KINDS:
        return make_response(jsonify({"error": "Invalid kind"}), 400)
    if target._id != web_user._id and kind == "free":
        return make_response(jsonify({"error": "Forbidden"}), 403)

    # None は絞り込みなし(本人)
    visible_ids = None
    if target._id != web_user._id:
        visible_ids = _shared_line_group_ids(web_user, target)
        if not visible_ids:
            return make_response(jsonify({"error": "Forbidden"}), 403)
    line_user_id = target.linked_line_user_id

    if not line_user_id:
        return jsonify({
            "total_hanchan": 0,
            "total_point": 0,
            "average_rank": 0,
            "rank_distribution": {"first": 0, "second": 0, "third": 0, "fourth": 0},
            "point_history": [],
            "point_history_count": 0,
        })

    # 移行前後のどちらの半荘にも converted_scores があるので、これで対象を絞る
    query = {f"converted_scores.{line_user_id}": {"$exists": True}}
    group_id = request.args.get("group_id")
    if group_id:
        requested_ids = group_service.get_effective_line_group_ids(group_id)
        visible_ids = (
            requested_ids if visible_ids is None
            else [i for i in requested_ids if i in visible_ids]
        )
    else:
        # 全グループの通算では、テスト用グループを除く(グループを選べば見られる)
        test_group_ids = group_repository.find_test_line_group_ids()
        if visible_ids is not None:
            visible_ids = [i for i in visible_ids if i not in test_group_ids]
        elif test_group_ids:
            query["line_group_id"] = {"$nin": test_group_ids}
    if visible_ids is not None:
        query["line_group_id"] = {"$in": visible_ids}
    if target._id == web_user._id:
        rows = personal_results(line_user_id, kind=kind, group_ids=visible_ids)
        dist = {"first": 0, "second": 0, "third": 0, "fourth": 0}
        history = []
        cumulative = 0
        history_count = sum(row.point is not None for row in rows)
        visible_indices = history_indices(history_count)
        history_index = 0
        for row in rows:
            dist[["first", "second", "third", "fourth"][row.rank - 1]] += 1
            if row.point is not None:
                cumulative += row.point
                if history_index in visible_indices:
                    history.append({"date": to_jst(row.created_at).strftime("%m/%d"), "point": cumulative})
                history_index += 1
        return jsonify({
            "total_hanchan": len(rows), "total_point": cumulative,
            "average_rank": round(sum(r.rank for r in rows) / len(rows), 2) if rows else 0,
            "rank_distribution": dist, "point_history": history,
            "point_history_count": history_count,
            "unscored_hanchan": sum(r.point is None for r in rows),
        })

    hanchans = hanchan_repository.find(query)
    user_hanchans = [
        uh for uh in user_hanchan_service.find_all_scored_by_hanchans(hanchans)
        if uh.line_user_id == line_user_id
    ]

    total = len(user_hanchans)
    if total == 0:
        return jsonify({
            "total_hanchan": 0,
            "total_point": 0,
            "average_rank": 0,
            "rank_distribution": {"first": 0, "second": 0, "third": 0, "fourth": 0},
            "point_history": [],
            "point_history_count": 0,
        })

    total_point = sum(uh.point for uh in user_hanchans)
    avg_rank = sum(uh.rank for uh in user_hanchans) / total
    dist = {"first": 0, "second": 0, "third": 0, "fourth": 0}
    for uh in user_hanchans:
        key = ["first", "second", "third", "fourth"][uh.rank - 1]
        dist[key] += 1

    # ポイント推移(累積)
    sorted_uhs = sorted(user_hanchans, key=lambda x: x.created_at)
    history = []
    cumulative = 0
    visible_indices = history_indices(total)
    for index, uh in enumerate(sorted_uhs):
        cumulative += uh.point
        if index not in visible_indices:
            continue
        history.append({
            "date": to_jst(uh.created_at).strftime("%m/%d"),
            "point": round(cumulative, 1),
        })

    return jsonify({
        "total_hanchan": total,
        "total_point": round(total_point, 1),
        "average_rank": round(avg_rank, 2),
        "rank_distribution": dist,
        "point_history": history,
        "point_history_count": total,
    })
