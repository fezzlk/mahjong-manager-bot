from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.group import GroupMode
from domain_service import (
    group_service,
    match_service,
)
from use_cases.group_line.finish_match_use_case import FinishMatchUseCase


class FinishInputChipUseCase:
    def execute(self) -> None:
        line_group_id = request_info_service.req_line_group_id
        group = group_service.find_one_by_line_group_id(line_group_id=line_group_id)
        if group is None:
            reply_service.add_message(
                "グループが登録されていません。招待し直してください。",
            )
            return
        # 会話履歴に残った古い「入力完了」ボタンで、点数入力中の対戦や別の対戦を
        # 精算しないようにする。chip_ok は精算処理が途中で失敗した場合の再実行用。
        match_id = request_info_service.params.get("m")
        if group.mode not in (GroupMode.chip_input.value, GroupMode.chip_ok.value) or (
            match_id is not None and match_id != str(group.current_input_match_id)
        ):
            reply_service.add_message(
                "この対戦のチップ入力中ではありません。スタートメニューの「精算」からやり直してください。",
            )
            return
        active_match = match_service.find_one_by_id(group.current_input_match_id)
        if active_match is None:
            reply_service.add_message(
                "計算対象の試合が見つかりません。",
            )
            return
        sum_chip_count = 0
        for chip in active_match.chip_scores.values():
            sum_chip_count += chip

        if sum_chip_count != 0:
            reply_service.add_message(
                f"チップ増減数の合計が{('+' if sum_chip_count > 0 else '') + str(sum_chip_count)}です。0になるようにしてください。)",
            )
            return

        group_service.chmod(line_group_id, GroupMode.chip_ok)
        FinishMatchUseCase().finish_pending_chip()
