from typing import Dict, List, Tuple

from domain_model.constants import RoundingMethod

from .interfaces.i_calculate_service import ICalculateService


class CalculateService(ICalculateService):
    def run(
        self,
        points: Dict[str, int],
        ranking_prize: List[int],
        tobi_prize: int = 0,
        rounding_method: int = None,
        tobashita_player_id: str = None,
        return_points: int = 30000,
    ) -> Dict[str, int]:
        sorted_points: list[tuple[str, int]] = sorted(
            points.items(), key=lambda x: x[1], reverse=True,
        )
        sorted_prize = sorted(
            ranking_prize,
            reverse=True,
        )

        result, tobasare_players = self.convert_raw_score(
            sorted_points,
            rounding_method=rounding_method,
            return_points=return_points,
        )
        is_tobi = not (tobashita_player_id is None or tobashita_player_id == "")

        # 順位点、飛び賞加算
        for i, t in enumerate(sorted_points):
            # 順位点
            result[t[0]] += sorted_prize[i]
            # 飛び賞
            if is_tobi:
                if t[0] in tobasare_players:
                    result[t[0]] -= tobi_prize
                if t[0] == tobashita_player_id:
                    result[t[0]] += tobi_prize * len(tobasare_players)

        return result

    def calculate_prices(
        self,
        sum_scores: Dict[str, int],
        chip_scores: Dict[str, int],
        rate: int,
        chip_rate: int,
    ) -> Tuple[Dict[str, int], Dict[str, int]]:
        """対戦の精算金額を (チップ抜き, チップ込み) で返す。"""
        sum_prices: Dict[str, int] = {}
        sum_prices_with_chip: Dict[str, int] = {}
        # チップ設定が有効な場合のみチップを加算
        chips = {u: c for u, c in chip_scores.items() if c != 0} if chip_rate != 0 else {}
        # 半荘の削除などで得点がなくなり、チップだけが残った人も含める。
        # 除くと、その人の分だけ精算の合計が0にならない。
        for line_user_id in dict.fromkeys([*sum_scores, *chips]):
            converted_score = sum_scores.get(line_user_id, 0)
            chip_score = chips.get(line_user_id, 0)
            sum_prices[line_user_id] = converted_score * rate * 10
            # チップを累計ポイントに加算してからレートを掛ける
            sum_prices_with_chip[line_user_id] = (converted_score + chip_score) * rate * 10
        return sum_prices, sum_prices_with_chip

    def convert_raw_score(
        self,
        sorted_points: List[Tuple[str, int]],
        rounding_method: int = None,
        return_points: int = 30000,
    ) -> Tuple[Dict[str, int], List[str]]:
        converted_score = {}
        tobasare_players = []

        # 計算方法に合わせて点数調整用の adjuster(丸めの境界値の調整) と padding(端数調整) を設定
        # rounding_method は ROUNDING_METHOD_LIST のインデックス(int)
        padding = 0
        # 丸め計算を正の数域で行うための安全オフセット(実装都合の定数で、持ち点・返し点の
        # 慣習には依存しない。以下の計算式で必ず打ち消されるため値そのものに意味はない)
        safety_offset = 1_000_000
        adjuster = safety_offset
        # 五捨六入 (index=1)
        if rounding_method == RoundingMethod.go_san_roku:
            padding = 400
        # 四捨五入 (index=2)
        elif rounding_method == RoundingMethod.go_sha_go_nyu:
            padding = 500
        # 切り捨て (index=3)
        elif rounding_method == RoundingMethod.floor:
            padding = 0
        # 切り上げ (index=4)
        elif rounding_method == RoundingMethod.ceil:
            padding = 999
        # 返し点以下切り上げ/以上切り捨て (index=0 or デフォルト)
        else:
            adjuster = -return_points

        # 2位以下(3人麻雀なら2~3位、4人麻雀なら2~4位)
        for t in sorted_points[1:]:
            player = t[0]
            point = t[1]
            # 点数がマイナスの場合、飛ばされたプレイヤーリストに追加する
            if point < 0:
                tobasare_players.append(player)

            # 返し点以下切り上げ/切り捨ての場合、一時的にreturn_points点を引き、intの丸めを利用する
            # ex. 切り上げ: int(-10100/1000) -> -10000, 切り捨て: int(10100/1000) -> 10000
            # その他の場合、マイナス点の場合の丸め方をプラスの丸め方に合わせるため、一時的にsafety_offset足す
            converted_score[player] = (
                int((point + adjuster + padding) / 1000)
                - (return_points // 1000)
                - (adjuster // 1000)
            )

        # 1位(他プレイヤーの点数合計×(-1))
        converted_score[sorted_points[0][0]] = -1 * sum(converted_score.values())

        return converted_score, tobasare_players
