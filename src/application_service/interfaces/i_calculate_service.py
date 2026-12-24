from abc import ABCMeta, abstractmethod
from typing import Dict, List, Tuple


class ICalculateService(metaclass=ABCMeta):

    @abstractmethod
    def run(
        self,
        points: Dict[str, int],
        ranking_prize: List[int],
        tobi_prize: int = 0,
        rounding_method: str = None,
        tobashita_player_id: str = None,
        return_points: int = 30000,
    ) -> Dict[str, int]:
        pass

    @abstractmethod
    def calculate_prices(
        self,
        sum_scores: Dict[str, int],
        chip_scores: Dict[str, int],
        rate: int,
        chip_rate: int,
    ) -> Tuple[Dict[str, int], Dict[str, int]]:
        pass
