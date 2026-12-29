from datetime import datetime, timedelta
from enum import Enum

from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.group import GroupMode
from domain_service import (
    group_service,
)

# _input コマンドとほぼ同時に送られた整数を拾うための許容時間（秒）
_AUTO_INPUT_WINDOW_SECONDS = 5
from use_cases.common_line.reply_fortune_use_case import ReplyFortuneUseCase
from use_cases.common_line.reply_rank_histogram_use_case import (
    ReplyRankHistogramUseCase,
)
from use_cases.common_line.reply_rank_history_use_case import ReplyRankHistoryUseCase
from use_cases.group_line.add_chip_by_text_use_case import AddChipByTextUseCase
from use_cases.group_line.add_hanchan_by_points_text_use_case import (
    AddHanchanByPointsTextUseCase,
)
from use_cases.group_line.add_history_user_use_case import AddHistoryUserUseCase
from use_cases.group_line.add_point_by_text_use_case import AddPointByTextUseCase
from use_cases.group_line.confirm_history_selection_use_case import (
    ConfirmHistorySelectionUseCase,
)
from use_cases.group_line.confirm_sum_matches_use_case import (
    ConfirmSumMatchesUseCase,
)
from use_cases.group_line.drop_hanchan_by_index_use_case import (
    DropHanchanByIndexUseCase,
)
from use_cases.group_line.drop_match_by_index_use_case import (
    DropMatchByIndexUseCase,
)
from use_cases.group_line.execute_history_use_case import ExecuteHistoryUseCase
from use_cases.group_line.exit_use_case import ExitUseCase
from use_cases.group_line.finish_input_chip_use_case import FinishInputChipUseCase
from use_cases.group_line.finish_match_use_case import FinishMatchUseCase
from use_cases.group_line.guest_add_use_case import GuestAddUseCase
from use_cases.group_line.guest_remove_confirm_use_case import (
    GuestRemoveConfirmUseCase,
)
from use_cases.group_line.migrate_group_use_case import MigrateGroupUseCase
from use_cases.group_line.new_match_use_case import NewMatchUseCase
from use_cases.group_line.reopen_match_use_case import ReopenMatchUseCase
from use_cases.group_line.reply_apply_badai_use_case import ReplyApplyBadaiUseCase
from use_cases.group_line.reply_finish_confirm_use_case import ReplyFinishConfirmUseCase
from use_cases.group_line.reply_group_help_use_case import ReplyGroupHelpUseCase
from use_cases.group_line.reply_group_mode_use_case import ReplyGroupModeUseCase
from use_cases.group_line.reply_group_settings_menu_use_case import (
    ReplyGroupSettingsMenuUseCase,
)
from use_cases.group_line.reply_hanchans_of_active_match_use_case import (
    ReplyHanchansOfActiveMatchUseCase,
)
from use_cases.group_line.reply_match_by_index_use_case import ReplyMatchByIndexUseCase
from use_cases.group_line.reply_matches_use_case import ReplyMatchesUseCase
from use_cases.group_line.reply_others_menu_use_case import ReplyOthersMenuUseCase
from use_cases.group_line.reply_ranking_table_use_case import ReplyRankingTableUseCase
from use_cases.group_line.reply_start_menu_use_case import ReplyStartMenuUseCase
from use_cases.group_line.select_history_target_use_case import (
    SelectHistoryTargetUseCase,
)
from use_cases.group_line.simulate_score_use_case import SimulateScoreUseCase
from use_cases.group_line.start_history_flow_use_case import StartHistoryFlowUseCase
from use_cases.group_line.start_input_use_case import StartInputUseCase
from use_cases.group_line.start_sim_use_case import StartSimUseCase
from use_cases.group_line.start_sum_matches_use_case import StartSumMatchesUseCase
from use_cases.group_line.submit_hanchan_use_case import SubmitHanchanUseCase
from use_cases.group_line.toggle_sum_match_use_case import ToggleSumMatchUseCase
from use_cases.group_line.update_group_settings_use_case import (
    UpdateGroupSettingsUseCase,
)


