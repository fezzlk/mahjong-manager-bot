from flask import jsonify, make_response

from repositories import (
    hanchan_repository,
    user_group_repository,
    web_user_repository,
)

from . import api_blueprint
from ._auth import require_web_user


@api_blueprint.route("/me", methods=["GET"])
@require_web_user
def get_me(web_user):
    return jsonify({
        "id": str(web_user._id),
        "email": web_user.email,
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
    """閲覧者と相手の両方が参加しているグループの line_group_id 一覧。"""
    def joined(web_user) -> set:
        line_user_id = web_user.linked_line_user_id
        if not line_user_id:
            return set()
        return {
            ug.line_group_id
            for ug in user_group_repository.find({"line_user_id": line_user_id})
        }

    return list(joined(viewer) & joined(target))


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
            "email": target.email,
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
    from repositories import (  # noqa: PLC0415
        user_hanchan_repository,
    )

    target = web_user if user_id == "me" else _find_web_user(user_id)
    if not target:
        return make_response(jsonify({"error": "Not found"}), 404)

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
        })

    user_hanchans = user_hanchan_repository.find({"line_user_id": line_user_id})
    if visible_ids is not None:
        visible_hanchan_ids = {
            h._id for h in hanchan_repository.find({"line_group_id": {"$in": visible_ids}})
        }
        user_hanchans = [uh for uh in user_hanchans if uh.hanchan_id in visible_hanchan_ids]

    total = len(user_hanchans)
    if total == 0:
        return jsonify({
            "total_hanchan": 0,
            "total_point": 0,
            "average_rank": 0,
            "rank_distribution": {"first": 0, "second": 0, "third": 0, "fourth": 0},
            "point_history": [],
        })

    total_point = sum(uh.point for uh in user_hanchans) / 1000
    avg_rank = sum(uh.rank for uh in user_hanchans) / total
    dist = {"first": 0, "second": 0, "third": 0, "fourth": 0}
    for uh in user_hanchans:
        key = ["first", "second", "third", "fourth"][uh.rank - 1]
        dist[key] += 1

    # ポイント推移(累積)
    sorted_uhs = sorted(user_hanchans, key=lambda x: x.created_at)
    history = []
    cumulative = 0
    for uh in sorted_uhs:
        cumulative += uh.point / 1000
        history.append({
            "date": uh.created_at.strftime("%m/%d"),
            "point": round(cumulative, 1),
        })

    return jsonify({
        "total_hanchan": total,
        "total_point": round(total_point, 1),
        "average_rank": round(avg_rank, 2),
        "rank_distribution": dist,
        "point_history": history,
    })
