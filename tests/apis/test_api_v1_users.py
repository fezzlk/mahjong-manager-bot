"""API レイヤーテスト: 他人のユーザー情報・成績の閲覧権限"""
import pytest

from domain_model.entities.hanchan import Hanchan
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_hanchan import UserHanchan
from domain_model.entities.web_user import WebUser
from repositories import (
    hanchan_repository,
    user_group_repository,
    user_hanchan_repository,
    web_user_repository,
)

SHARED = "G_authz_shared_00000000000000001"
PRIVATE = "G_authz_private_0000000000000001"
TARGET = "U_authz_target_00000000000000001"


def _get(client, token, path):
    return client.get(f"/api/v1{path}", headers={"Authorization": f"Bearer {token}"})


def _join(line_user_id, line_group_id):
    user_group_repository.create(
        UserGroup(line_user_id=line_user_id, line_group_id=line_group_id),
    )


def _play(line_user_id, line_group_id, point, is_deleted=False):
    hanchan = hanchan_repository.create(Hanchan(
        line_group_id=line_group_id, match_id=1, is_deleted=is_deleted,
    ))
    user_hanchan_repository.create(UserHanchan(
        line_user_id=line_user_id, hanchan_id=hanchan._id, point=point, rank=1,
    ))


def _make_target(line_user_id=TARGET):
    """SHARED と PRIVATE に所属し、それぞれで1半荘打った他人。"""
    target = web_user_repository.create(WebUser(
        user_code="target@example.com",
        name="Target",
        email="target@example.com",
        linked_line_user_id=line_user_id,
    ))
    if line_user_id:
        for line_group_id, point in ((SHARED, 30000), (PRIVATE, 50000)):
            _join(line_user_id, line_group_id)
            _play(line_user_id, line_group_id, point)
    return target


@pytest.mark.parametrize("suffix", ["", "/stats"])
def test_stranger_cannot_read(jwt_authenticated_client, suffix):
    client, token, _web_user, _line_user = jwt_authenticated_client
    target = _make_target()

    resp = _get(client, token, f"/users/{target._id}{suffix}")

    assert resp.status_code == 403, resp.get_json()


@pytest.mark.parametrize("linked", ["", None])
@pytest.mark.parametrize("suffix", ["", "/stats"])
def test_unlinked_target_is_forbidden(jwt_authenticated_client, suffix, linked):
    client, token, _web_user, line_user = jwt_authenticated_client
    _join(line_user.line_user_id, SHARED)
    target = _make_target(linked)

    resp = _get(client, token, f"/users/{target._id}{suffix}")

    assert resp.status_code == 403


def test_group_member_gets_only_id_and_name(jwt_authenticated_client):
    client, token, _web_user, line_user = jwt_authenticated_client
    target = _make_target()
    _join(line_user.line_user_id, SHARED)

    resp = _get(client, token, f"/users/{target._id}")

    assert resp.status_code == 200
    assert resp.get_json() == {"id": str(target._id), "name": "Target"}


def test_group_member_sees_only_shared_group_stats(jwt_authenticated_client):
    client, token, _web_user, line_user = jwt_authenticated_client
    target = _make_target()
    _play(TARGET, SHARED, 70000, is_deleted=True)
    _join(line_user.line_user_id, SHARED)

    resp = _get(client, token, f"/users/{target._id}/stats")

    assert resp.status_code == 200
    body = resp.get_json()
    assert (body["total_hanchan"], body["total_point"]) == (1, 30)
    assert [p["point"] for p in body["point_history"]] == [30]


@pytest.mark.parametrize("path", ["{id}", "{id}/stats", "me/stats"])
def test_own_data_is_unrestricted(jwt_authenticated_client, path):
    """本人はグループに所属していなくても全て見られる。"""
    client, token, web_user, line_user = jwt_authenticated_client
    _play(line_user.line_user_id, PRIVATE, 40000)

    resp = _get(client, token, f"/users/{path.format(id=web_user._id)}")

    assert resp.status_code == 200
    body = resp.get_json()
    if path == "{id}":
        assert body["email"] == web_user.email
        assert body["line_user_id"] == line_user.line_user_id
    else:
        assert body["total_point"] == 40
