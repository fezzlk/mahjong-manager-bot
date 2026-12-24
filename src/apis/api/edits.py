import logging
from datetime import datetime

from bson.objectid import ObjectId
from flask import jsonify, make_response, request

from application_service import calculate_service, reply_service
from domain_model.entities.match import MatchStatus
from domain_model.entities.user_hanchan import UserHanchanResult
from domain_service import group_setting_service, hanchan_service
from extensions import limiter
from mongo_client import audit_logs_collection
from repositories import (
    hanchan_repository,
    match_repository,
    user_hanchan_repository,
)

from . import api_blueprint
from ._auth import assert_group_member_via_merge_chain, require_web_user

logger = logging.getLogger(__name__)


def _recalc_settlement(match_id):
    """精算済みの対戦なら、現在の得点・チップから精算金額を計算し直す。

    LINE の精算(FinishMatchUseCase)と同じ設定・計算式を使う。未精算の対戦は
    `_finish` で計算されるため何もしない。
    """
    matches = match_repository.find({"_id": match_id})
    if not matches or matches[0].status != MatchStatus.settled.value:
        return
    match = matches[0]
    settings = match.settings or group_setting_service.find_or_create(match.line_group_id)
    sum_prices, sum_prices_with_chip = calculate_service.calculate_prices(
        sum_scores=match.sum_scores,
        chip_scores=match.chip_scores,
        rate=settings.rate,
        chip_rate=settings.chip_rate,
    )
    # status も条件にし、この間に再オープンされた対戦へ金額を書き戻さない
    match_repository.update(
        {"_id": match_id, "status": MatchStatus.settled.value},
        {"sum_prices": sum_prices, "sum_prices_with_chip": sum_prices_with_chip},
    )


def _notify_group(to, message):
    """編集したことをLINEグループへ知らせる。

    この時点で編集は保存済みのため、送信上限やグループ退出などで通知できなくても
    編集の失敗としては扱わない。
    """
    try:
        reply_service.push_a_message(to=to, message=message)
    except Exception:
        logger.exception("edit notification failed: group=%s", to)


def _write_audit_log(operator_id, action, target_id, before, after):
    audit_logs_collection.insert_one({
        "operator_line_user_id": operator_id,
        "action": action,
        "target_id": str(target_id),
        "before": before,
        "after": after,
        "created_at": datetime.now(),
    })


@api_blueprint.route("/hanchans/<hanchan_id>", methods=["DELETE"])
@limiter.limit("30/minute")
@require_web_user
def delete_hanchan(web_user, hanchan_id):
    try:
        hanchans = hanchan_repository.find({"_id": ObjectId(hanchan_id)})
    except Exception:
        return make_response(jsonify({"error": "Not found"}), 404)
    if not hanchans:
        return make_response(jsonify({"error": "Not found"}), 404)
    hanchan = hanchans[0]

    err = assert_group_member_via_merge_chain(web_user, hanchan.line_group_id)
    if err:
        return err

    hanchan_repository.update({"_id": hanchan._id}, {"is_deleted": True})
    user_hanchan_repository.delete({"hanchan_id": hanchan._id})

    matches = match_repository.find({"_id": hanchan.match_id})
    if matches:
        sum_scores = hanchan_service.sum_converted_scores_by_match_id(hanchan.match_id)
        match_repository.update({"_id": hanchan.match_id}, {"sum_scores": sum_scores})
        _recalc_settlement(hanchan.match_id)
        _notify_group(
            to=hanchan.line_group_id,
            message="[Web] 半荘データが削除されました。",
        )

    _write_audit_log(
        web_user.linked_line_user_id,
        "delete_hanchan",
        hanchan._id,
        {"is_deleted": False},
        {"is_deleted": True},
    )
    return jsonify({"ok": True})


