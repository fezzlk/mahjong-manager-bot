"""対戦ごとの得点から、累計の推移を求める。DB も LINE も使わない。"""
from datetime import datetime
from typing import Dict, List

from domain_model.entities.match import Match


def cumulative_scores(matches: List[Match], line_ids: List[str]) -> Dict[str, Dict[datetime, int]]:
    """人ごとの {対戦の日時: その時点の累計}。対戦に出ていない人は含めない。"""
    histories = {line_id: {} for line_id in line_ids}
    totals = dict.fromkeys(line_ids, 0)
    for match in sorted(matches, key=lambda m: m.created_at):
        for line_id, score in match.sum_scores.items():
            if line_id in histories:
                totals[line_id] += score
                histories[line_id][match.created_at] = totals[line_id]
    return {line_id: history for line_id, history in histories.items() if history}
