import logging

from application_service import (
    request_info_service,
)
from domain_service import (
    user_service,
)
from messaging_api_setting import line_bot_api
from use_cases.personal_line.free_play_use_case import personal_menu

logger = logging.getLogger(__name__)


class FollowUseCase:

    def execute(self) -> None:
        """Follow event"""
        profile = line_bot_api.get_profile(
            request_info_service.req_line_user_id,
        )
        user = user_service.find_or_create_by_profile(profile)
        logger.info("follow: user=%s (%s)", user.line_user_id, user.line_user_name)
        personal_menu(
            f"こんにちは。\n麻雀対戦結果管理アカウントである Mahjong Manager は {user.line_user_name} さんの快適な麻雀生活をサポートします。")
