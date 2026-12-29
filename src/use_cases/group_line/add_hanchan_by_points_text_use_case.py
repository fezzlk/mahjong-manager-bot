import re
from typing import Dict, List, Optional, Tuple

from application_service import reply_service, request_info_service
from domain_model.entities.group import Group, GroupMode
from domain_model.entities.group_setting import EmbeddedGroupSettings
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.match import Match, MatchStatus
from domain_service import (
    group_service,
    hanchan_service,
    match_service,
    user_group_service,
    user_service,
)
from repositories import group_repository, hanchan_repository, match_repository
from use_cases.group_line.submit_hanchan_use_case import SubmitHanchanUseCase


class AddHanchanByPointsTextUseCase:
    """Import the raw-score reply emitted by AddPointByTextUseCase."""

    @staticmethod
    def parse_reply(text) -> Optional[List[Tuple[str, int]]]:
        if not isinstance(text, str):
            return None
        rows = text.strip().splitlines()
        # One name:number is too ambiguous to recognize as a pasted reply.
        if len(rows) < 2:
            return None
        parsed = []
        for row in rows:
            match = re.fullmatch(r"(.+): (-?(?:0|[1-9][0-9]{0,8}))", row)
            if match is None:
                return None
            parsed.append((match[1], int(match[2])))
        return parsed

    def execute(self, text) -> None:
        rows = self.parse_reply(text)
        if rows is None:
            reply_service.add_message(
                "Botが返信した全員分の素点一覧を、そのまま貼り付けてください。",
            )
            return
        line_group_id = request_info_service.req_line_group_id
        group = group_service.find_one_by_line_group_id(line_group_id)
        if group is None:
            reply_service.add_message(
                "グループが登録されていません。招待し直してください。",
            )
            return
        if group.mode not in (GroupMode.wait.value, GroupMode.input.value):
            reply_service.add_message(
                "現在の入力を終了してから、素点一覧を貼り付けてください。",
            )
            return
        target, problem = self._find_destination(group)
        if problem is not None:
            reply_service.add_message(problem)
            return

        # Validate before creating or modifying matches/half-games.
        setting = (
            (target.settings if target else None)
            or group.settings
            or EmbeddedGroupSettings()
        )
        points, problem = self._resolve_points(line_group_id, rows, setting)
        if problem is not None:
            reply_service.add_message(problem)
            return
        existing = (
            hanchan_service.find_one_by_id(target.active_hanchan_id) if target else None
        )
        if (
            target
            and target.active_hanchan_id is not None
            and not self._is_empty_hanchan_of(existing, target)
        ):
            reply_service.add_message(
                "入力途中の半荘があります。先に現在の入力を完了してください。上書きしていません。",
            )
            return

        if target is None:
            target = match_service.create_with_line_group_id(
                line_group_id, settings=setting,
            )
        claimed = group_repository.update(
            {
                "_id": group._id,
                "active_match_id": group.current_input_match_id,
                "mode": group.mode,
            },
            {"active_match_id": target._id, "mode": GroupMode.input.value},
        )
        if not claimed:
            reply_service.add_message(
                "入力先が変わりました。登録先を確認して貼り付け直してください。",
            )
            return
        hanchan = (
            self._fill(existing, points) if existing else self._create_active(target, points)
        )
        if hanchan is None:
            return
        SubmitHanchanUseCase().execute(
            expected_match_id=target._id,
            expected_hanchan_id=hanchan._id,
        )

    @staticmethod
    def _find_destination(group: Group) -> Tuple[Optional[Match], Optional[str]]:
        """(登録先の対戦, 登録できない理由) を返す。どちらも None なら、新しい対戦に登録する。"""
        # current_input_match_id は半荘の確定後も残るため、入力中のときだけ登録先とみなす
        if group.mode == GroupMode.input.value:
            target = match_service.find_one_by_id(group.current_input_match_id)
            if target is not None:
                if (
                    target.line_group_id != group.line_group_id
                    or target.status != MatchStatus.open.value
                ):
                    return None, "入力開始から登録先の対戦を選び直してください。"
                return target, None
        matches = match_service.find_all_open_by_line_group_id(group.line_group_id)
        if len(matches) > 1:
            return None, "入力開始から登録先の対戦を選び、素点一覧をもう一度貼り付けてください。"
        return (matches[0] if matches else None), None

    @staticmethod
    def _resolve_points(
        line_group_id: str, rows: List[Tuple[str, int]], setting: EmbeddedGroupSettings,
    ) -> Tuple[Dict[str, int], Optional[str]]:
        """(LINE の利用者 ID ごとの素点, 登録できない理由) を返す。"""
        if len(rows) != setting.num_of_players:
            return {}, f"{setting.num_of_players}人分の素点一覧を貼り付けてください。登録していません。"
        player_ids = user_group_service.find_line_user_ids_by_line_group_ids(
            group_service.get_effective_line_group_ids(line_group_id),
        )
        points: Dict[str, int] = {}
        for name, point in rows:
            user_id = user_service.get_line_user_id_by_name(name, player_ids)
            if user_id is None or name == "友達未登録" or user_id in points:
                return {}, (
                    "このグループで対戦したことがない・同名・重複のため、名前を特定できません。"
                    "通常の点数入力を使ってください。登録していません。"
                )
            points[user_id] = point
        total = sum(points.values())
        expected_total = setting.starting_points * setting.num_of_players
        if not expected_total <= total <= expected_total + 99:
            return {}, f"点数の合計が{total}点です。合計{expected_total}点+αを確認してください。登録していません。"
        if len(set(points.values())) != setting.num_of_players:
            return {}, "同点のユーザーがいます。上家が高くなるよう修正してください。登録していません。"
        return points, None

    @staticmethod
    def _is_empty_hanchan_of(hanchan: Optional[Hanchan], match: Match) -> bool:
        """Match の半荘で、まだ誰の点数も入っていないか。"""
        return (
            hanchan is not None
            and not hanchan.raw_scores
            and not hanchan.converted_scores
            and hanchan.match_id == match._id
            and hanchan.line_group_id == match.line_group_id
        )

    @staticmethod
    def _fill(hanchan: Hanchan, points: Dict[str, int]) -> Optional[Hanchan]:
        """入力を始めたばかりの半荘に素点を入れる。先に誰かが入力していれば、返信して None を返す。"""
        # Fill only an empty half-game; a concurrent score must not be lost.
        filled = hanchan_repository.update_field(
            {"_id": hanchan._id, "raw_scores": {}, "converted_scores": {}},
            set_values={"raw_scores": points},
        )
        if filled is None:
            reply_service.add_message(
                "別の点数入力が始まりました。上書きしていません。",
            )
        return filled

    @staticmethod
    def _create_active(match: Match, points: Dict[str, int]) -> Optional[Hanchan]:
        """素点の入った半荘を作り、対戦の入力中の半荘にする。先を越されたら、返信して None を返す。"""
        hanchan = hanchan_repository.create(
            Hanchan(
                line_group_id=match.line_group_id,
                match_id=match._id,
                raw_scores=points,
            ),
        )
        attached = match_repository.update_field(
            {
                "_id": match._id,
                "status": MatchStatus.open.value,
                "active_hanchan_id": None,
            },
            set_values={"active_hanchan_id": hanchan._id},
        )
        if attached is None:
            hanchan_repository.update_field(
                {"_id": hanchan._id}, set_values={"is_deleted": True},
            )
            reply_service.add_message(
                "別の半荘入力が始まりました。貼り付けた半荘は登録していません。",
            )
            return None
        return hanchan
