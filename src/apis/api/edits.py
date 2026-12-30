import logging
from datetime import datetime

from bson.objectid import ObjectId
from flask import jsonify, make_response, request

from application_service import calculate_service
from domain_model.entities.match import MatchStatus
from domain_model.entities.user_hanchan import UserHanchanResult
from domain_service import group_service, group_setting_service, hanchan_service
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

# 素点・チップとしてありえない大きさ。DB に保存できる整数の範囲を超える値も、ここで断る
MAX_VALUE = 1_000_000_000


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


def _record_edit_for_group(line_group_id):
    """編集したことを、次にグループへ返信するときに知らせるよう記録する。

    push は送った人数分だけ月間送信数を使うため、編集のたびには送らない。
    この時点で編集は保存済みのため、記録できなくても編集の失敗としては扱わない。
    """
    try:
        group_service.add_pending_web_edits(line_group_id)
    except Exception:
        logger.exception("edit notice was not recorded: group=%s", line_group_id)


def _write_audit_log(operator_id, action, target_id, before, after):
    audit_logs_collection.insert_one({
        "operator_line_user_id": operator_id,
        "action": action,
        "target_id": str(target_id),
        "before": before,
        "after": after,
        "created_at": datetime.now(),
    })


def _read_body():
    """送られた JSON を返す。オブジェクトでなければ空として扱う。"""
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _find_values_problem(values, label):
    """参加者ごとの整数になっているかを確かめ、保存できない理由を返す。保存できるなら None。"""
    # bool は int の一種のため、type で比べて除く
    if not isinstance(values, dict) or any(type(v) is not int for v in values.values()):
        return f"{label}は整数で指定してください"
    if any(abs(v) > MAX_VALUE for v in values.values()):
        return f"{label}の値が大きすぎます"
    return None


def _find_hanchan_players_problem(scores, hanchan):
    """確定済みの半荘の参加者と同じ人の素点かを確かめ、保存できない理由を返す。"""
    if not hanchan.converted_scores:
        return "確定前の半荘は修正できません"
    if set(scores) != set(hanchan.converted_scores):
        return "この半荘の参加者の素点を指定してください"
    return None


def _find_chips_problem(chips, match):
    """チップの対象者と合計を確かめ、保存できない理由を返す。保存できるなら None。"""
    # 半荘を削除されてチップや累計だけが残る人も、参加者として扱う
    players = {*match.chip_scores, *match.sum_scores}
    for hanchan in hanchan_repository.find({"match_id": match._id}):
        players.update(hanchan.raw_scores)
    if not set(chips) <= players:
        return "この対戦の参加者のチップを指定してください"
    total = sum(chips.values())
    if total != 0:
        return f"チップの合計が{total:+d}です。0になるようにしてください"
    return None


def _find_scores_problem(scores, setting):
    """素点の人数・合計・同点を確かめ、保存できない理由を返す。保存できるなら None。"""
    num_of_players = setting.num_of_players
    if len(scores) != num_of_players:
        return f"{num_of_players}人分の素点が必要です"
    total = sum(scores.values())
    expected_total = setting.starting_points * num_of_players
    if not (expected_total <= total <= expected_total + 99):
        return f"素点の合計が不正です: {total}"
    if len(set(scores.values())) != num_of_players:
        return "同点は許可されていません"
    return None


def _find_tobashita_problem(scores, body):
    """飛ばした人の指定を確かめ、保存できない理由を返す。保存できるなら None。

    飛ばした人は素点から判断できないため、LINE と同じく必ず指定させる。
    null は「誰も飛ばしていない」(飛び賞なし)を表す。
    """
    if all(v >= 0 for v in scores.values()):
        return None
    if "tobashita_player_id" not in body:
        return "飛ばした人を指定してください"
    tobashita_id = body["tobashita_player_id"]
    if tobashita_id is not None and (
        not isinstance(tobashita_id, str) or scores.get(tobashita_id, 0) <= 0
    ):
        return "飛ばした人は素点がプラスの参加者から指定してください"
    return None


def _update_user_hanchans(hanchan_id, results, converted_scores):
    """旧形式の結果(user_hanchans)があれば、同じ内容に直す。"""
    for r in results:
        existing = user_hanchan_repository.find({
            "hanchan_id": hanchan_id,
            "line_user_id": r.line_user_id,
        })
        if existing:
            user_hanchan_repository.update(
                {"_id": existing[0]._id},
                {"point": converted_scores[r.line_user_id], "rank": r.rank},
            )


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
        _record_edit_for_group(hanchan.line_group_id)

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

    body = _read_body()
    new_raw_scores = body.get("raw_scores")

    # config の取得: 対戦作成時の設定を優先する(submit_hanchan_use_case.pyと同様。
    # FEZ-66 Phase D)。settings未設定(旧データ)はグループの現在の設定にフォールバックする。
    matches = match_repository.find({"_id": hanchan.match_id})
    match_settings = matches[0].settings if matches else None
    setting = match_settings or group_setting_service.find_or_create(hanchan.line_group_id)

    problem = (
        _find_values_problem(new_raw_scores, "素点")
        or _find_scores_problem(new_raw_scores, setting)
        or _find_hanchan_players_problem(new_raw_scores, hanchan)
        or _find_tobashita_problem(new_raw_scores, body)
    )
    if problem:
        return make_response(jsonify({"error": problem}), 400)
    is_tobi = any(v < 0 for v in new_raw_scores.values())
    tobashita_id = body["tobashita_player_id"] if is_tobi else None

    new_converted = calculate_service.run(
        points=new_raw_scores,
        ranking_prize=setting.ranking_prize,
        tobi_prize=setting.tobi_prize,
        rounding_method=setting.rounding_method,
        tobashita_player_id=tobashita_id,
        return_points=setting.return_points,
    )
    new_results = UserHanchanResult.rank_all(new_raw_scores)

    before = {
        "raw_scores": hanchan.raw_scores,
        "converted_scores": hanchan.converted_scores,
    }
    hanchan_repository.update({"_id": hanchan._id}, {
        "raw_scores": new_raw_scores,
        "converted_scores": new_converted,
        "results": new_results,
    })

    _update_user_hanchans(hanchan._id, new_results, new_converted)

    sum_scores = hanchan_service.sum_converted_scores_by_match_id(hanchan.match_id)
    match_repository.update({"_id": hanchan.match_id}, {"sum_scores": sum_scores})
    _recalc_settlement(hanchan.match_id)

    _record_edit_for_group(hanchan.line_group_id)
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

    _record_edit_for_group(match.line_group_id)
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

    new_chip_scores = _read_body().get("chip_scores")
    problem = _find_values_problem(new_chip_scores, "チップ数") or _find_chips_problem(
        new_chip_scores, match,
    )
    if problem:
        return make_response(jsonify({"error": problem}), 400)

    before = {"chip_scores": match.chip_scores}
    match_repository.update({"_id": match._id}, {"chip_scores": new_chip_scores})
    _recalc_settlement(match._id)

    _record_edit_for_group(match.line_group_id)
    _write_audit_log(
        web_user.linked_line_user_id,
        "update_chips",
        match._id,
        before,
        {"chip_scores": new_chip_scores},
    )
    return jsonify({"ok": True})
