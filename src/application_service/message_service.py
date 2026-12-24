import random
import re
from datetime import datetime
from typing import Dict, Optional, Tuple

from domain_model.entities.match import Match
from domain_model.jst import from_jst, now_jst, to_jst
from domain_service import (
    user_service,
)

from .interfaces.i_message_service import IMessageService

DATE_FORMAT_ERROR_MESSAGES = (
    "日付は以下のフォーマットで入力してください。",
    "[日付の入力方法]\n\nYYYY年MM月DD日\n→ YYYYMMDD\n\n20YY年MM月DD日\n→ YYMMDD\n\n今年MM月DD日\n→ MMDD\n\n今月DD日\n→ DD",
)

KANSUJI = ["一", "二", "三", "四", "五", "六", "七", "八", "九"]
HAI = (
    [k + "萬" for k in KANSUJI]
    + [k + "筒" for k in KANSUJI]
    + [k + "索" for k in KANSUJI]
    + ["白", "發", "中", "東", "南", "西", "北"]
)
han1 = [
    "リーチ",
    "一発",
    "ツモ",
    "平和",
    "断么九",
    "飜牌",
    "一盃口",
    "嶺上開花",
    "槍槓",
    "海底",
    "河底",
]
han2 = [
    "ダブルリーチ",
    "三色同順",
    "一気通貫",
    "対々和",
    "三暗刻",
    "三槓子",
    "全帯么",
    "混老頭",
    "小三元",
    "七対子",
]
han3 = ["二盃口", "混一色", "純全帯么"]
han6 = ["清一色"]
yakuman = [
    "四暗刻",
    "大三元",
    "国士無双",
    "四喜和",
    "字一色",
    "九連宝燈",
    "緑一色",
    "清老頭",
    "四槓子",
    "天和",
    "地和",
]
yaku_list = han1 + han2 + han3 + han6 + yakuman


wait_messages = [
    "雑談してる暇があったら麻雀の勉強をしましょう。",
    "自己分析が大事です。",
    "今日は七対子を積極的に狙いましょう。",
    "まずは平和・断么九",
    "今日は役満が出そうです！(誰がとは言いませんが)",
    "攻めて攻めて攻めまくりましょう！",
    "裏目ってもめげない姿勢！",
    "まもなく天和が訪れるでしょう。",
    "積極的に槓しましょう！",
    "積極的に鳴きましょう！",
    "テンパイ即リー",
]

finish_hanchan_messages = [
    "今回の結果に一喜一憂せず次の戦いに望んでください。",
    "次の半荘で役満が出る予感...",
    "今回の反省点を次に活かしましょう",
    "エンターテイメント性を重視しましょう！",
]


