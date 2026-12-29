import logging
from typing import Callable, Dict, List, Optional, Tuple

from application_service import (
    calculate_service,
    message_service,
    reply_service,
    request_info_service,
)
from domain_model.entities.group import Group, GroupMode
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.match import Match
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_hanchan import UserHanchanResult
from domain_model.entities.user_match import UserMatch
from domain_service import (
    group_service,
    group_setting_service,
    hanchan_service,
    match_service,
    user_group_service,
    user_service,
)
from repositories import (
    user_group_repository,
    user_match_repository,
)

logger = logging.getLogger(__name__)

TARGET_CHANGED_MESSAGE = (
    "入力対象が変わったため自動確定を中止しました。登録先の半荘を確認してください。"
)
HANCHAN_NOT_FOUND_MESSAGE = "計算対象の半荘が見つかりません。"


class SubmitHanchanUseCase:
    def select_tobi(self) -> None:
        """_tobi?m=<match_id>&h=<hanchan_id> [<player_id>]: 飛び賞ボタンで受取人を指定して確定する。

        ボタンを出した半荘から入力対象が変わっていたら確定しない(FEZ-225)。
        半荘IDを持たない旧形式のボタン(`_tobi <player_id>`)も検証できないため弾く。
        """
        match_id = request_info_service.params.get("m")
        hanchan_id = request_info_service.params.get("h")
        if not match_id or not hanchan_id:
            reply_service.add_message(TARGET_CHANGED_MESSAGE)
            return
        self.execute(
            tobashita_player_id=request_info_service.body,
            expected_match_id=match_id,
            expected_hanchan_id=hanchan_id,
        )

    def execute(
        self,
        tobashita_player_id: Optional[str] = None,
        expected_match_id=None,
        expected_hanchan_id=None,
    ) -> None:
        """入力中の半荘を確定する。確定できないときは、理由を返信して入力中のままにする。"""
        target = self._find_target(expected_match_id, expected_hanchan_id)
        if target is None:
            return
        group, active_match, active_hanchan = target
        points = active_hanchan.raw_scores

        # config の取得: 対戦作成時の設定を優先する(異なるレート等の対戦が
        # 同時に進行していても、それぞれ自分自身の設定でスコア計算されるように
        # するため。FEZ-66 Phase D)。settings未設定(旧データ)はグループの
        # 現在の設定にフォールバックする。
        setting = active_match.settings or group_setting_service.find_or_create(group.line_group_id)

        problem = _find_points_problem(points, setting.num_of_players, setting.starting_points)
        if problem is not None:
            reply_service.add_message_with_exit_button(problem)
            return

        # 飛び賞が発生した場合、飛び賞を受け取るプレイヤーを指定するメニューを返す
        if any(x < 0 for x in points.values()) and tobashita_player_id is None:
            self._reply_tobi_menu(active_match, active_hanchan)
            return

        # メニュー表示後に点数が訂正され、受取人が飛び賞メニューの対象(プラスの参加者)
        # でなくなっている場合は確定しない。受取人への加点だけが消え、精算の合計が
        # 合わなくなるため(FEZ-225)
        if tobashita_player_id and points.get(tobashita_player_id, 0) <= 0:
            reply_service.add_message(TARGET_CHANGED_MESSAGE)
            return

        active_hanchan.converted_scores = calculate_service.run(
            points=points,
            ranking_prize=setting.ranking_prize,
            tobi_prize=setting.tobi_prize,
            rounding_method=setting.rounding_method,
            tobashita_player_id=tobashita_player_id,
            return_points=setting.return_points,
        )

        # この半荘の確定処理の所有権をアトミックに確定する。
        # 4人分の得点がほぼ同時に揃うと複数リクエストがここまで並行して到達しうるため、
        # 先に active_hanchan_id をクリアできた1件のみが後続の精算処理を行う。
        if not match_service.try_clear_active_hanchan(active_match._id, active_hanchan._id):
            return
        active_match.active_hanchan_id = None

        try:
            is_saved = hanchan_service.save_converted_scores(
                active_hanchan._id, points, active_hanchan.converted_scores,
            )
            if is_saved:
                sum_scores = self._save(group.line_group_id, active_match, active_hanchan)
            elif not self._is_corrected(active_hanchan):
                reply_service.add_message(HANCHAN_NOT_FOUND_MESSAGE)
                return
        except Exception as err:
            # 種類によらず戻す。戻さないと、半荘が確定も入力もできない状態で残る
            logger.exception("submit_hanchan: 保存中にエラーが発生しました")
            self._undo_save(active_match, active_hanchan)
            reply_service.reset()
            reply_service.add_message("半荘結果の保存中にエラーが発生しました。管理者に連絡してください。")
            reply_service.notify_admin(f"submit_hanchan 保存エラー: {type(err).__name__}: {err}")
            return

        if not is_saved:
            # 計算している間に点数が訂正された。新しい点数で最初から確かめ直す
            match_service.restore_active_hanchan(active_match._id, active_hanchan._id)
            self.execute(tobashita_player_id, active_match._id, active_hanchan._id)
            return
        self._reply_result(group, active_match, active_hanchan, sum_scores)

    @staticmethod
    def _find_target(
        expected_match_id, expected_hanchan_id,
    ) -> Optional[Tuple[Group, Match, Hanchan]]:
        """入力中の対戦と半荘を探す。確定の対象がなければ、理由を返信して None を返す。"""
        line_group_id = request_info_service.req_line_group_id
        group = group_service.find_one_by_line_group_id(line_group_id=line_group_id)
        if group is None:
            reply_service.add_message(
                "グループが登録されていません。招待し直してください。",
            )
            return None
        active_match = match_service.find_one_by_id(group.current_input_match_id)
        if active_match is None:
            reply_service.add_message(
                "計算対象の試合が見つかりません。",
            )
            return None
        active_hanchan = hanchan_service.find_one_by_id(active_match.active_hanchan_id)
        # 飛び賞ボタンのIDはpostback文字列で渡るため、文字列として比較する
        if expected_match_id is not None and (
            str(active_match._id) != str(expected_match_id)
            or str(active_match.active_hanchan_id) != str(expected_hanchan_id)
        ):
            reply_service.add_message(TARGET_CHANGED_MESSAGE)
            return None
        if active_hanchan is None:
            reply_service.add_message(HANCHAN_NOT_FOUND_MESSAGE)
            return None
        return group, active_match, active_hanchan

    @staticmethod
    def _is_corrected(hanchan: Hanchan) -> bool:
        """得点を保存できなかった理由が、点数の訂正なら True、半荘の削除なら False を返す。"""
        latest = hanchan_service.find_one_by_id(hanchan._id)
        if latest is None:
            return False
        if latest.raw_scores == hanchan.raw_scores:
            # 点数は同じなのに保存できない。やり直しても終わらないため、失敗として扱う
            raise RuntimeError("得点を保存できませんでした")
        return True

    @staticmethod
    def _reply_result(
        group: Group, active_match: Match, active_hanchan: Hanchan, sum_scores: Dict[str, int],
    ) -> None:
        """確定した半荘の結果を返信し、グループを待機モードに戻す。"""
        reply_service.add_message("一半荘お疲れ様でした。結果を表示します。")
        reply_service.add_message(
            message_service.create_show_converted_scores(
                active_hanchan.converted_scores,
                sum_scores=sum_scores,
            ),
        )
        reply_service.add_message(
            message_service.get_finish_hanchan_message(),
        )

        # ルームを待機モードにする
        group_service.chmod(group.line_group_id, GroupMode.wait)

        reply_service.add_hanchan_result_menu(group, active_match, active_hanchan)

    @staticmethod
    def _reply_tobi_menu(match: Match, hanchan: Hanchan) -> None:
        reply_service.add_tobi_menu(
            [
                {
                    "_id": player_id,
                    "name": user_service.get_name_by_line_user_id(player_id) or "友達未登録",
                }
                for player_id, point in hanchan.raw_scores.items()
                if point > 0
            ],
            match_id=match._id,
            hanchan_id=hanchan._id,
        )

    def _save(self, line_group_id: str, match: Match, hanchan: Hanchan) -> Dict[str, int]:
        """得点を保存した半荘について、参加者・累計・順位を保存し、対戦の累計を返す。"""
        self._register_players(line_group_id, hanchan)

        # Matchエンティティ全体をupdate()すると、確定処理中に別の対局が新たに
        # 開始されていた場合にその状態を上書きしてしまうため、累計だけを更新する
        sum_scores = hanchan_service.sum_converted_scores_by_match_id(hanchan.match_id)
        match_service.update_sum_scores(match._id, sum_scores)

        hanchan_service.set_results(hanchan._id, _rank(hanchan.raw_scores))
        return sum_scores

    @staticmethod
    def _undo_save(match: Match, hanchan: Hanchan) -> None:
        """途中まで保存した内容を消し、半荘を入力中に戻す。1つ失敗しても、残りは続ける。"""
        steps = (
            lambda: hanchan_service.clear_converted_scores(hanchan._id),
            lambda: hanchan_service.set_results(hanchan._id, []),
            lambda: match_service.update_sum_scores(
                match._id, hanchan_service.sum_converted_scores_by_match_id(match._id),
            ),
            lambda: match_service.restore_active_hanchan(match._id, hanchan._id),
        )
        for step in steps:
            _try_undo(step)

    @staticmethod
    def _register_players(line_group_id: str, hanchan: Hanchan) -> None:
        """半荘の参加者を、グループと対戦の参加者として登録する。登録済みの人は飛ばす。"""
        group_member_ids = {
            ug.line_user_id for ug in user_group_service.find_all_by_line_group_id(line_group_id)
        }
        user_ids = set()
        for line_user_id in hanchan.converted_scores:
            if line_user_id not in group_member_ids:
                user_group_repository.create(
                    UserGroup(line_group_id=line_group_id, line_user_id=line_user_id),
                )
            user = user_service.find_or_create_group_member(line_user_id, line_group_id)
            if user is not None:
                user_ids.add(user._id)

        linked_user_ids = {
            um.user_id for um in user_match_repository.find({"match_id": hanchan.match_id})
        }
        for user_id in user_ids - linked_user_ids:
            user_match_repository.create(UserMatch(user_id=user_id, match_id=hanchan.match_id))


