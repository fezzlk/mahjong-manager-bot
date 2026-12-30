"""大量履歴でも問い合わせが行数に比例せず、ページの境界と認可を保つ。"""

import base64
import json
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest
from bson.objectid import ObjectId

from domain_model.entities.group import Group
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.match import Match, MatchStatus
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_hanchan import UserHanchan, UserHanchanResult
from domain_model.entities.web_user import WebUser
from domain_service import user_hanchan_service
from mongo_client import hanchans_collection
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_group_repository,
    user_hanchan_repository,
    user_repository,
    web_user_repository,
)
from repositories.free_play_repository import free_play_repository


def room(auth):
    client, token, _, user = auth
    group = group_repository.create(Group(line_group_id="performance-group"))
    user_group_repository.create(UserGroup(
        line_user_id=user.line_user_id, line_group_id=group.line_group_id,
    ))
    return client, {"Authorization": f"Bearer {token}"}, group, user


def add_hanchan(match, user_id, *, created_at=None):
    return hanchan_repository.create(Hanchan(
        line_group_id=match.line_group_id, match_id=match._id,
        converted_scores={user_id: 50}, raw_scores={user_id: 40000},
        results=[UserHanchanResult(line_user_id=user_id, point=40000, rank=1)],
        created_at=created_at,
    ))


def test_match_pages_with_equal_dates_deletion_and_new_insertion(jwt_authenticated_client):
    client, headers, group, _ = room(jwt_authenticated_client)
    when = datetime(2026, 1, 1)
    matches = [match_repository.create(Match(
        line_group_id=group.line_group_id, created_at=when,
    )) for _ in range(45)]
    # 他のグループ・削除・シミュレーションは、全ページで除外する。
    for gid, deleted, status in [
        ("private-group", False, MatchStatus.open.value),
        (group.line_group_id, True, MatchStatus.open.value),
        (group.line_group_id, False, MatchStatus.sim.value),
    ]:
        match_repository.create(Match(line_group_id=gid, is_deleted=deleted, status=status))
    url = f"/api/v1/groups/{group._id}/matches"
    first = client.get(url, headers=headers, query_string={"limit": 20})
    assert len(first.json) == 20
    cursor = first.headers["X-Next-Cursor"]
    expected = [str(m._id) for m in reversed(matches)]
    assert [m["id"] for m in first.json] == expected[:20]
    # カーソルの対戦自体が削除されても続きは取れる。新着で境界がずれない。
    match_repository.update({"_id": matches[-20]._id}, {"is_deleted": True})
    match_repository.create(Match(line_group_id=group.line_group_id))
    seen = [m["id"] for m in first.json]
    while cursor:
        response = client.get(url, headers=headers, query_string={"cursor": cursor})
        assert response.status_code == 200
        seen.extend(m["id"] for m in response.json)
        cursor = response.headers.get("X-Next-Cursor")
    assert seen == expected
    assert len(seen) == len(set(seen))


@pytest.mark.parametrize("args", [
    {"limit": "0"}, {"limit": "101"}, {"limit": "-1"}, {"limit": "abc"},
    {"cursor": ""}, {"cursor": "bad"}, {"cursor": "a" * 257},
    {"cursor": base64.urlsafe_b64encode(json.dumps(["2026-01-01", "invalid"]).encode()).decode()},
    {"cursor": base64.urlsafe_b64encode(b"{}").decode()},
    {"cursor": base64.urlsafe_b64encode(json.dumps(["2026-01-01", None]).encode()).decode()},
    {"cursor": base64.urlsafe_b64encode(json.dumps(["2026-01-01T00:00:00+09:00", "000000000000000000000001"]).encode()).decode()},
])
def test_invalid_match_page_is_400(jwt_authenticated_client, args):
    client, headers, group, _ = room(jwt_authenticated_client)
    response = client.get(f"/api/v1/groups/{group._id}/matches", headers=headers, query_string=args)
    assert response.status_code == 400


def test_match_page_counts_only_visible_archived_hanchans(jwt_authenticated_client, monkeypatch):
    client, headers, group, user = room(jwt_authenticated_client)
    match = match_repository.create(Match(line_group_id=group.line_group_id))
    add_hanchan(match, user.line_user_id)
    deleted = add_hanchan(match, user.line_user_id)
    hanchan_repository.update({"_id": deleted._id}, {"is_deleted": True})
    hanchan_repository.create(Hanchan(line_group_id=group.line_group_id, match_id=match._id))
    read = Mock(side_effect=AssertionError("一覧で半荘本文を読んでいる"))
    monkeypatch.setattr(hanchan_repository, "find", read)
    response = client.get(f"/api/v1/groups/{group._id}/matches", headers=headers)
    assert response.status_code == 200
    assert response.json[0]["hanchan_count"] == 1
    assert "X-Next-Cursor" not in response.headers


