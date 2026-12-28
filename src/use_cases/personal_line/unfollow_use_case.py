import logging

from application_service import (
    request_info_service,
)

logger = logging.getLogger(__name__)


class UnfollowUseCase:

    def execute(self) -> None:
        """Unfollow event

        利用者の記録は消さない。対戦は記録の _id で利用者と結び付いているため、
        消すと、友だちに戻ったときに以前の成績とつながらなくなる。
        """
        logger.info("unfollow: user=%s", request_info_service.req_line_user_id)
