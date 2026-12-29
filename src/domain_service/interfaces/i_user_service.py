from abc import ABCMeta, abstractmethod
from typing import List

from domain_model.entities.user import User, UserMode


class IUserService(metaclass=ABCMeta):

    @abstractmethod
    def get_line_user_id_by_name(
        self,
        line_user_name: str,
        line_user_ids: List[str],
    ) -> str:
        pass

    @abstractmethod
    def get_name_by_line_user_id(
        self,
        line_user_id: str,
    ) -> str:
        pass

    @abstractmethod
    def find_or_create_by_profile(
        self,
        profile,
    ) -> User:
        pass

    @abstractmethod
    def find_or_create_group_member(
        self,
        line_user_id: str,
        line_group_id: str,
    ) -> User:
        pass

    @abstractmethod
    def get_mode(self, line_user_id: str) -> str:
        pass

    @abstractmethod
    def chmod(
        self,
        line_user_id: str,
        mode: UserMode,
    ) -> User:
        pass
