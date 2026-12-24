from bson.errors import InvalidId
from bson.objectid import ObjectId
from pymongo import DESCENDING

from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.match import MatchStatus
from domain_service import (
    group_service,
    group_setting_service,
    match_service,
)
from repositories import match_repository


class ReopenMatchUseCase:
    """清算済みの対戦を選び直して再アクティブにする。

    レート変更後の再清算を可能にするため、レートだけはグループの現在の設定に
    合わせる(順位点などは確定済みの半荘の得点に反映済みのため変えない)。
    グループは複数の対戦を同時にopenで持てる(FEZ-66 Phase D)ため、reopenは「openな対戦のプールに戻す」だけで、
    グループの入力セッション状態(current_input_match_id/mode)には触れない。
    """

    def execute(self) -> None:
        """_reopen: 直近10件の精算済み対戦から選択する Quick Reply を表示する。"""
        line_group_id = request_info_service.req_line_group_id
        group = group_service.find_one_by_line_group_id(line_group_id=line_group_id)
        if group is None:
            reply_service.add_message(
                "グループが登録されていません。招待し直してください。",
            )
            return

        matches = match_repository.find(
            {"line_group_id": line_group_id, "status": MatchStatus.settled.value},
            sort=[("_id", DESCENDING)],
            limit=10,
        )

        if len(matches) == 0:
            reply_service.add_message("清算済みの試合が見つかりません。")
            return

        reply_service.add_reopen_target_quick_reply(matches)

    def confirm(self) -> None:
        """_reopen_confirm?to=<match_id>: 再オープンを確定する。"""
        line_group_id = request_info_service.req_line_group_id
        match_id = request_info_service.params.get("to")
        group = group_service.find_one_by_line_group_id(line_group_id=line_group_id)
        if group is None:
            reply_service.add_message(
                "グループが登録されていません。招待し直してください。",
            )
            return

        if not match_id:
            reply_service.add_message("再オープンする対戦が指定されていません。")
            return

        try:
            target_match = match_service.find_one_by_id(ObjectId(match_id))
        except InvalidId:
            target_match = None
        if target_match is None or target_match.line_group_id != line_group_id:
            reply_service.add_message("指定された対戦が見つかりません。")
            return
        if target_match.status != MatchStatus.settled.value:
            # 古いボタンが精算済み以外の対戦(既に別経路で再オープン済み等)を
            # 指している場合、無条件に清算結果をリセットしてしまわないよう防ぐ
            # (FEZ-226)
            reply_service.add_message("この対戦は既に別の状態になっています。")
            return

        # 清算結果をリセット
        target_match.sum_prices = {}
        target_match.chip_prices = {}
        target_match.sum_prices_with_chip = {}
        target_match.status = MatchStatus.open.value
        rate = group_setting_service.find_or_create(line_group_id).rate
        if target_match.settings is not None:
            target_match.settings.rate = rate
        match_service.update(target_match)

        reply_service.add_message(
            f"「{target_match.name or target_match._id}」を再オープンしました。\n"
            f"レート: 点{rate}(現在のグループ設定)\n"
            "入力を始めるには、スタートメニューの「結果を入力」を押してください。",
        )
