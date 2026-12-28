from typing import Dict, Optional

from bson.errors import InvalidId
from bson.objectid import ObjectId

from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.group import GroupMode
from domain_model.entities.match import Match, MatchStatus
from domain_model.jst import to_jst
from domain_service import (
    group_service,
    group_setting_service,
    match_service,
    user_service,
)
from use_cases.utility.input_point_use_case import InputPointUseCase


class ReplyApplyBadaiUseCase:
    def execute(self, badai: str) -> None:
        """_badai <金額>: 直前の対戦に場代を適用した最終会計を表示する(手打ち、後方互換)。"""
        amount = self._parse(badai)
        if amount is None:
            return

        line_group_id = request_info_service.req_line_group_id

        latest_match = match_service.find_latest_one(line_group_id=line_group_id)

        if latest_match is None:
            reply_service.add_message("まだ対戦結果がありません。")
            return

        if (
            latest_match.sum_prices_with_chip is None
            or len(latest_match.sum_prices_with_chip) == 0
        ):
            reply_service.add_message(
                "現在進行中の対戦があります。対戦を終了するには「_finish」と送信してください。",
            )
            return

        reply_service.add_message("直前の対戦の最終会計を表示します。")
        self._show(line_group_id, latest_match, amount)

    def start(self) -> None:
        """_badai_start?to=<match_id>: 精算結果の「場代を入力」ボタンから場代入力モードに入る。"""
        line_group_id = request_info_service.req_line_group_id
        match_id = request_info_service.params.get("to")
        group = group_service.find_one_by_line_group_id(line_group_id=line_group_id)
        if group is None:
            reply_service.add_message(
                "グループが登録されていません。招待し直してください。",
            )
            return

        target_match = self._find_settled_match(line_group_id, match_id)
        if target_match is None:
            reply_service.add_message("指定された対戦が見つかりません。")
            return

        # group.modeはグループ全体で1つしか持てないため、他の入力中は開始しない。
        # 別の対戦の場代入力中も、黙って対象を差し替えると入力中の金額が
        # 違う対戦に適用されてしまうため拒否する(同じ対戦なら案内し直す)。
        badai_modes = (GroupMode.badai_input.value, GroupMode.badai_food_input.value)
        if group.mode in badai_modes and group.badai_match_id != target_match._id:
            reply_service.add_message(
                "別の対戦の場代を入力中です。金額を送るか「中断する」を押してから実行してください。",
            )
            return
        if group.mode not in (GroupMode.wait.value, *badai_modes):
            reply_service.add_message(
                "現在、別の入力が進行中のため場代を入力できません。入力が完了してから実行してください。",
            )
            return

        if group.mode == GroupMode.wait.value:
            group.badai_personal_expenses = {}
            group.mode = GroupMode.badai_input.value
            group.badai_match_id = target_match._id
            group_service.update(group)
        if group.mode == GroupMode.badai_food_input.value:
            self._food_prompt(group)
            return
        self._total_prompt(group)

    def _total_prompt(self, group, message: str = "") -> None:
        prompt = "食事代を含む会計の合計金額を数字で送ってください。(例: 5000)"
        if not group.badai_personal_expenses:
            prompt = (
                "場代の合計金額を数字で送ってください。(例: 5000)\n"
                "食事代を本人負担にする場合は「個人ごとの食事代を分ける」を押してください。"
            )
        if message:
            prompt = message + "\n" + prompt
        reply_service.add_badai_total_prompt(prompt, group.badai_match_id)

    def start_food(self) -> None:
        group = group_service.find_one_by_line_group_id(request_info_service.req_line_group_id)
        if (
            group is None
            or group.mode != GroupMode.badai_input.value
            or str(group.badai_match_id) != request_info_service.params.get("to")
        ):
            reply_service.add_message("この場代入力は終了しています。場代入力からやり直してください。")
            return
        if self._find_settled_match(group.line_group_id, group.badai_match_id) is None:
            self._clear(group)
            reply_service.add_message("対象の対戦が見つかりません。精算からやり直してください。")
            return
        if not group_service.start_badai_food(group):
            reply_service.add_message("この場代入力は終了しています。場代入力からやり直してください。")
            return
        self._food_prompt(group)

    def _food_prompt(self, group, message: str = "") -> None:
        setting = group_setting_service.find_or_create(group.line_group_id)
        lines = [message] if message else []
        lines.append(
            "食事をした人は、自分の食事代の合計を数字で送ってください。(例: 600)\n"
            "数字の再送信で訂正、0または - で取消できます。\n"
            "点数入力と同じように、メンションで代理入力・取消もできます。",
        )
        for user_id, amount in group.badai_personal_expenses.items():
            if amount:
                name = user_service.get_name_by_line_user_id(user_id) or "友達未登録"
                lines.append(f"{name}: {amount}{setting.unit}")
        lines.append("入力が済んだら「合計額を入力」を押してください。食事がなければそのまま押せます。")
        reply_service.add_badai_food_prompt("\n".join(lines), group.badai_match_id)

    def input_food(self, text: str) -> None:
        group = group_service.find_one_by_line_group_id(request_info_service.req_line_group_id)
        if group is None or group.mode != GroupMode.badai_food_input.value:
            return
        match = self._find_settled_match(group.line_group_id, group.badai_match_id)
        if match is None:
            self._clear(group)
            reply_service.add_message("対象の対戦が見つかりません。精算からやり直してください。")
            return
        try:
            user_id, amount = InputPointUseCase().execute(text.strip())
        except ValueError:
            self._food_prompt(group, "食事代は0以上の整数で入力してください。")
            return
        if user_id is None:
            # 入力エラーにも操作ボタンを付け直す。
            error = reply_service.texts.pop().text
            self._food_prompt(group, error)
            return
        if user_id not in (match.sum_prices_with_chip or {}):
            self._food_prompt(group, "この対戦の参加者の食事代だけを入力できます。")
            return
        if amount is not None and amount < 0:
            self._food_prompt(group, "食事代は0以上の整数で入力してください。")
            return
        if not group_service.set_badai_expense(group, user_id, amount or 0):
            reply_service.add_message("食事代の入力は終了しています。場代入力からやり直してください。")
            return
        self._food_prompt(group_service.find_one_by_line_group_id(group.line_group_id))

    def start_total(self) -> None:
        group = group_service.find_one_by_line_group_id(request_info_service.req_line_group_id)
        if (
            group is None
            or group.mode != GroupMode.badai_food_input.value
            or str(group.badai_match_id) != request_info_service.params.get("to")
        ):
            reply_service.add_message("この食事代入力は終了しています。場代入力からやり直してください。")
            return
        if self._find_settled_match(group.line_group_id, group.badai_match_id) is None:
            self._clear(group)
            reply_service.add_message("対象の対戦が見つかりません。精算からやり直してください。")
            return
        if not group_service.start_badai_total(group):
            reply_service.add_message("この食事代入力は終了しています。場代入力からやり直してください。")
            return
        self._total_prompt(group)

    @staticmethod
    def _clear(group) -> None:
        group.mode = GroupMode.wait.value
        group.badai_match_id = None
        group.badai_personal_expenses = {}
        group_service.update(group)

    def input(self, text: str) -> None:
        """badai_inputモード中に送られた金額で、対象の対戦の最終会計を表示する。"""
        line_group_id = request_info_service.req_line_group_id
        group = group_service.find_one_by_line_group_id(line_group_id=line_group_id)
        if group is None:
            reply_service.add_message(
                "グループが登録されていません。招待し直してください。",
            )
            return

        if group.mode != GroupMode.badai_input.value:
            return
        amount = self._parse(text)
        if amount is None:
            error = reply_service.texts.pop().text
            self._total_prompt(group, error)
            return
        target_match = match_service.find_one_by_id(group.badai_match_id)

        if (
            target_match is None
            or target_match.line_group_id != line_group_id
            or target_match.status != MatchStatus.settled.value
        ):
            # 入力待ちの間に再オープン・削除された場合など
            self._clear(group)
            reply_service.add_message("対象の対戦が見つかりません。精算からやり直してください。")
            return

        expenses = group.badai_personal_expenses
        if not set(expenses).issubset(target_match.sum_prices_with_chip or {}):
            self._clear(group)
            reply_service.add_message("対象の対戦の参加者が変わりました。場代入力からやり直してください。")
            return
        if amount < sum(expenses.values()):
            self._total_prompt(
                group,
                "合計金額が食事代の合計より少なくなっています。食事代を含む合計金額を入力してください。",
            )
            return
        self._clear(group)
        reply_service.add_message("場代込みの最終会計を表示します。")
        self._show(line_group_id, target_match, amount, expenses)

    def _parse(self, text: str) -> Optional[int]:
        text = text.strip().replace(",", "")
        if not text.isdecimal():
            reply_service.add_message(
                "場代は自然数で入力してください。",
            )
            return None
        return int(text)

    def _find_settled_match(self, line_group_id: str, match_id) -> Optional[Match]:
        if not match_id:
            return None
        try:
            match = match_service.find_one_by_id(ObjectId(match_id))
        except InvalidId:
            return None
        if (
            match is None
            or match.line_group_id != line_group_id
            or match.status != MatchStatus.settled.value
        ):
            return None
        return match

    def _show(
        self, line_group_id: str, match: Match, badai: int,
        personal_expenses: Optional[Dict[str, int]] = None,
    ) -> None:
        player_count = len(match.sum_prices_with_chip or {})
        if not player_count:
            reply_service.add_message("対戦の精算結果がありません。精算からやり直してください。")
            return
        personal_expenses = personal_expenses or {}
        food_total = sum(personal_expenses.values())
        shared_badai = badai - food_total

        setting = group_setting_service.find_or_create(line_group_id)
        unit = setting.unit

        badai_per_player = shared_badai // player_count
        fraction = shared_badai % player_count
        if fraction != 0:
            badai_per_player += 1
            fraction -= player_count
        str_fraction = "" if fraction == 0 else str(fraction) + unit

        str_each_price = []
        for u_id, p in match.sum_prices_with_chip.items():
            name = user_service.get_name_by_line_user_id(u_id) or "友達未登録"
            food = personal_expenses.get(u_id, 0)
            detail = f" (食事代{food}{unit}を含む)" if food else ""
            str_each_price.append(f"{name}: {p - badai_per_player - food}{unit}{detail}")

        food_summary = f"会計合計: {badai}{unit} / 食事代: {food_total}{unit}\n" if food_total else ""

        reply_service.add_message(
            "対戦開始日: "
            + to_jst(match.created_at).strftime("%Y年%m月%d日")
            + "\n"
            + food_summary
            + f"場代: {shared_badai}{unit}({badai_per_player}{unit}×{player_count}人{str_fraction})"
            + "\n"
            + "\n".join(str_each_price),
        )
