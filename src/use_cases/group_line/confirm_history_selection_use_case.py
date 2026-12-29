from application_service import reply_service, request_info_service
from domain_service import user_service
from repositories import history_session_repository

_TIMEOUT_MSG = "タイムアウトしました。対戦管理メニューの「成績推移」から再度お試しください。"


class ConfirmHistorySelectionUseCase:
    def execute(self) -> None:
        session = history_session_repository.find_active_by_group_id(
            request_info_service.req_line_group_id,
        )
        if session is None:
            reply_service.add_message(_TIMEOUT_MSG)
            return
        if not session.selected_line_ids:
            reply_service.add_message("一覧の名前を押してから、「表示する」を押してください。")
            return

        users = [user_service.find_one_by_line_user_id(i) for i in session.selected_line_ids]
        reply_service.add_history_period_quick_reply([u.display_name for u in users if u])
