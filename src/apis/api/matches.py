from collections import defaultdict

from flask import jsonify, make_response, request

from domain_model.entities.match import MatchStatus
from domain_model.jst import to_aware_jst
from domain_service import group_service, hanchan_service, user_hanchan_service
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
)

from . import api_blueprint
from ._auth import (
    assert_group_member,
    assert_group_member_via_merge_chain,
    require_web_user,
)
from ._pagination import encode_match_cursor, match_page_args
from ._reads import find_user_names


@api_blueprint.route("/groups/<group_id>/matches", methods=["GET"])
@require_web_user
def get_matches(web_user, group_id):
    """グループ内の試合一覧。limit/cursor 指定時はページ取得。"""
    from bson.objectid import ObjectId  # noqa: PLC0415

    try:
        groups = group_repository.find({"_id": ObjectId(group_id)})
    except Exception:
        return make_response(jsonify({"error": "Not found"}), 404)

    if not groups:
        return make_response(jsonify({"error": "Not found"}), 404)

    line_group_id = groups[0].line_group_id
    err = assert_group_member(web_user, line_group_id)
    if err:
        return err

    # 既存クライアントの履歴を途中で切らないよう、ページ取得は明示指定にする。
    paged = "limit" in request.args or "cursor" in request.args
    try:
        limit, page_filter = match_page_args(request.args)
    except ValueError:
        return make_response(jsonify({"error": "Invalid limit or cursor"}), 400)
    effective_ids = group_service.get_effective_line_group_ids(line_group_id)
    # _sim専用サンドボックス(status=sim)は実対戦ではないため除外する
    matches = match_repository.find(
        {
            "line_group_id": {"$in": effective_ids},
            "status": {"$ne": MatchStatus.sim.value},
            **page_filter,
        },
        sort=[("created_at", -1), ("_id", -1)],
        limit=limit + 1 if paged else 0,
    )
    has_more = paged and len(matches) > limit
    if paged:
        matches = matches[:limit]
    counts = {}
    for start in range(0, len(matches), 500):
        counts.update(hanchan_repository.count_archived_by_match_ids([
            m._id for m in matches[start:start + 500]
        ]))

    result = []
    for m in matches:
        result.append({
            "id": str(m._id),
            "group_id": group_id,
            "date": to_aware_jst(m.created_at).isoformat(),
            "hanchan_count": counts.get(m._id, 0),
            "is_deleted": m.is_deleted,
        })

    response = jsonify(result)
    if has_more:
        response.headers["X-Next-Cursor"] = encode_match_cursor(matches[-1])
    return response


@api_blueprint.route("/matches/<match_id>", methods=["GET"])
@require_web_user
def get_match(web_user, match_id):
    """試合詳細(半荘一覧含む)"""
    from bson.objectid import ObjectId  # noqa: PLC0415

    try:
        matches = match_repository.find({"_id": ObjectId(match_id)})
    except Exception:
        return make_response(jsonify({"error": "Not found"}), 404)

    if not matches:
        return make_response(jsonify({"error": "Not found"}), 404)

    m = matches[0]
    err = assert_group_member_via_merge_chain(web_user, m.line_group_id)
    if err:
        return err

    hanchans = hanchan_service.find_all_archived_by_match_id(m._id)

    results_by_hanchan = defaultdict(list)
    scored = user_hanchan_service.find_all_scored_by_hanchans(hanchans)
    names = find_user_names(uh.line_user_id for uh in scored)
    for uh in scored:
        results_by_hanchan[uh.hanchan_id].append(uh)

    hanchan_list = []
    for h in hanchans:
        scores = []
        for uh in results_by_hanchan[h._id]:
            user_name = names.get(uh.line_user_id, uh.line_user_id)
            raw_score = h.raw_scores.get(uh.line_user_id, 0)
            scores.append({
                "user_id": uh.line_user_id,
                "user_name": user_name,
                "score": raw_score,
                "rank": uh.rank,
                "point": uh.point,
            })

        hanchan_list.append({
            "id": str(h._id),
            "match_id": match_id,
            "date": to_aware_jst(h.created_at).isoformat(),
            "scores": scores,
        })

    # グループ ID 取得
    groups = group_repository.find({"line_group_id": m.line_group_id})
    group_id = str(groups[0]._id) if groups else None

    return jsonify({
        "id": str(m._id),
        "group_id": group_id,
        "date": to_aware_jst(m.created_at).isoformat(),
        "hanchan_count": len(hanchans),
        "is_deleted": m.is_deleted,
        "chip_scores": m.chip_scores or {},
        "hanchans": hanchan_list,
    })
