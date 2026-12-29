"""成績推移のグラフを、描画を差し替えずに確かめる。"""
from datetime import datetime, timedelta

import pytest

from application_service import graph_service

START = datetime(2026, 12, 1)
END = datetime(2026, 12, 28)


def _draw(histories, **kwargs):
    fig = graph_service.build_history_step_graph(
        histories=histories, start_date=START, to_dt=END, **kwargs,
    )
    ax = fig.axes[0]
    # 最後の1本は0の基準線
    return ax, [list(line.get_ydata()) for line in ax.lines[:-1]]


def _at(day):
    return START + timedelta(days=day)


@pytest.mark.parametrize("count", [2, 12, 30])
def test_each_member_has_a_line_and_a_name(count):
    histories = {f"U{i}": {_at(1): i} for i in range(count)}
    ax, lines = _draw(histories, line_id_name_dict={u: f"name-{u}" for u in histories})
    assert len(lines) == count
    assert [t.get_text() for t in ax.get_legend().get_texts()] == [f"name-{u}" for u in histories]


def test_line_starts_at_zero_and_keeps_last_total():
    _, lines = _draw({"U1": {_at(5): -5, _at(1): 10}})
    assert lines == [[0, 0, 10, -5, -5]]


@pytest.mark.parametrize("histories", [{"U1": {}}, {"U1": {_at(1): 10}, "U2": {}}])
def test_member_without_matches_stays_at_zero(histories):
    _, lines = _draw(histories)
    assert lines[-1] == [0, 0, 0]


@pytest.mark.parametrize(
    ("scores", "title", "marks"),
    [
        ([], "累計: 0pt  3対戦", []),
        ([10], "累計: +10pt  3対戦", ["▲ +10"]),
        ([0], "累計: 0pt  3対戦", ["▲ 0"]),
        ([10, -20], "累計: -20pt  3対戦", ["▲ +10", "▼ -20"]),
        ([10, -5, 10], "累計: +10pt  3対戦", ["▲ +10", "▲ +10", "▼ -5"]),
    ],
)
def test_single_member_shows_total_and_extremes(scores, title, marks):
    ax, _ = _draw({"U1": {_at(i): s for i, s in enumerate(scores, 1)}}, match_count=3)
    assert ax.get_title(loc="right") == title
    assert [t.get_text() for t in ax.texts] == marks


def test_total_is_not_shown_for_several_members():
    ax, _ = _draw({"U1": {_at(1): 1}, "U2": {_at(1): 2}})
    assert ax.get_title(loc="right") == ""
    assert list(ax.texts) == []
