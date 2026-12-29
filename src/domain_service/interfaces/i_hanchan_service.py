from abc import ABCMeta, abstractmethod
from typing import Dict, List, Optional

from bson.objectid import ObjectId

from domain_model.entities.hanchan import Hanchan
from domain_model.entities.user_hanchan import UserHanchanResult


class IHanchanService(metaclass=ABCMeta):

    @abstractmethod
    def add_or_drop_raw_score(
        self,
        line_group_id: str,
        line_user_id: str,
        raw_score: int,
    ) -> Hanchan:
        pass

    @abstractmethod
    def find_one_by_id(self, _id: ObjectId) -> Optional[Hanchan]:
        pass

    @abstractmethod
    def create_with_line_group_id_and_match_id(self, line_group_id: str, match_id: ObjectId) -> Hanchan:
        pass

    @abstractmethod
    def find_all_archived_by_match_id(self, match_id: ObjectId) -> List[Hanchan]:
        pass

    @abstractmethod
    def sum_converted_scores_by_match_id(self, match_id: ObjectId) -> Dict[str, int]:
        pass

    @abstractmethod
    def has_any_by_match_id(self, match_id: ObjectId) -> bool:
        pass

    @abstractmethod
    def find_all_archived_by_match_ids(self, match_ids: List[ObjectId]) -> List[Hanchan]:
        pass

    @abstractmethod
    def update(self, target: Hanchan) -> None:
        pass

    @abstractmethod
    def save_converted_scores(
        self, hanchan_id: ObjectId, raw_scores: Dict[str, int], converted_scores: Dict[str, int],
    ) -> bool:
        pass

    @abstractmethod
    def clear_converted_scores(self, hanchan_id: ObjectId) -> None:
        pass

    @abstractmethod
    def set_results(self, hanchan_id: ObjectId, results: List[UserHanchanResult]) -> None:
        pass

    @abstractmethod
    def disable_by_match_id(self, match_id: ObjectId) -> None:
        pass
