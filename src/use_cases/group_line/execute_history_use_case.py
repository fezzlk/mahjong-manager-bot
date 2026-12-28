import logging
from datetime import datetime, timedelta
from typing import Dict, Optional, Tuple

import matplotlib_fontja  # noqa: F401

from application_service import (
    graph_service,
    reply_service,
    request_info_service,
)
from domain_model.jst import from_jst, now_jst, to_jst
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


class ExecuteHistoryUseCase:
    def execute(self) -> None:
        group_id = request_info_service.req_line_group_id
        requester_id = request_info_service.req_line_user_id
        period = request_info_service.params.get("p", "all")

        session = history_session_repository.find_active_by_group_id(group_id)
        if session is None:
            logger.warning("history session timeout or not found: group=%s", group_id)
            reply_service.add_message(_TIMEOUT_MSG)
            return

        target_line_ids = session.selected_line_ids
        if not target_line_ids:
            reply_service.add_message("対象ユーザが選択されていません。")
            history_session_repository.delete_by_group_id(group_id)
            return

        from_dt, to_dt = _period_to_date_range(period)

        target_user_ids = []
        active_line_ids = []
        line_id_name_dict: Dict[str, str] = {}
        contain_not_friend_user = False

        for line_id in target_line_ids:
            user = user_service.find_one_by_line_user_id(line_id)
            if user is None:
                contain_not_friend_user = True
                continue
            line_id_name_dict[user.line_user_id] = user.display_name
            active_line_ids.append(user.line_user_id)
            target_user_ids.append(user._id)

        if contain_not_friend_user:
            reply_service.add_message("友達登録されていないユーザは表示されません。")

        if not target_user_ids:
            reply_service.add_message("対局履歴がありません。")
            history_session_repository.delete_by_group_id(group_id)
            return

        um_list = user_match_service.find_all_by_user_id_list(
            target_user_ids,
            from_dt=from_dt,
            to_dt=to_dt,
        )
        matches = match_service.find_all_by_ids_and_line_group_ids(
            ids=[um.match_id for um in um_list],
            line_group_ids=group_service.get_effective_line_group_ids(group_id),
        )

        if not matches:
            reply_service.add_message("対局履歴がありません。")
            history_session_repository.delete_by_group_id(group_id)
            return

        total_dict = dict.fromkeys(active_line_ids, 0)
        history_dict: Dict[str, Dict[datetime, int]] = {
            line_id: {} for line_id in active_line_ids
        }
        for match in matches:
            for line_id, score in match.sum_scores.items():
                if line_id in active_line_ids:
                    total_dict[line_id] += score
                    history_dict[line_id][match.created_at] = total_dict[line_id]

        absent_ids = [line_id for line_id in active_line_ids if not history_dict[line_id]]
        if len(absent_ids) == len(active_line_ids):
            reply_service.add_message("対局履歴がありません。")
            history_session_repository.delete_by_group_id(group_id)
            return
        if absent_ids:
            names = "、".join(line_id_name_dict[line_id] for line_id in absent_ids)
            reply_service.add_message(f"この期間に対戦がないため、グラフに出していません: {names}")
            for line_id in absent_ids:
                del history_dict[line_id]

        # 期間を選んだときは、対戦がない間も含めて期間の始まりから描く。
        # 期間の始まりをまたいだ対戦は、開始日時が期間より前になる
        first_match_at = matches[0].created_at
        start_date = min(from_dt, first_match_at) if from_dt else first_match_at

        is_single = len(active_line_ids) == 1
        fig = graph_service.build_history_step_graph(
            histories=history_dict,
            start_date=start_date,
            to_dt=to_dt,
            line_id_name_dict=line_id_name_dict if not is_single else None,
            match_count=len(matches) if is_single else None,
            period_label=_period_label(period, from_dt, to_dt),
        )

        path = f"/group_history/{requester_id}.png"
        url, err = graph_service.save_figure(fig, path)
        if err:
            sender = (
                user_service.get_name_by_line_user_id(requester_id) or requester_id
            )
            reply_service.create_and_reply_file_upload_error("対戦履歴", sender)
            history_session_repository.delete_by_group_id(group_id)
            return

        reply_service.add_image(url)
        history_session_repository.delete_by_group_id(group_id)
