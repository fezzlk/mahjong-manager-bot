import logging
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

import matplotlib_fontja  # noqa: F401
from matplotlib.figure import Figure

from application_service import (
    graph_service,
    reply_service,
    request_info_service,
)
from domain_model.entities.match import Match
from domain_model.entities.user import User
from domain_model.jst import from_jst, now_jst, to_jst
from domain_model.name_list import join_names
from domain_model.score_history import cumulative_scores
from domain_service import (
    group_service,
    match_service,
    user_match_service,
    user_service,
)
from repositories import history_session_repository

logger = logging.getLogger(__name__)
_TIMEOUT_MSG = "タイムアウトしました。対戦管理メニューの「成績推移」から再度お試しください。"


def _period_to_date_range(period: str) -> Tuple[Optional[datetime], Optional[datetime]]:
    # 「今月」などは日本時間で区切り、DBの日時と比較できるUTCで返す
    today = now_jst().replace(hour=0, minute=0, second=0, microsecond=0)

    if period == "month":
        from_dt = today.replace(day=1)
        return from_jst(from_dt), None
    if period == "last_month":
        first_of_this_month = today.replace(day=1)
        last_month = first_of_this_month - timedelta(days=1)
        from_dt = last_month.replace(day=1)
        return from_jst(from_dt), from_jst(first_of_this_month)
    if period == "3months":
        from_dt = today - timedelta(days=90)
        return from_jst(from_dt), None
    if period == "6months":
        from_dt = today - timedelta(days=180)
        return from_jst(from_dt), None
    # "all"
    return None, None


def _period_label(
    period: str, from_dt: Optional[datetime], to_dt: Optional[datetime],
) -> str:
    """グラフに書く期間。例: 半年 (2026/07/01〜)"""
    if from_dt is None:
        return "全期間"
    name = {"month": "今月", "last_month": "先月", "3months": "直近3ヶ月", "6months": "半年"}[period]
    start = to_jst(from_dt).strftime("%Y/%m/%d")
    # to_dt は翌月1日の0時なので、前日までと書く
    end = (to_jst(to_dt) - timedelta(days=1)).strftime("%m/%d") if to_dt else ""
    return f"{name} ({start}〜{end})"


def _graph_start(from_dt: Optional[datetime], first_match_at: datetime) -> datetime:
    """グラフの左端。期間を選んだときは、対戦がない間も含めて期間の始まりから描く。

    期間の始まりをまたいだ対戦は、開始日時が期間より前になる。
    """
    return min(from_dt, first_match_at) if from_dt else first_match_at


class ExecuteHistoryUseCase:
    def execute(self) -> None:
        group_id = request_info_service.req_line_group_id
        session = history_session_repository.find_active_by_group_id(group_id)
        if session is None:
            logger.warning("history session timeout or not found: group=%s", group_id)
            reply_service.add_message(_TIMEOUT_MSG)
            return
        self._reply_graph(session.selected_line_ids, request_info_service.params.get("p", "all"))
        history_session_repository.delete_by_group_id(group_id)

    def _reply_graph(self, line_ids: List[str], period: str) -> None:
        if not line_ids:
            reply_service.add_message("対象ユーザが選択されていません。")
            return

        users = self._find_users(line_ids)
        if len(users) < len(line_ids):
            reply_service.add_message("友達登録されていないユーザは表示されません。")

        from_dt, to_dt = _period_to_date_range(period)
        matches = self._find_matches(users, from_dt, to_dt)
        names = {user.line_user_id: user.display_name for user in users}
        histories = cumulative_scores(matches, list(names))
        if not histories:
            reply_service.add_message("対局履歴がありません。")
            return

        absent = [name for line_id, name in names.items() if line_id not in histories]
        if absent:
            reply_service.add_message(
                f"この期間に対戦がないため、グラフに出していません: {join_names(absent)}",
            )

        is_single = len(users) == 1
        fig = graph_service.build_history_step_graph(
            histories=histories,
            start_date=_graph_start(from_dt, matches[0].created_at),
            to_dt=to_dt,
            line_id_name_dict=None if is_single else names,
            match_count=len(matches) if is_single else None,
            period_label=_period_label(period, from_dt, to_dt),
        )
        self._reply_image(fig)

    def _find_users(self, line_ids: List[str]) -> List[User]:
        found = [user_service.find_one_by_line_user_id(line_id) for line_id in line_ids]
        return [user for user in found if user is not None]

    def _find_matches(
        self, users: List[User], from_dt: Optional[datetime], to_dt: Optional[datetime],
    ) -> List[Match]:
        """対象者が出た、このグループ(統合元を含む)の対戦を古い順に返す。"""
        if not users:
            return []
        user_matches = user_match_service.find_all_by_user_id_list(
            [user._id for user in users], from_dt=from_dt, to_dt=to_dt,
        )
        return match_service.find_all_by_ids_and_line_group_ids(
            ids=[um.match_id for um in user_matches],
            line_group_ids=group_service.get_effective_line_group_ids(
                request_info_service.req_line_group_id,
            ),
        )

    def _reply_image(self, fig: Figure) -> None:
        requester_id = request_info_service.req_line_user_id
        url, err = graph_service.save_figure(fig, f"/group_history/{requester_id}.png")
        if err:
            sender = user_service.get_name_by_line_user_id(requester_id) or requester_id
            reply_service.create_and_reply_file_upload_error("対戦履歴", sender)
            return
        reply_service.add_image(url)