def _try_undo(step: Callable[[], None]) -> None:
    try:
        step()
    except Exception:
        logger.exception("submit_hanchan: 保存の取り消しに失敗しました")


def _find_points_problem(
    points: Dict[str, int], num_of_players: int, starting_points: int,
) -> Optional[str]:
    """このままでは確定できない理由を返す。確定できるなら None。"""
    if len(points) != num_of_players:
        return (
            f"{num_of_players}人分の点数を入力してください。"
            "点数を取り消したい場合は @[ユーザー名] と送ってください。"
        )
    total = sum(points.values())
    expected_total = starting_points * num_of_players
    if not (expected_total <= total <= expected_total + 99):
        return f"点数の合計が{total}点です。合計{expected_total}点+αになるように修正してください。"
    if len(set(points.values())) != num_of_players:
        return "同点のユーザーがいます。上家が1点でも高くなるよう修正してください。"
    return None


def _rank(points: Dict[str, int]) -> List[UserHanchanResult]:
    """点数の高い順に順位を付ける。"""
    ordered = sorted(points.items(), key=lambda x: x[1], reverse=True)
    return [
        UserHanchanResult(line_user_id=line_user_id, point=point, rank=rank)
        for rank, (line_user_id, point) in enumerate(ordered, 1)
    ]
