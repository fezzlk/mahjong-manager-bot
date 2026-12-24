from abc import ABCMeta, abstractmethod
from typing import List

from domain_model.entities.user_group import UserGroup


class IUserGroupService(metaclass=ABCMeta):

    @abstractmethod
    def find_all_by_line_group_id(self, line_group_id: str) -> List[UserGroup]:
        pass

    @abstractmethod
    def find_line_user_ids_by_line_group_ids(self, line_group_ids: List[str]) -> List[str]:
        pass
