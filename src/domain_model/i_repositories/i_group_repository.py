from abc import ABCMeta, abstractmethod
from typing import Dict, List, Tuple

from pymongo import ASCENDING

from domain_model.entities.group import Group


class IGroupRepository(metaclass=ABCMeta):

    @abstractmethod
    def create(
        self,
        new_record: Group,
    ) -> Group:
        pass

    @abstractmethod
    def delete(
        self,
        query: Dict[str, any] = {},
    ) -> int:
        pass

    @abstractmethod
    def find(
        self,
        query: Dict[str, any] = {},
        sort: List[Tuple[str, any]] = [("_id", ASCENDING)],
    ) -> List[Group]:
        pass

    @abstractmethod
    def find_or_create(self, new_record: Group) -> Group:
        pass

    @abstractmethod
    def add_pending_web_edits(self, line_group_id: str, count: int) -> None:
        pass

    @abstractmethod
    def take_pending_web_edits(self, line_group_id: str) -> int:
        pass

    @abstractmethod
    def find_test_line_group_ids(self) -> List[str]:
        pass

    @abstractmethod
    def update(
        self,
        query: Dict[str, any],
        new_values: Dict[str, any],
    ) -> int:
        pass
