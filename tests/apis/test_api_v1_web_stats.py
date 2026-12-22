"""API レイヤーテスト: Web版のランキング・統計・対戦詳細・個人成績

半荘の結果は、移行後は hanchan.results、移行前は user_hanchans コレクションに
ある。どちらのデータでも同じ値が表示され、ポイントは順位点込みの得点
(hanchan.converted_scores。LINE の累計得点と同じ)になることを固定する。
"""
import pytest

from domain_model.entities.group import Group
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.match import Match
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_hanchan import UserHanchan, UserHanchanResult
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_group_repository,
    user_hanchan_repository,
    web_user_repository,
)

LINE_GROUP_ID = "G_web_stats_000000000000000001"

# 移行後: hanchan.results に結果がある / 移行前: user_hanchans にだけある
STORAGES = ["results", "legacy"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _setup_group(line_user_id):
    group = group_repository.create(Group(line_group_id=LINE_GROUP_ID))
    user_group_repository.create(
        UserGroup(line_user_id=line_user_id, line_group_id=LINE_GROUP_ID),
    )
    match = match_repository.create(Match(line_group_id=LINE_GROUP_ID))
    return group, match


def _make_hanchan(match, storage, me):
    """Me が1着(素点40000、得点+50)の半荘を作る。"""
    raw_scores = {me: 40000, "U2": 30000, "U3": 20000, "U4": 10000}
    converted_scores = {me: 50, "U2": 10, "U3": -20, "U4": -40}
    ranked = list(enumerate(raw_scores.items(), start=1))
    results = [
        UserHanchanResult(line_user_id=uid, point=point, rank=rank)
        for rank, (uid, point) in ranked
    ]
    hanchan = hanchan_repository.create(Hanchan(
        line_group_id=LINE_GROUP_ID,
        match_id=match._id,
        raw_scores=raw_scores,
        converted_scores=converted_scores,
        results=results if storage == "results" else [],
    ))
    if storage == "legacy":
        for rank, (uid, point) in ranked:
            user_hanchan_repository.create(
                UserHanchan(line_user_id=uid, hanchan_id=hanchan._id, point=point, rank=rank),
            )
    return hanchan


def _get(client, token, path):
    resp = client.get(f"/api/v1{path}", headers=_auth(token))
    assert resp.status_code == 200
    return resp.get_json()


def _ranking_of(body, user_id):
    return next(entry for entry in body if entry["user_id"] == user_id)


@pytest.mark.parametrize("storage", STORAGES)
def test_ranking(jwt_authenticated_client, storage):
    client, token, _web_user, line_user = jwt_authenticated_client
    me = line_user.line_user_id
    group, match = _setup_group(me)
    _make_hanchan(match, storage, me)

    body = _get(client, token, f"/groups/{group._id}/ranking")

    assert [entry["total_point"] for entry in body] == [50, 10, -20, -40]
    mine = _ranking_of(body, me)
    assert mine["rank"] == 1
    assert mine["hanchan_count"] == 1
    assert mine["average_rank"] == 1
    assert mine["first_count"] == 1


@pytest.mark.parametrize("storage", STORAGES)
def test_group_stats(jwt_authenticated_client, storage):
    client, token, _web_user, line_user = jwt_authenticated_client
    me = line_user.line_user_id
    group, match = _setup_group(me)
    _make_hanchan(match, storage, me)
    _make_hanchan(match, storage, me)

    body = _get(client, token, f"/groups/{group._id}/stats")

    assert [row["jwt_api_user"] for row in body["point_history"]] == [50, 100]
    assert [row["U4"] for row in body["point_history"]] == [-40, -80]
    mine = next(r for r in body["rank_distribution"] if r["user_name"] == "jwt_api_user")
    assert mine["first"] == 2


@pytest.mark.parametrize("storage", STORAGES)
def test_match_detail(jwt_authenticated_client, storage):
    client, token, _web_user, line_user = jwt_authenticated_client
    me = line_user.line_user_id
    _group, match = _setup_group(me)
    _make_hanchan(match, storage, me)

    body = _get(client, token, f"/matches/{match._id}")

    scores = body["hanchans"][0]["scores"]
    assert [s["rank"] for s in scores] == [1, 2, 3, 4]
    assert [s["score"] for s in scores] == [40000, 30000, 20000, 10000]
    assert [s["point"] for s in scores] == [50, 10, -20, -40]


@pytest.mark.parametrize("storage", STORAGES)
@pytest.mark.parametrize("query", ["", f"?group_id={LINE_GROUP_ID}"])
def test_user_stats(jwt_authenticated_client, storage, query):
    client, token, _web_user, line_user = jwt_authenticated_client
    me = line_user.line_user_id
    _group, match = _setup_group(me)
    _make_hanchan(match, storage, me)
    _make_hanchan(match, storage, me)

    body = _get(client, token, f"/users/me/stats{query}")

    assert body["total_hanchan"] == 2
    assert body["total_point"] == 100
    assert body["average_rank"] == 1
    assert body["rank_distribution"]["first"] == 2
    assert [p["point"] for p in body["point_history"]] == [50, 100]


def test_mixed_storages_are_summed(jwt_authenticated_client):
    """移行前の半荘と移行後の半荘が混ざっていても、両方を1回ずつ数える。"""
    client, token, _web_user, line_user = jwt_authenticated_client
    me = line_user.line_user_id
    group, match = _setup_group(me)
    _make_hanchan(match, "legacy", me)
    _make_hanchan(match, "results", me)

    ranking = _get(client, token, f"/groups/{group._id}/ranking")
    stats = _get(client, token, "/users/me/stats")

    assert _ranking_of(ranking, me)["hanchan_count"] == 2
    assert _ranking_of(ranking, me)["total_point"] == 100
    assert stats["total_hanchan"] == 2
    assert stats["total_point"] == 100


def test_unfinished_deleted_and_simulated_hanchans_are_not_counted(jwt_authenticated_client):
    client, token, _web_user, line_user = jwt_authenticated_client
    me = line_user.line_user_id
    group, match = _setup_group(me)
    _make_hanchan(match, "results", me)
    deleted = _make_hanchan(match, "results", me)
    hanchan_repository.update({"_id": deleted._id}, {"is_deleted": True})
    # 素点を入力中(未確定)
    hanchan_repository.create(Hanchan(
        line_group_id=LINE_GROUP_ID, match_id=match._id, raw_scores={me: 40000},
    ))
    # 得点計算だけされ、結果が保存されていない半荘(results も user_hanchans も無い)
    hanchan_repository.create(Hanchan(
        line_group_id=LINE_GROUP_ID, match_id=match._id, converted_scores={me: 50},
    ))

    ranking = _get(client, token, f"/groups/{group._id}/ranking")
    stats = _get(client, token, f"/groups/{group._id}/stats")
    mine = _get(client, token, "/users/me/stats")

    assert _ranking_of(ranking, me)["hanchan_count"] == 1
    assert len(stats["point_history"]) == 1
    assert mine["total_hanchan"] == 1


def test_user_stats_of_other_web_user_without_line_link_is_empty(jwt_authenticated_client):
    client, token, web_user, _line_user = jwt_authenticated_client
    web_user_repository.update({"_id": web_user._id}, {"linked_line_user_id": ""})

    body = _get(client, token, "/users/me/stats")

    assert body["total_hanchan"] == 0
