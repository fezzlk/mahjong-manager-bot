"""user"""

from typing import List

from domain_model.entities.user_group import UserGroup
from repositories import user_group_repository

from .interfaces.i_user_group_service import IUserGroupService


class UserGroupService(IUserGroupService):

    def find_all_by_line_group_id(self, line_group_id: str) -> List[UserGroup]:
        return user_group_repository.find(query={"line_group_id": line_group_id})

    def find_line_user_ids_by_line_group_ids(self, line_group_ids: List[str]) -> List[str]:
        """複数グループ(統合元を含む実効グループなど)の参加者を、重複なしで返す。"""
        user_groups = user_group_repository.find(
            query={"line_group_id": {"$in": line_group_ids}},
        )
        return list(dict.fromkeys(ug.line_user_id for ug in user_groups))

    def find_all_by_line_user_id(self, line_user_id: str) -> List[UserGroup]:
        return user_group_repository.find(query={"line_user_id": line_user_id})
