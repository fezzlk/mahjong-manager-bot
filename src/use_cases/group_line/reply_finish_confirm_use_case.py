from bson.errors import InvalidId
from bson.objectid import ObjectId

from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.match import MatchStatus
from domain_service import match_service


class ReplyFinishConfirmUseCase:

    def execute(self) -> None:
        match_id = request_info_service.params.get("to")
        if not match_id:
            reply_service.add_confirm_finish_menu()
            return
        try:
            match = match_service.find_one_by_id(ObjectId(match_id))
        except InvalidId:
            match = None
        if (
            match is None
            or match.line_group_id != request_info_service.req_line_group_id
            or match.status != MatchStatus.open.value
        ):
            reply_service.add_message("指定された対戦が見つかりません。")
            return
        reply_service.add_confirm_finish_menu(match)
