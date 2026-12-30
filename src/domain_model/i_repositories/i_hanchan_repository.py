from abc import ABCMeta, abstractmethod
from typing import Dict, List, Tuple

from pymongo import ASCENDING

from domain_model.entities.hanchan import Hanchan


class IHanchanRepository(metaclass=ABCMeta):

    @abstractmethod
    def count_archived_by_match_ids(self, match_ids) -> dict:
        pass

    @abstractmethod
    def create(
        self,
        new_record: Hanchan,
    ) -> Hanchan:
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
    ) -> List[Hanchan]:
        pass

    @abstractmethod
    def update(
        self,
        query: Dict[str, any],
        new_values: Dict[str, any],
    ) -> int:
        pass
