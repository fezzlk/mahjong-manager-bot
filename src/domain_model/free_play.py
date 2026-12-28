"""個人のフリー記録用のルールと得点計算。LINEユーザーを対戦相手として作らない。"""
from collections import Counter

from application_service.calculate_service import CalculateService
from domain_model.constants import ROUNDING_METHOD_LIST

SEATS = ("自分", "上家", "対面", "下家")
DEFAULT_RULE = {
    "starting_points": 25000,
    "return_points": 30000,
    "ranking_prize": [20, 10, -10, -20],
    "rounding_method": 1,
    "tobi_prize": 0,
}


def validate_rule(rule):
    if not isinstance(rule.get("name"), str) or not 1 <= len(rule["name"].strip()) <= 40:
        raise ValueError("ルール名は1〜40文字で入力してください。")
    for key in ("starting_points", "return_points"):
        value = rule.get(key)
        if type(value) is not int or not 1000 <= value <= 100000 or value % 1000:
            raise ValueError("開始点・返し点は1,000〜100,000の1,000点単位で入力してください。")
    if rule["return_points"] < rule["starting_points"]:
        raise ValueError("返し点は開始点以上にしてください。")
    prizes = rule.get("ranking_prize")
    if (not isinstance(prizes, list) or len(prizes) != 4
            or any(type(p) is not int or abs(p) > 1000 for p in prizes)
            or prizes != sorted(prizes, reverse=True) or sum(prizes) != 0):
        raise ValueError("ウマは1〜4位の順に整数4つ、合計0で入力してください（例: 20 10 -10 -20）。")
    if type(rule.get("rounding_method")) is not int or rule["rounding_method"] not in range(len(ROUNDING_METHOD_LIST)):
        raise ValueError("端数処理を選び直してください。")
    if type(rule.get("tobi_prize")) is not int or not 0 <= rule["tobi_prize"] <= 1000:
        raise ValueError("飛び賞は0〜1,000で入力してください。0で無効になります。")


def validate_scores(rule, scores):
    if not isinstance(scores, list) or len(scores) != 4 or any(type(p) is not int or abs(p) > 1000000 for p in scores):
        raise ValueError("自分・上家・対面・下家の4人分の素点を入力してください。")
    expected = rule["starting_points"] * 4
    if sum(scores) != expected:
        raise ValueError(f"素点の合計が{sum(scores):,}点です。合計{expected:,}点になるよう入力し直してください。")


def tied_seats(scores, order):
    """未指定の同点者のうち、先に順位を決める点数帯を返す。"""
    counts = Counter(scores)
    for point in sorted(counts, reverse=True):
        seats = [i for i, p in enumerate(scores) if p == point and i not in order]
        if counts[point] > 1 and len(seats) > 1:
            return seats
    return []


def calculate_record(rule, scores, tie_order=None, tobi_receiver=None):
    validate_rule(rule)
    validate_scores(rule, scores)
    order = list(tie_order or [])
    if len(set(order)) != len(order) or any(type(i) is not int or i not in range(4) for i in order):
        raise ValueError("同点者の順位を選び直してください。")
    if tied_seats(scores, order):
        raise ValueError("同点者の順位を指定してください。")
    # 同点者は指定順に先に置く。最後の1人は残りの席として確定する。
    priority = order + [i for i in range(4) if i not in order]
    ranked = sorted(priority, key=lambda i: -scores[i])
    if rule["tobi_prize"] and min(scores) < 0:
        if type(tobi_receiver) is not int or tobi_receiver not in range(4) or scores[tobi_receiver] <= 0:
            raise ValueError("飛び賞の受取人を選んでください。")
    else:
        tobi_receiver = None
    points = {str(i): scores[i] for i in ranked}
    converted = CalculateService().run(
        points, rule["ranking_prize"], tobi_prize=rule["tobi_prize"],
        rounding_method=rule["rounding_method"], return_points=rule["return_points"],
        tobashita_player_id=str(tobi_receiver) if tobi_receiver is not None else None,
    )
    return {
        "rank": ranked.index(0) + 1,
        "raw_score": scores[0],
        "point": converted["0"],
        "converted_scores": [converted[str(i)] for i in range(4)],
    }
