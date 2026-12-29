from application_service import reply_service, request_info_service
from repositories import history_session_repository

_TIMEOUT_MSG = "タイムアウトしました。対戦管理メニューの「成績推移」から再度お試しください。"


class AddHistoryUserUseCase:
    def execute(self) -> None:
        """押された人を選択に加える。押した名前がトークに残るので、返信はしない。"""
        if not history_session_repository.add_selected_user(
            request_info_service.req_line_group_id, request_info_service.params.get("u", ""),
        ):
            reply_service.add_message(_TIMEOUT_MSG)

    def reset(self) -> None:
        if history_session_repository.clear_selected_users(request_info_service.req_line_group_id):
            reply_service.add_message("選択を取り消しました。もう一度、一覧の名前を押してください。")
        else:
            reply_service.add_message(_TIMEOUT_MSG)