@pytest.mark.parametrize("endpoint", ["ranking", "stats"])
@pytest.mark.parametrize("count", [1, 60])
def test_group_aggregation_queries_do_not_grow_per_match(jwt_authenticated_client, monkeypatch, endpoint, count):
    client, headers, group, user = room(jwt_authenticated_client)
    for _ in range(count):
        match = match_repository.create(Match(line_group_id=group.line_group_id))
        add_hanchan(match, user.line_user_id)
    reads = Mock(wraps=hanchan_repository.find)
    names = Mock(wraps=user_repository.find)
    monkeypatch.setattr(hanchan_repository, "find", reads)
    monkeypatch.setattr(user_repository, "find", names)
    response = client.get(f"/api/v1/groups/{group._id}/{endpoint}", headers=headers)
    assert response.status_code == 200
    assert reads.call_count == 1
    assert names.call_count == 1
    if endpoint == "ranking":
        assert response.json[0]["hanchan_count"] == count
        assert response.json[0]["total_point"] == 50 * count
    else:
        assert len(response.json["point_history"]) == count
        assert response.json["point_history"][-1][user.display_name] == 50 * count


def test_match_detail_resolves_repeated_players_once(jwt_authenticated_client, monkeypatch):
    client, headers, group, user = room(jwt_authenticated_client)
    match = match_repository.create(Match(line_group_id=group.line_group_id))
    for _ in range(30):
        add_hanchan(match, user.line_user_id)
    names = Mock(wraps=user_repository.find)
    monkeypatch.setattr(user_repository, "find", names)
    response = client.get(f"/api/v1/matches/{match._id}", headers=headers)
    assert len(response.json["hanchans"]) == 30
    assert names.call_count == 1


def test_group_list_uses_two_membership_reads(jwt_authenticated_client, monkeypatch):
    client, headers, group, user = room(jwt_authenticated_client)
    for n in range(12):
        extra = group_repository.create(Group(line_group_id=f"extra-{n}"))
        user_group_repository.create(UserGroup(line_user_id=user.line_user_id, line_group_id=extra.line_group_id))
    groups = Mock(wraps=group_repository.find)
    members = Mock(wraps=user_group_repository.find)
    monkeypatch.setattr(group_repository, "find", groups)
    monkeypatch.setattr(user_group_repository, "find", members)
    response = client.get("/api/v1/groups", headers=headers)
    assert len(response.json) == 13
    assert all(g["member_count"] == 1 for g in response.json)
    assert groups.call_count == 1
    assert members.call_count == 2


def test_stats_history_is_chronological_across_overlapping_matches(jwt_authenticated_client):
    client, headers, group, user = room(jwt_authenticated_client)
    first = match_repository.create(Match(line_group_id=group.line_group_id))
    second = match_repository.create(Match(line_group_id=group.line_group_id))
    when = datetime(2026, 1, 1)
    add_hanchan(first, user.line_user_id, created_at=when)
    add_hanchan(first, user.line_user_id, created_at=when + timedelta(days=2))
    add_hanchan(second, user.line_user_id, created_at=when + timedelta(days=1))
    response = client.get(f"/api/v1/groups/{group._id}/stats", headers=headers)
    assert [r["date"] for r in response.json["point_history"]] == ["01/01", "01/02", "01/03"]


@pytest.mark.parametrize("endpoint", ["ranking", "stats"])
def test_all_stats_exclude_deleted_and_simulated_parent_matches(jwt_authenticated_client, endpoint):
    client, headers, group, user = room(jwt_authenticated_client)
    for deleted, status in [
        (False, MatchStatus.settled.value),
        (True, MatchStatus.settled.value),
        (False, MatchStatus.sim.value),
    ]:
        match = match_repository.create(Match(
            line_group_id=group.line_group_id, is_deleted=deleted, status=status,
        ))
        add_hanchan(match, user.line_user_id)
    path = f"/api/v1/groups/{group._id}/{endpoint}"
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    if endpoint == "ranking":
        assert response.json[0]["hanchan_count"] == 1
        assert response.json[0]["total_point"] == 50
    else:
        assert len(response.json["point_history"]) == 1


def test_cursor_cannot_bypass_group_membership(jwt_authenticated_client):
    client, headers, group, _ = room(jwt_authenticated_client)
    private = group_repository.create(Group(line_group_id="private-group"))
    response = client.get(f"/api/v1/groups/{private._id}/matches", headers=headers, query_string={"cursor": "bad"})
    assert response.status_code == 403


def test_legacy_results_are_batched_without_losing_scores(monkeypatch):
    hanchans = [Hanchan(
        line_group_id="legacy", match_id=1, _id=ObjectId(), converted_scores={"U1": 50},
    ) for _ in range(501)]

    def find(query):
        return [UserHanchan(line_user_id="U1", hanchan_id=identity, point=40000, rank=1)
                for identity in query["hanchan_id"]["$in"]]

    reads = Mock(side_effect=find)
    monkeypatch.setattr(user_hanchan_repository, "find", reads)
    result = user_hanchan_service.find_all_scored_by_hanchans(hanchans)
    assert len(result) == 501
    assert sum(r.point for r in result) == 501 * 50
    assert [len(call.args[0]["hanchan_id"]["$in"]) for call in reads.call_args_list] == [500, 1]