class RCommands(Enum):
    """Commands for group"""

    start = "start"
    exit = "exit"  # danger(入力中の半荘データが disabled になる)
    input = "input"
    input_select = "input_select"
    new_match = "new_match"
    new_match_confirm = "new_match_confirm"
    mode = "mode"
    help = "help"
    setting = "setting"
    active_match = "active_match"
    active_match_select = "active_match_select"
    finish = "finish"
    finish_confirm = "finish_confirm"
    finish_select = "finish_select"
    fortune = "fortune"
    others = "others"
    matches = "matches"
    match = "match"
    match_select = "match_select"
    tobi = "tobi"
    drop = "drop"
    drop_select = "drop_select"
    drop_m = "drop_m"
    drop_m_confirm = "drop_m_confirm"
    drop_m_select = "drop_m_select"
    update_config = "update_config"
    sum_matches = "sum_matches"
    sum_matches_toggle = "sum_matches_toggle"
    sum_matches_confirm = "sum_matches_confirm"
    history = "history"
    history_start = "history_start"
    history_target = "history_target"
    history_add = "history_add"
    history_reset = "history_reset"
    history_confirm = "history_confirm"
    history_exec = "history_exec"
    chip_ok = "chip_ok"
    badai = "badai"
    badai_start = "badai_start"
    badai_food = "badai_food"
    badai_total = "badai_total"
    rank = "rank"
    rank_detail = "rank_detail"
    ranking = "ranking"
    reopen = "reopen"
    reopen_confirm = "reopen_confirm"
    guest_add = "guest_add"
    guest_remove_confirm = "guest_remove_confirm"
    sim = "sim"
    migrate = "migrate"
    migrate_confirm = "migrate_confirm"


# Use a set for O(1) command lookup
_VALID_COMMANDS = {c.name for c in RCommands}


def routing_by_text_in_group_line():
    group_service.find_or_create(request_info_service.req_line_group_id)

    """routing by text"""
    command = request_info_service.command
    # Recognize the complete reply before interpreting names as commands.
    if AddHanchanByPointsTextUseCase.parse_reply(request_info_service.message) is not None:
        AddHanchanByPointsTextUseCase().execute(request_info_service.message)
        return
    if command is not None:
        if command in _VALID_COMMANDS:
            _save_last_command(command)
            routing_for_group_by_command(command)
            return
        reply_service.add_message(
            "使い方がわからない場合は「_help」と入力してください。",
        )
        return

    """routing by text on each mode"""
    group_id = request_info_service.req_line_group_id
    current_mode = group_service.get_mode(group_id)
    """input mode"""
    if current_mode == GroupMode.input.value:
        AddPointByTextUseCase().execute(request_info_service.message)
        return
    """sim mode"""
    if current_mode == GroupMode.sim.value:
        SimulateScoreUseCase().execute(request_info_service.message)
        return
    """chip input mode"""
    if current_mode == GroupMode.chip_input.value:
        AddChipByTextUseCase().execute(request_info_service.message)
        return
    if current_mode == GroupMode.badai_food_input.value:
        ReplyApplyBadaiUseCase().input_food(request_info_service.message)
        return
    """badai input mode"""
    if current_mode == GroupMode.badai_input.value:
        ReplyApplyBadaiUseCase().input(request_info_service.message)
        return

    """wait mode — レース条件対策: 直前コマンドが input なら自動でモード切替"""
    if _should_auto_start_input(group_id):
        StartInputUseCase().execute()
        current_mode = group_service.get_mode(group_id)
        if current_mode == GroupMode.input.value:
            AddPointByTextUseCase().execute(request_info_service.message)
        return

    """wait mode でBotへのメンションのみ検知した場合、スタートメニューを再表示"""
    if request_info_service.is_mention_self:
        ReplyStartMenuUseCase().execute()
        return


def _save_last_command(command: str):
    """グループの last_command を更新 (タイムスタンプ付き)."""
    group_service.update_last_command(
        request_info_service.req_line_group_id, command, datetime.now(),
    )


def _should_auto_start_input(group_id: str) -> bool:
    """Wait モードで数値テキストが来たとき、_input が直近に実行されていれば True。

    _input コマンドと整数メッセージがほぼ同時に送られた場合 (並行 Worker で
    整数側が先に処理されるケース) に、整数を拾うためのレース条件対策。
    タイムウィンドウ (_AUTO_INPUT_WINDOW_SECONDS 秒) を超えた場合は発動しない。
    """
    group = group_service.find_one_by_line_group_id(group_id)
    if group is None or group.last_command != RCommands.input.name:
        return False
    # タイムウィンドウチェック
    if group.last_command_at is None:
        return False
    elapsed = datetime.now() - group.last_command_at
    if elapsed > timedelta(seconds=_AUTO_INPUT_WINDOW_SECONDS):
        return False
    # メッセージが数値（点数入力）かどうか判定
    message = request_info_service.message
    if message is None:
        return False
    cleaned = message.strip().lstrip("-")
    return cleaned.isdigit()


