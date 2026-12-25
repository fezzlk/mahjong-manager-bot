"""API レイヤーテスト: 他人のユーザー情報・成績の閲覧権限"""
import pytest

from domain_model.entities.group import Group
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_hanchan import UserHanchanResult
from domain_model.entities.web_user import WebUser
from repositories import (
    group_repository,
    hanchan_repository,
    user_group_repository,
    web_user_repository,
)

SHARED = "G_authz_shared_00000000000000001"
PRIVATE = "G_authz_private_0000000000000001"
TARGET = "U_authz_target_00000000000000001"


def _get(client, token, path):
    return client.get(f"/api/v1{path}", headers={"Authorization": f"Bearer {token}"})


def _make_target():
    """SHARED と PRIVATE に所属し、それぞれで1半荘打った他人。"""
    target = web_user_repository.create(WebUser(
        user_code="target@example.com",
        name="Target",
        email="target@example.com",
        linked_line_user_id=TARGET,
    ))
    for line_group_id, score in ((SHARED, 30), (PRIVATE, 50)):
        group_repository.create(Group(line_group_id=line_group_id))
        user_group_repository.create(
            UserGroup(line_user_id=TARGET, line_group_id=line_group_id),
        )
        hanchan_repository.create(Hanchan(
            line_group_id=line_group_id,
            match_id=1,
            converted_scores={TARGET: score},
            results=[UserHanchanResult(line_user_id=TARGET, point=score * 1000, rank=1)],
        ))
    return target


@pytest.mark.parametrize("suffix", ["", "/stats"])
def test_stranger_cannot_read(jwt_authenticated_client, suffix):
    client, token, _web_user, _line_user = jwt_authenticated_client
    target = _make_target()

    resp = _get(client, token, f"/users/{target._id}{suffix}")

    assert resp.status_code in (403, 404), resp.get_json()


def test_group_member_does_not_get_private_fields(jwt_authenticated_client):
    client, token, _web_user, line_user = jwt_authenticated_client
    target = _make_target()
    user_group_repository.create(
        UserGroup(line_user_id=line_user.line_user_id, line_group_id=SHARED),
    )

    resp = _get(client, token, f"/users/{target._id}")

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["name"] == "Target"
    assert "email" not in body
    assert "line_user_id" not in body


def _join(line_user_id, line_group_id):
    user_group_repository.create(
        UserGroup(line_user_id=line_user_id, line_group_id=line_group_id),
    )


@pytest.mark.parametrize(("query", "count", "total"), [
    ("", 1, 30),
    (f"?group_id={SHARED}", 1, 30),
    (f"?group_id={PRIVATE}", 0, 0),
])
def test_group_member_sees_only_shared_group_stats(
    jwt_authenticated_client, query, count, total,
):
    client, token, _web_user, line_user = jwt_authenticated_client
    target = _make_target()
    _join(line_user.line_user_id, SHARED)

    resp = _get(client, token, f"/users/{target._id}/stats{query}")

    assert resp.status_code == 200
    body = resp.get_json()
    assert (body["total_hanchan"], body["total_point"]) == (count, total)


@pytest.mark.parametrize("merged_member", ["viewer", "target"])
def test_shared_group_after_merge(jwt_authenticated_client, merged_member):
    """片方が統合元にしか登録されていなくても、統合先が同じなら共通グループ。"""
    client, token, _web_user, line_user = jwt_authenticated_client
    target = _make_target()
    destination = "G_authz_destination_000000000001"
    group_repository.create(Group(line_group_id=destination))
    old = group_repository.find({"line_group_id": SHARED})[0]
    group_repository.update(
        {"_id": old._id}, {"merged_into": destination},
    )
    if merged_member == "viewer":
        # 閲覧者は統合元だけ、相手は統合先だけに登録されている
        _join(line_user.line_user_id, SHARED)
        user_group_repository.delete(
            {"line_user_id": TARGET, "line_group_id": SHARED},
        )
        _join(TARGET, destination)
    else:
        # 閲覧者は統合先だけ、相手は統合元だけに登録されている
        _join(line_user.line_user_id, destination)

    resp = _get(client, token, f"/users/{target._id}/stats")

    assert resp.status_code == 200
    assert resp.get_json()["total_point"] == 30


@pytest.mark.parametrize("path", ["{id}", "{id}/stats", "me/stats"])
def test_own_data_is_unrestricted(jwt_authenticated_client, path):
    """本人はグループに所属していなくても(退会後など)全て見られる。"""
    client, token, web_user, line_user = jwt_authenticated_client
    hanchan_repository.create(Hanchan(
        line_group_id=PRIVATE,
        match_id=1,
        converted_scores={line_user.line_user_id: 20},
        results=[UserHanchanResult(line_user_id=line_user.line_user_id, point=40000, rank=1)],
    ))

    resp = _get(client, token, f"/users/{path.format(id=web_user._id)}")

    assert resp.status_code == 200
    body = resp.get_json()
    if path == "{id}":
        assert body["email"] == web_user.email
        assert body["line_user_id"] == line_user.line_user_id
    else:
        assert body["total_point"] == 20