def test_unpaged_api_keeps_old_clients_complete(jwt_authenticated_client):
    client, headers, group, _ = room(jwt_authenticated_client)
    for _ in range(25):
        match_repository.create(Match(line_group_id=group.line_group_id))
    response = client.get(f"/api/v1/groups/{group._id}/matches", headers=headers)
    assert len(response.json) == 25
    assert "X-Next-Cursor" not in response.headers


@pytest.mark.parametrize("count", [0, 1, 500, 501, 1237])
@pytest.mark.parametrize("endpoint", ["group", "personal"])
def test_history_is_bounded_but_full_totals_and_endpoints_remain(jwt_authenticated_client, count, endpoint):
    client, headers, group, user = room(jwt_authenticated_client)
    match = match_repository.create(Match(line_group_id=group.line_group_id))
    if count:
        hanchans_collection.insert_many([
            {
                "line_group_id": group.line_group_id, "match_id": match._id,
                "converted_scores": {user.line_user_id: 50},
                "results": [{"line_user_id": user.line_user_id, "point": 40000, "rank": 1}],
                "created_at": datetime(2020, 1, 1) + timedelta(days=i),
            }
            for i in range(count)
        ])
    path = f"/api/v1/groups/{group._id}/stats" if endpoint == "group" else "/api/v1/users/me/stats"
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    body = response.json
    history = body["point_history"]
    assert body["point_history_count"] == count
    assert len(history) == min(count, 500)
    if count:
        key = user.display_name if endpoint == "group" else "point"
        assert history[0][key] == 50
        assert history[-1][key] == count * 50
        assert history[0]["date"] == "01/01"
        assert history[-1]["date"] == (datetime(2020, 1, 1) + timedelta(days=count - 1)).strftime("%m/%d")
    if endpoint == "group":
        assert sum(row["first"] for row in body["rank_distribution"]) == count
    else:
        assert body["total_hanchan"] == count
        assert body["total_point"] == count * 50
        assert body["average_rank"] == (1 if count else 0)
        assert body["rank_distribution"]["first"] == count


@pytest.mark.parametrize("kind", ["all", "set", "free"])
def test_integrated_personal_history_samples_all_kinds_without_counting_unscored_points(jwt_authenticated_client, kind):
    client, headers, group, user = room(jwt_authenticated_client)
    hanchans_collection.insert_many([
        {
            "line_group_id": group.line_group_id, "match_id": ObjectId(),
            "converted_scores": {user.line_user_id: 50} if i < 601 else {},
            "results": [{"line_user_id": user.line_user_id, "point": 40000, "rank": 1}],
            "created_at": datetime(2020, 1, 1) + timedelta(days=i),
        }
        for i in range(603)
    ])
    free_play_repository.records.insert_many([
        {
            "owner": user.line_user_id, "rank": 1, "raw_score": 40000, "point": 10,
            "created_at": datetime(2020, 1, 1) + timedelta(days=1000 + i),
        }
        for i in range(600)
    ])
    response = client.get("/api/v1/users/me/stats", headers=headers, query_string={"kind": kind})
    assert response.status_code == 200
    body = response.json
    expected_total = {"all": 1203, "set": 603, "free": 600}[kind]
    expected_count = {"all": 1201, "set": 601, "free": 600}[kind]
    expected_point = {"all": 601 * 50 + 600 * 10, "set": 601 * 50, "free": 600 * 10}[kind]
    assert body["total_hanchan"] == expected_total
    assert body["point_history_count"] == expected_count
    assert len(body["point_history"]) == 500
    assert body["point_history"][-1]["point"] == expected_point
    assert body["total_point"] == expected_point
    assert body["average_rank"] == 1
    assert body["rank_distribution"]["first"] == expected_total
    assert body["unscored_hanchan"] == (0 if kind == "free" else 2)


def test_other_user_history_is_bounded_with_shared_group_authorization(jwt_authenticated_client):
    client, headers, group, _ = room(jwt_authenticated_client)
    target = web_user_repository.create(WebUser(
        user_code="target-performance", name="Target", linked_line_user_id="Utarget-performance",
    ))
    user_group_repository.create(UserGroup(line_user_id=target.linked_line_user_id, line_group_id=group.line_group_id))
    hanchans_collection.insert_many([
        {
            "line_group_id": group.line_group_id, "match_id": ObjectId(),
            "converted_scores": {target.linked_line_user_id: 50},
            "results": [{"line_user_id": target.linked_line_user_id, "point": 40000, "rank": 1}],
            "created_at": datetime(2020, 1, 1) + timedelta(days=i),
        }
        for i in range(601)
    ])
    response = client.get(f"/api/v1/users/{target._id}/stats", headers=headers)
    assert response.status_code == 200
    assert response.json["point_history_count"] == 601
    assert len(response.json["point_history"]) == 500
    assert response.json["total_point"] == 601 * 50
