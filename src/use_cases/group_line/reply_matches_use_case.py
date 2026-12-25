from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.jst import to_jst
from domain_service import match_service

# 一覧に載せる件数。全件載せると、対戦の多いグループで LINE の1通の上限(5000文字)を超えて届かない
MAX_LISTED = 100


class ReplyMatchesUseCase:
    def execute(self) -> None:
        line_group_id = request_info_service.req_line_group_id
        archived_matches = match_service.find_all_archived_by_line_group_id(line_group_id=line_group_id)

        if len(archived_matches) == 0:
            reply_service.add_message(
                "まだ対戦結果がありません。",
            )
            return

        total = len(archived_matches)
        listed = archived_matches[-MAX_LISTED:]
        message = "このトークルームで行われた対戦一覧を表示します。"
        if total > len(listed):
            message += f"\n全{total}件中、直近{len(listed)}件を表示しています。"
        reply_service.add_message(message)

        # 複数系列を実際に使ったことがあるグループのみ対戦名を表示する
        # (単一系列グループでは無用な表示になるため。FEZ-66 Phase F)
        show_name = match_service.count_non_sim_by_line_group_id(line_group_id) > 1
        match_details = []
        # 番号は、省略した分も含めた通し番号のままにする
        for number, match in enumerate(listed, start=total - len(listed) + 1):
            date_str = to_jst(match.created_at).strftime("%Y-%m-%d")
            if show_name:
                match_details.append(f"第{number}回 {date_str}「{match.name or match._id}」")
            else:
                match_details.append(f"第{number}回 {date_str}")

        reply_service.add_message("\n".join(match_details))

        # 直近10件は詳細表示ボタンを付与する(位置インデックスの手打ちに
        # 依存させないため)
        recent = archived_matches[-10:]
        start_index = total - len(recent) + 1
        reply_service.add_match_target_quick_reply(recent, start_index)
