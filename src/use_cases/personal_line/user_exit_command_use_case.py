from application_service import (
    reply_service,
)
from domain_model.entities.user import UserMode
from domain_service import (
    user_service,
)
from repositories.free_play_repository import free_play_repository


class UserExitCommandUseCase:

    def execute(
        self,
        line_user_id: str,
    ) -> None:
        free_play_repository.cancel(line_user_id)
        user_service.chmod(line_user_id, UserMode.wait)
        reply_service.add_message("処理を中断しました。")