@api_blueprint.route("/hanchans/<hanchan_id>/scores", methods=["PUT"])
@limiter.limit("30/minute")
@require_web_user
def update_hanchan_scores(web_user, hanchan_id):
    try:
        hanchans = hanchan_repository.find({"_id": ObjectId(hanchan_id)})
    except Exception:
        return make_response(jsonify({"error": "Not found"}), 404)
    if not hanchans:
        return make_response(jsonify({"error": "Not found"}), 404)
    hanchan = hanchans[0]

    err = assert_group_member_via_merge_chain(web_user, hanchan.line_group_id)
    if err:
        return err

    body = request.get_json(silent=True) or {}
    try:
        new_raw_scores = {k: int(v) for k, v in body.get("raw_scores", {}).items()}
    except (ValueError, TypeError):
        return make_response(jsonify({"error": "素点は整数で指定してください"}), 400)

    # config の取得: 対戦作成時の設定を優先する(submit_hanchan_use_case.pyと同様。
    # FEZ-66 Phase D)。settings未設定(旧データ)はグループの現在の設定にフォールバックする。
    matches = match_repository.find({"_id": hanchan.match_id})
    match_settings = matches[0].settings if matches else None
    setting = match_settings or group_setting_service.find_or_create(hanchan.line_group_id)
    num_of_players = setting.num_of_players

    if len(new_raw_scores) != num_of_players:
        return make_response(jsonify({"error": f"{num_of_players}人分の素点が必要です"}), 400)
    total = sum(new_raw_scores.values())
    expected_total = setting.starting_points * num_of_players
    if not (expected_total <= total <= expected_total + 99):
        return make_response(jsonify({"error": f"素点の合計が不正です: {total}"}), 400)
    if len(set(new_raw_scores.values())) != num_of_players:
        return make_response(jsonify({"error": "同点は許可されていません"}), 400)

    tobashita_id = None
    if any(v < 0 for v in new_raw_scores.values()):
        # 飛ばした人は素点から判断できないため、LINE と同じく必ず指定させる。
        # null は「誰も飛ばしていない」(飛び賞なし)を表す。
        if "tobashita_player_id" not in body:
            return make_response(jsonify({"error": "飛ばした人を指定してください"}), 400)
        tobashita_id = body["tobashita_player_id"]
        if tobashita_id is not None and (
            not isinstance(tobashita_id, str) or new_raw_scores.get(tobashita_id, 0) <= 0
        ):
            return make_response(
                jsonify({"error": "飛ばした人は素点がプラスの参加者から指定してください"}), 400,
            )
    new_converted = calculate_service.run(
        points=new_raw_scores,
        ranking_prize=setting.ranking_prize,
        tobi_prize=setting.tobi_prize,
        rounding_method=setting.rounding_method,
        tobashita_player_id=tobashita_id,
        return_points=setting.return_points,
    )

    sorted_items = sorted(new_raw_scores.items(), key=lambda x: x[1], reverse=True)
    new_results = [
        UserHanchanResult(line_user_id=uid, point=score, rank=i + 1)
        for i, (uid, score) in enumerate(sorted_items)
    ]

    before = {
        "raw_scores": hanchan.raw_scores,
        "converted_scores": hanchan.converted_scores,
    }
    hanchan_repository.update({"_id": hanchan._id}, {
        "raw_scores": new_raw_scores,
        "converted_scores": new_converted,
        "results": new_results,
    })

    for r in new_results:
        existing_uhs = user_hanchan_repository.find({
            "hanchan_id": hanchan._id,
            "line_user_id": r.line_user_id,
        })
        if existing_uhs:
            user_hanchan_repository.update(
                {"_id": existing_uhs[0]._id},
                {"point": new_converted[r.line_user_id], "rank": r.rank},
            )

    sum_scores = hanchan_service.sum_converted_scores_by_match_id(hanchan.match_id)
    match_repository.update({"_id": hanchan.match_id}, {"sum_scores": sum_scores})
    _recalc_settlement(hanchan.match_id)

    _notify_group(
        to=hanchan.line_group_id,
        message="[Web] 半荘データが修正されました。",
    )
    _write_audit_log(
        web_user.linked_line_user_id,
        "update_hanchan_scores",
        hanchan._id,
        before,
        {
            "raw_scores": new_raw_scores,
            "converted_scores": new_converted,
            "tobashita_player_id": tobashita_id,
        },
    )
    return jsonify({"ok": True})


@api_blueprint.route("/matches/<match_id>", methods=["DELETE"])
@limiter.limit("30/minute")
@require_web_user
def delete_match(web_user, match_id):
    try:
        matches = match_repository.find({"_id": ObjectId(match_id)})
    except Exception:
        return make_response(jsonify({"error": "Not found"}), 404)
    if not matches:
        return make_response(jsonify({"error": "Not found"}), 404)
    match = matches[0]

    err = assert_group_member_via_merge_chain(web_user, match.line_group_id)
    if err:
        return err

    match_repository.update({"_id": match._id}, {"is_deleted": True})
    hanchan_service.disable_by_match_id(match._id)

    _notify_group(
        to=match.line_group_id,
        message="[Web] 対戦データが削除されました。",
    )
    _write_audit_log(
        web_user.linked_line_user_id,
        "delete_match",
        match._id,
        {"is_deleted": False},
        {"is_deleted": True},
    )
    return jsonify({"ok": True})


@api_blueprint.route("/matches/<match_id>/chips", methods=["PUT"])
@limiter.limit("30/minute")
@require_web_user
def update_match_chips(web_user, match_id):
    try:
        matches = match_repository.find({"_id": ObjectId(match_id)})
    except Exception:
        return make_response(jsonify({"error": "Not found"}), 404)
    if not matches:
        return make_response(jsonify({"error": "Not found"}), 404)
    match = matches[0]

    err = assert_group_member_via_merge_chain(web_user, match.line_group_id)
    if err:
        return err

    body = request.get_json(silent=True) or {}
    try:
        new_chip_scores = {k: int(v) for k, v in body.get("chip_scores", {}).items()}
    except (ValueError, TypeError):
        return make_response(jsonify({"error": "チップ数は整数で指定してください"}), 400)

    chip_total = sum(new_chip_scores.values())
    if chip_total != 0:
        return make_response(
            jsonify({"error": f"チップの合計が{chip_total:+d}です。0になるようにしてください"}), 400,
        )

    before = {"chip_scores": match.chip_scores}
    match_repository.update({"_id": match._id}, {"chip_scores": new_chip_scores})
    _recalc_settlement(match._id)

    _notify_group(
        to=match.line_group_id,
        message="[Web] チップデータが修正されました。",
    )
    _write_audit_log(
        web_user.linked_line_user_id,
        "update_chips",
        match._id,
        before,
        {"chip_scores": new_chip_scores},
    )
    return jsonify({"ok": True})