def routing_for_group_by_command(command):
    """Routing by command using dispatch table"""
    body = request_info_service.body

    def _update_config():
        parts = body.split(" ", 1)
        key = parts[0]
        value = parts[1] if len(parts) > 1 else ""
        UpdateGroupSettingsUseCase().execute(key, value)

    dispatch = {
        RCommands.input.name: lambda: StartInputUseCase().execute(),
        RCommands.input_select.name: lambda: StartInputUseCase().select(),
        RCommands.new_match.name: lambda: NewMatchUseCase().execute(),
        RCommands.new_match_confirm.name: lambda: NewMatchUseCase().confirm(),
        RCommands.start.name: lambda: ReplyStartMenuUseCase().execute(),
        RCommands.mode.name: lambda: ReplyGroupModeUseCase().execute(),
        RCommands.exit.name: lambda: ExitUseCase().execute(),
        RCommands.help.name: lambda: ReplyGroupHelpUseCase().execute(list(dispatch.keys())),
        RCommands.setting.name: lambda: ReplyGroupSettingsMenuUseCase().execute(body),
        RCommands.match.name: lambda: ReplyMatchByIndexUseCase().execute(body),
        RCommands.match_select.name: lambda: ReplyMatchByIndexUseCase().select(),
        RCommands.drop.name: lambda: DropHanchanByIndexUseCase().execute(body),
        RCommands.drop_select.name: lambda: DropHanchanByIndexUseCase().select(),
        RCommands.finish.name: lambda: FinishMatchUseCase().execute(),
        RCommands.finish_confirm.name: lambda: ReplyFinishConfirmUseCase().execute(),
        RCommands.finish_select.name: lambda: FinishMatchUseCase().select(),
        RCommands.fortune.name: lambda: ReplyFortuneUseCase().execute(),
        RCommands.others.name: lambda: ReplyOthersMenuUseCase().execute(),
        RCommands.active_match.name: lambda: ReplyHanchansOfActiveMatchUseCase().execute(),
        RCommands.active_match_select.name: lambda: ReplyHanchansOfActiveMatchUseCase().select(),
        RCommands.matches.name: lambda: ReplyMatchesUseCase().execute(),
        RCommands.tobi.name: lambda: SubmitHanchanUseCase().select_tobi(),
        RCommands.update_config.name: _update_config,
        # _history は旧メンション指定版を_history_startのフローへ統合済み(FEZ-234)
        RCommands.history.name: lambda: StartHistoryFlowUseCase().execute(),
        RCommands.history_start.name: lambda: StartHistoryFlowUseCase().execute(),
        RCommands.history_target.name: lambda: SelectHistoryTargetUseCase().execute(),
        RCommands.history_add.name: lambda: AddHistoryUserUseCase().execute(),
        RCommands.history_reset.name: lambda: AddHistoryUserUseCase().reset(),
        RCommands.history_confirm.name: lambda: ConfirmHistorySelectionUseCase().execute(),
        RCommands.history_exec.name: lambda: ExecuteHistoryUseCase().execute(),
        RCommands.chip_ok.name: lambda: FinishInputChipUseCase().execute(),
        RCommands.badai.name: lambda: ReplyApplyBadaiUseCase().execute(body),
        RCommands.badai_start.name: lambda: ReplyApplyBadaiUseCase().start(),
        RCommands.badai_food.name: lambda: ReplyApplyBadaiUseCase().start_food(),
        RCommands.badai_total.name: lambda: ReplyApplyBadaiUseCase().start_total(),
        RCommands.rank.name: lambda: ReplyRankHistoryUseCase().execute(),
        RCommands.rank_detail.name: lambda: ReplyRankHistogramUseCase().execute(),
        RCommands.ranking.name: lambda: ReplyRankingTableUseCase().execute(),
        RCommands.reopen.name: lambda: ReopenMatchUseCase().execute(),
        RCommands.reopen_confirm.name: lambda: ReopenMatchUseCase().confirm(),
        RCommands.guest_add.name: lambda: GuestAddUseCase().execute(),
        RCommands.guest_remove_confirm.name: lambda: GuestRemoveConfirmUseCase().execute(),
        RCommands.sim.name: lambda: StartSimUseCase().execute(),
        RCommands.migrate.name: lambda: MigrateGroupUseCase().execute(),
        RCommands.migrate_confirm.name: lambda: MigrateGroupUseCase().confirm(),
        RCommands.drop_m.name: lambda: DropMatchByIndexUseCase().execute(body),
        RCommands.drop_m_confirm.name: lambda: DropMatchByIndexUseCase().confirm(),
        RCommands.drop_m_select.name: lambda: DropMatchByIndexUseCase().select(),
        RCommands.sum_matches.name: lambda: StartSumMatchesUseCase().execute(),
        RCommands.sum_matches_toggle.name: lambda: ToggleSumMatchUseCase().execute(),
        RCommands.sum_matches_confirm.name: lambda: ConfirmSumMatchesUseCase().execute(),
    }

    action = dispatch.get(command)
    if action:
        action()
    elif command in _VALID_COMMANDS:
        reply_service.add_message("この機能は現在開発中です。")