class MessageService(IMessageService):
    DATE_FORMAT_ERROR_MESSAGES = DATE_FORMAT_ERROR_MESSAGES

    def get_random_hai(
        self,
        line_user_id: str,
    ) -> str:
        now = now_jst()
        random.seed(
            int(now.year + now.month + now.day) + int(re.sub("\\D", "", line_user_id)),
        )

        return random.choice(HAI)

    def get_random_yaku(
        self,
        line_user_id: str,
    ) -> str:
        now = now_jst()
        random.seed(
            int(now.year + now.month + now.day) + int(re.sub("\\D", "", line_user_id)),
        )

        weights_list = (
            [10] * len(han1)
            + [5] * len(han2)
            + [3] * len(han3)
            + [1.5] * len(han6)
            + [0.5] * len(yakuman)
        )

        return random.choices(yaku_list, weights=weights_list, k=1)[0]

    def get_wait_massage(self) -> str:
        return random.choice(wait_messages)

    def get_finish_hanchan_message(self) -> str:
        return random.choice(finish_hanchan_messages)

    def create_show_match_result(self, match: Match, unit: str = "pt", show_name: bool = False) -> str:
        sum_prices_with_chip = match.sum_prices_with_chip
        chip_scores = match.chip_scores
        sum_scores = match.sum_scores

        show_prize_money_list = []
        if show_name:
            show_prize_money_list.append(f"「{match.name or match._id}」")
        has_chip = any(v != 0 for v in chip_scores.values()) if chip_scores else False
        # チップだけが残った人(calculate_prices 参照)も金額に含まれるため表示する
        for line_user_id in dict.fromkeys([*sum_scores, *sum_prices_with_chip]):
            score = sum_scores.get(line_user_id, 0)
            name = user_service.get_name_by_line_user_id(line_user_id) or "友達未登録"
            show_score = ("+" if score > 0 else "") + str(score)
            price = sum_prices_with_chip.get(line_user_id, 0)

            if has_chip:
                chip_count = chip_scores.get(line_user_id, 0)
                chip_str = f" / チップ{('+' if chip_count > 0 else '')}{chip_count}枚"
                detail = f" ({show_score}{chip_str})"
            else:
                detail = f" ({show_score})"

            show_prize_money_list.append(
                f"{name}: {price!s}{unit}{detail}",
            )
        return "\n".join(show_prize_money_list)

    def create_show_converted_scores(
        self,
        converted_scores: Dict[str, int],
        sum_scores: Dict[str, int] = None,
    ) -> str:
        score_text_list = []
        for r in sorted(
            converted_scores.items(),
            key=lambda x: x[1],
            reverse=True,
        ):
            name = user_service.get_name_by_line_user_id(r[0]) or "友達未登録"
            str_score = ("+" if r[1] > 0 else "") + str(r[1])
            if sum_scores is None:
                score_text_list.append(
                    f"{name}: {str_score}",
                )
            else:
                sum_score = sum_scores[r[0]] if r[0] in sum_scores else r[1]
                str_sum_score = ("+" if sum_score > 0 else "") + str(sum_score)
                score_text_list.append(
                    f"{name}: {str_score} ({str_sum_score})",
                )

        return "\n".join(score_text_list)

    def parse_date_from_text(self, date_str: str) -> Tuple[datetime, bool]:
        # 戻り値の二つ目はis invalid。正常に変換できた場合はFalse、フォーマット不正がある場合はTrueを返す。
        result = None

        if date_str is not None:
            try:
                if not date_str.isdecimal():
                    return (None, True)
                if len(date_str) % 2 == 1:
                    date_str = "0" + date_str

                if len(date_str) == 8:
                    year = int(date_str[:4])
                    month = int(date_str[-4:-2])
                    day = int(date_str[-2:])
                elif len(date_str) == 6:
                    year = 2000 + int(date_str[:2])
                    month = int(date_str[-4:-2])
                    day = int(date_str[-2:])
                elif len(date_str) == 4:
                    year = now_jst().year
                    month = int(date_str[-4:-2])
                    day = int(date_str[-2:])
                elif len(date_str) == 2:
                    year = now_jst().year
                    month = now_jst().month
                    day = int(date_str[-2:])
                else:
                    return (None, True)
                result = datetime(year, month, day)
            except Exception:
                return (None, True)

        return (result, False)

    def parse_date_range_from_params(
        self, params: dict,
    ) -> Tuple[Optional[datetime], Optional[datetime], bool]:
        """Params から "from"/"to" キーを読み取り日付を解析する。

        日付は日本時間の0時として扱い、DBの日時と比較できるUTCで返す。

        戻り値: (from_dt, to_dt, is_valid)
        is_valid=False の場合、from_dt/to_dt は None。
        """
        from_str = params.get("from")
        to_str = params.get("to")
        from_dt, from_is_invalid = self.parse_date_from_text(from_str)
        to_dt, to_is_invalid = self.parse_date_from_text(to_str)
        if from_is_invalid or to_is_invalid:
            return None, None, False
        try:
            return (
                from_jst(from_dt) if from_dt is not None else None,
                from_jst(to_dt) if to_dt is not None else None,
                True,
            )
        except OverflowError:
            # 西暦1年1月1日など、UTCに直すと表せない日付
            return None, None, False

    def create_range_message(self, from_dt: datetime, to_dt: datetime) -> str:
        """parse_date_range_from_params が返した範囲(UTC)を日本時間の日付で表す。"""
        range_message = ""
        if from_dt is not None:
            range_message += f"{to_jst(from_dt).strftime('%Y年%m月%d日')}0時から"
        if to_dt is not None:
            range_message += f"{to_jst(to_dt).strftime('%Y年%m月%d日')}0時まで"

        return None if range_message == "" else "範囲指定: " + range_message
