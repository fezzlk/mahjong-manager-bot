from typing import List

from application_service import reply_service, request_info_service
from domain_model.entities.history_session import HistorySession
from domain_service import group_service, user_group_service, user_service
from repositories import history_session_repository

_TIMEOUT_MSG = "タイムアウトしました。対戦管理メニューの「成績推移」から再度お試しください。"


class SelectHistoryTargetUseCase:
    def execute(self) -> None:
        target = request_info_service.params.get("t", "")
        group_id = request_info_service.req_line_group_id
        requester_id = request_info_service.req_line_user_id

        if target == "self":
            session = HistorySession(
                line_group_id=group_id,
                requester_line_id=requester_id,
                selected_line_ids=[requester_id],
            )
            history_session_repository.create(session)
            reply_service.add_history_period_quick_reply()

        elif target == "all":
            all_ids = _find_participant_ids(group_id)
            session = HistorySession(
                line_group_id=group_id,
                requester_line_id=requester_id,
                selected_line_ids=all_ids,
            )
            history_session_repository.create(session)
            reply_service.add_history_period_quick_reply()

        elif target == "select":
            session = HistorySession(
                line_group_id=group_id,
                requester_line_id=requester_id,
                selected_line_ids=[],
            )
            history_session_repository.create(session)
            show_user_select_carousel(group_id, [])

        else:
            reply_service.add_message("不正なリクエストです。")


def _find_participant_ids(group_id: str) -> List[str]:
    """このグループと、統合された旧グループの参加者を返す。"""
    return user_group_service.find_line_user_ids_by_line_group_ids(
        group_service.get_effective_line_group_ids(group_id),
    )


def show_user_select_carousel(group_id: str, selected_ids: list) -> None:
    members = []
    for line_user_id in _find_participant_ids(group_id):
        user = user_service.find_one_by_line_user_id(line_user_id)
        if user is not None:
            members.append(user)
    reply_service.add_history_user_select_carousel(members, selected_ids)
