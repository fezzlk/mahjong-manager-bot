"""LINE に返すグラフ画像が、前の画像や他の人の画像と混ざらないことを確かめる。"""
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

import env_var
from application_service import graph_service


def test_url_changes_every_time(monkeypatch):
    """同じ URL に上書きすると、キャッシュに残った前の画像が表示される。"""
    monkeypatch.setattr(env_var, "GCS_BUCKET_NAME", "bucket")
    monkeypatch.setattr(graph_service, "_upload_to_gcs", lambda _buf, path: (path, None))

    urls = [
        graph_service.save_figure(graph_service.new_figure()[0], "/group_history/U1.png")[0]
        for _ in range(2)
    ]

    assert urls[0] != urls[1]
    assert all(u.startswith("/group_history/U1_") and u.endswith(".png") for u in urls)


def test_concurrent_graphs_are_not_mixed(monkeypatch):
    """同時に描いても、1人で描いたときと同じ画像になる。"""
    monkeypatch.setattr(env_var, "GCS_BUCKET_NAME", "bucket")
    monkeypatch.setattr(graph_service, "_upload_to_gcs", lambda buf, _path: (buf.getvalue(), None))

    def draw(n):
        image, err = graph_service.create_users_point_plot_graph_url(
            {f"U{n}": f"user{n}"}, {f"U{n}": [0, n + 1, -n * 2, n * 3]}, "/a.png",
        )
        assert err is None
        return image

    expected = [draw(n) for n in range(4)]
    barrier = threading.Barrier(4)

    def draw_together(n):
        barrier.wait(timeout=10)
        return draw(n)

    with ThreadPoolExecutor(4) as pool:
        for _ in range(10):
            assert list(pool.map(draw_together, range(4))) == expected


@pytest.mark.parametrize("period_label", [None, "半年 (2026/07/01〜)"])
def test_history_graph_starts_at_start_date(period_label):
    """対戦が9月からでも、左端は選んだ期間の始まり(日本時間)になる。"""
    fig = graph_service.build_history_step_graph(
        histories={"U1": {datetime(2026, 9, 19, 12): -69}},
        start_date=datetime(2026, 6, 30, 15),
        to_dt=datetime(2026, 12, 28),
        period_label=period_label,
    )

    ax = fig.axes[0]
    left = ax.xaxis.get_major_locator().viewlim_to_dt()[0].replace(tzinfo=None)
    assert left == datetime(2026, 6, 30, 23, 59)
    assert ax.get_title(loc="left") == (period_label or "")
