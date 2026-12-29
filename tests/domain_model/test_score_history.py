"""累計の推移の計算。DB も LINE も使わないので、人数と対戦の有無の組み合わせを直接試す。"""
from datetime import datetime

import pytest

from domain_model.entities.match import Match
from domain_model.score_history import cumulative_scores

D1, D2, D3 = (datetime(2026, 12, d) for d in (1, 2, 3))


def _match(created_at, **scores):
    return Match(line_group_id="G", sum_scores=scores, created_at=created_at)


@pytest.mark.parametrize(
    ("matches", "line_ids", "expected"),
    [
        pytest.param([], [], {}, id="対象者0人・対戦なし"),
        pytest.param([], ["U1", "U2"], {}, id="対戦なし"),
        pytest.param([_match(D1, U1=10)], [], {}, id="対象者0人"),
        pytest.param([_match(D1, U1=10)], ["U1"], {"U1": {D1: 10}}, id="1人・1対戦"),
        pytest.param(
            [_match(D1, U1=10, U2=-10), _match(D2, U1=-30, U2=30)], ["U1", "U2"],
            {"U1": {D1: 10, D2: -20}, "U2": {D1: -10, D2: 20}}, id="全員に対戦がある",
        ),
        pytest.param(
            [_match(D1, U1=10, U2=-10), _match(D2, U1=5)], ["U1", "U2", "U3"],
            {"U1": {D1: 10, D2: 15}, "U2": {D1: -10}}, id="一部の人だけ対戦がない",
        ),
        pytest.param([_match(D1, U9=10)], ["U1"], {}, id="対象外の人だけの対戦"),
        pytest.param([_match(D1)], ["U1"], {}, id="得点の記録がない対戦"),
        pytest.param([_match(D1, U1=0)], ["U1"], {"U1": {D1: 0}}, id="0点は対戦ありとして扱う"),
        pytest.param(
            [_match(D3, U1=1), _match(D1, U1=10), _match(D2, U1=100)], ["U1"],
            {"U1": {D1: 10, D2: 110, D3: 111}}, id="順番が前後していても日時の順に足す",
        ),
    ],
)
def test_cumulative_scores(matches, line_ids, expected):
    assert cumulative_scores(matches, line_ids) == expected


@pytest.mark.parametrize("count", [11, 12, 13, 50])
def test_no_limit_on_the_number_of_members(count):
    scores = {f"U{i}": i for i in range(count)}
    assert len(cumulative_scores([_match(D1, **scores)], list(scores))) == count
