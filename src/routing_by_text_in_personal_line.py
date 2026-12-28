from enum import Enum

from application_service import (
    message_service,
    reply_service,
    request_info_service,
)
from domain_service import user_service
from use_cases.common_line.reply_fortune_use_case import ReplyFortuneUseCase
from use_cases.common_line.reply_fortune_yaku_use_case import ReplyFortuneYakuUseCase
from use_cases.common_line.reply_github_url_use_case import ReplyGitHubUrlUseCase
from use_cases.common_line.reply_rank_histogram_use_case import (
    ReplyRankHistogramUseCase,
)
from use_cases.common_line.reply_rank_history_use_case import ReplyRankHistoryUseCase
from use_cases.group_line.migrate_group_use_case import MigrateGroupUseCase
from use_cases.personal_line.free_play_use_case import FreePlayUseCase, personal_menu
from use_cases.personal_line.personal_stats_use_case import PersonalStatsUseCase
from use_cases.personal_line.reply_history_use_case import ReplyHistoryUseCase
from use_cases.personal_line.reply_token_use_case import ReplyTokenUseCase
from use_cases.personal_line.reply_url_use_case import ReplyUrlUseCase
from use_cases.personal_line.reply_user_help_use_case import ReplyUserHelpUseCase
from use_cases.personal_line.reply_user_mode_use_case import ReplyUserModeUseCase
from use_cases.personal_line.user_exit_command_use_case import UserExitCommandUseCase


class UCommands(Enum):
    """Commands for personal user"""

    exit = "exit"
    mode = "mode"
    fortune = "fortune"
    fortune_yaku = "fortune_yaku"
    history = "history"
    help = "help"
    github = "github"
    token = "token"
    url = "url"
    rank = "rank"
    rank_detail = "rank_detail"
    personal_history = "personal_history"
    personal_migrate = "personal_migrate"
    free = "free"
    personal_stats = "personal_stats"


# Use a set for O(1) command lookup
_VALID_COMMANDS = {c.name for c in UCommands}


def routing_by_text_in_personal_line():
    if (
        user_service.find_one_by_line_user_id(request_info_service.req_line_user_id)
        is None
    ):
        reply_service.add_message(
            "ユーザーが登録されていません。友達追加してください。",
        )
        return

    """routing by text for personal chat"""
    command = request_info_service.command
    if command is not None:
        if command in _VALID_COMMANDS:
            routing_by_command(command)
            return
        reply_service.add_message(
            "使い方がわからない場合は「_help」と送ってください。",
        )
        return

    if FreePlayUseCase().handle_text():
        return

    """routing by text on each mode"""
    """wait mode"""

    personal_menu(message_service.get_wait_massage())


def routing_by_command(command: str):
    """Routing by command for personal chat using dispatch table"""
    req_line_user_id = request_info_service.req_line_user_id

    dispatch = {
        UCommands.mode.name: lambda: ReplyUserModeUseCase().execute(),
        UCommands.exit.name: lambda: UserExitCommandUseCase().execute(req_line_user_id),
        UCommands.fortune.name: lambda: ReplyFortuneUseCase().execute(),
        UCommands.fortune_yaku.name: lambda: ReplyFortuneYakuUseCase().execute(),
        UCommands.history.name: lambda: (ReplyHistoryUseCase().execute() if "g" in request_info_service.params else PersonalStatsUseCase().execute()),
        UCommands.help.name: lambda: ReplyUserHelpUseCase().execute(),
        UCommands.github.name: lambda: ReplyGitHubUrlUseCase().execute(),
        UCommands.token.name: lambda: ReplyTokenUseCase().execute(),
        UCommands.url.name: lambda: ReplyUrlUseCase().execute(),
        UCommands.rank.name: lambda: ReplyRankHistoryUseCase().execute(),
        UCommands.rank_detail.name: lambda: ReplyRankHistogramUseCase().execute(),
        UCommands.personal_history.name: lambda: (ReplyHistoryUseCase().execute() if "g" in request_info_service.params else PersonalStatsUseCase().execute()),
        UCommands.free.name: lambda: FreePlayUseCase().execute(),
        UCommands.personal_stats.name: lambda: PersonalStatsUseCase().execute(),
        UCommands.personal_migrate.name: lambda: MigrateGroupUseCase().execute_personal(),
    }

    handler = dispatch.get(command)
    if handler:
        handler()
