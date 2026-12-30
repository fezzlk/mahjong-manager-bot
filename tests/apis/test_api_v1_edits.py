"""API レイヤーテスト: /api/v1/hanchans, /api/v1/matches (編集系エンドポイント)

Web UI からの素点・チップ修正、半荘・対戦削除のテスト。
"""
import pytest

from application_service import calculate_service, message_service
from domain_model.entities.group import Group
from domain_model.entities.group_setting import EmbeddedGroupSettings
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.match import Match, MatchStatus
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_hanchan import UserHanchan
from domain_service import group_service
from extensions import limiter
from messaging_api_setting import line_bot_api
from mongo_client import audit_logs_collection
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_group_repository,
    user_hanchan_repository,
)


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    """編集APIは1分に30回までのため、テストの数で制限にかからないようにする。"""
    limiter.reset()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _make_group_and_membership(line_group_id, line_user_id):
    group_repository.create(Group(line_group_id=line_group_id))
    user_group_repository.create(
        UserGroup(line_user_id=line_user_id, line_group_id=line_group_id),
    )


VALID_SCORES = {"U1": 40000, "U2": 30000, "U3": 20000, "U4": 10000}
# 修正前の得点。計算結果と見分けられるよう、実際にはない値にしておく
OLD_CONVERTED = {"U1": 1, "U2": 1, "U3": -1, "U4": -1}


def _make_match_with_hanchan(line_group_id, raw_scores=None, confirmed=True):
    raw_scores = raw_scores or VALID_SCORES
    converted_scores = {u: OLD_CONVERTED[u] for u in raw_scores} if confirmed else {}
    match = match_repository.create(Match(line_group_id=line_group_id))
    hanchan = hanchan_repository.create(
        Hanchan(
            line_group_id=line_group_id,
            match_id=match._id,
            raw_scores=raw_scores,
            converted_scores=converted_scores,
        ),
    )
    for i, (uid, score) in enumerate(
        sorted(raw_scores.items(), key=lambda x: x[1], reverse=True),
    ):
        user_hanchan_repository.create(
            UserHanchan(line_user_id=uid, hanchan_id=hanchan._id, point=score, rank=i + 1),
        )
    return match, hanchan


# ─── DELETE /api/v1/hanchans/<id> ──────────────────────────────

def test_delete_hanchan_without_token_returns_401(client):
    resp = client.delete("/api/v1/hanchans/000000000000000000000000")
    assert resp.status_code == 401


def test_delete_hanchan_returns_404_for_invalid_id(jwt_authenticated_client):
    client, token, _web_user, _line_user = jwt_authenticated_client
    resp = client.delete("/api/v1/hanchans/not-an-object-id", headers=_auth(token))
    assert resp.status_code == 404


def test_delete_hanchan_returns_403_when_not_member(jwt_authenticated_client, mocker):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, _line_user = jwt_authenticated_client
    line_group_id = "G_edits_delete_hanchan_403_0001"
    group_repository.create(Group(line_group_id=line_group_id))
    _match, hanchan = _make_match_with_hanchan(line_group_id)
    # メンバー登録はしない

    resp = client.delete(f"/api/v1/hanchans/{hanchan._id}", headers=_auth(token))
    assert resp.status_code == 403


def test_delete_hanchan_allows_destination_group_member_after_merge(
    jwt_authenticated_client, mocker,
):
    """グループ統合(merged_into)後、統合先グループのメンバーは統合元グループ由来の
    半荘も削除できることを確認する(FEZ-58、Codex review指摘)
    """
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    source_group_id = "G_edits_merge_src_hanchan_0001"
    destination_group_id = "G_edits_merge_dst_hanchan_0001"
    group_repository.create(Group(line_group_id=source_group_id))
    group_repository.create(
        Group(line_group_id=destination_group_id, merged_into=None),
    )
    group_repository.update(
        {"line_group_id": source_group_id},
        {"merged_into": destination_group_id},
    )
    # line_userは統合先グループにのみ所属(統合元へのメンバーシップは引き継がれない)
    user_group_repository.create(
        UserGroup(line_user_id=line_user.line_user_id, line_group_id=destination_group_id),
    )
    _match, hanchan = _make_match_with_hanchan(source_group_id)

    resp = client.delete(f"/api/v1/hanchans/{hanchan._id}", headers=_auth(token))
    assert resp.status_code == 200

    # 統合元のグループではもう会話されないため、統合先で知らせる
    assert group_service.take_pending_web_edits(source_group_id) == 0
    assert group_service.take_pending_web_edits(destination_group_id) == 1


def test_delete_hanchan_marks_deleted_and_recalculates_sum(jwt_authenticated_client, mocker):
    mock_push = mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_delete_hanchan_ok_0001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchan = _make_match_with_hanchan(line_group_id)

    resp = client.delete(f"/api/v1/hanchans/{hanchan._id}", headers=_auth(token))
    assert resp.status_code == 200

    updated_hanchan = hanchan_repository.find({"_id": hanchan._id})
    assert updated_hanchan == []  # is_deleted な半荘はデフォルトの find で除外される

    remaining_user_hanchans = user_hanchan_repository.find({"hanchan_id": hanchan._id})
    assert remaining_user_hanchans == []

    updated_match = match_repository.find({"_id": match._id})[0]
    assert updated_match.sum_scores == {}

    # グループには push せず、次の返信で知らせる
    mock_push.assert_not_called()
    assert group_service.take_pending_web_edits(line_group_id) == 1
    assert audit_logs_collection.count_documents({"action": "delete_hanchan"}) == 1


# ─── PUT /api/v1/hanchans/<id>/scores ──────────────────────────

def test_update_scores_without_token_returns_401(client):
    resp = client.put("/api/v1/hanchans/000000000000000000000000/scores", json={})
    assert resp.status_code == 401


def test_update_scores_returns_400_when_total_is_invalid(jwt_authenticated_client, mocker):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_scores_bad_total_01"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    _match, hanchan = _make_match_with_hanchan(line_group_id)

    bad_scores = {"U1": 40000, "U2": 30000, "U3": 20000, "U4": 5000}  # 合計95000
    resp = client.put(
        f"/api/v1/hanchans/{hanchan._id}/scores",
        json={"raw_scores": bad_scores},
        headers=_auth(token),
    )
    assert resp.status_code == 400


def test_update_scores_returns_400_when_tied(jwt_authenticated_client, mocker):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_scores_tied_0001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    _match, hanchan = _make_match_with_hanchan(line_group_id)

    tied_scores = {"U1": 25000, "U2": 25000, "U3": 25000, "U4": 25000}
    resp = client.put(
        f"/api/v1/hanchans/{hanchan._id}/scores",
        json={"raw_scores": tied_scores},
        headers=_auth(token),
    )
    assert resp.status_code == 400


def test_update_scores_updates_hanchan_and_match_sum(jwt_authenticated_client, mocker):
    mock_push = mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_scores_ok_00001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchan = _make_match_with_hanchan(line_group_id)

    new_scores = {"U1": 50000, "U2": 30000, "U3": 15000, "U4": 5000}
    resp = client.put(
        f"/api/v1/hanchans/{hanchan._id}/scores",
        json={"raw_scores": new_scores},
        headers=_auth(token),
    )
    assert resp.status_code == 200

    updated_hanchan = hanchan_repository.find({"_id": hanchan._id})[0]
    assert updated_hanchan.raw_scores == new_scores

    updated_match = match_repository.find({"_id": match._id})[0]
    assert updated_match.sum_scores == updated_hanchan.converted_scores

    # グループには push せず、次の返信で知らせる
    mock_push.assert_not_called()
    assert group_service.take_pending_web_edits(line_group_id) == 1
    assert audit_logs_collection.count_documents({"action": "update_hanchan_scores"}) == 1


def test_update_scores_uses_match_settings_snapshot_over_group_settings(
    jwt_authenticated_client, mocker,
):
    """半荘編集はMatch自身が持つsettingsスナップショット(num_of_players等)を
    使い、グループの現在の設定は使わないことを確認する(FEZ-66 Phase Dと
    同じ方針)。3人麻雀だった当時の対戦を、グループが後から4人麻雀に
    変更された後でも正しく編集できる必要がある。
    """
    mock_push = mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_scores_snapshot_0001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    # グループの「現在の」設定は4人麻雀
    group_repository.update_settings(
        line_group_id, EmbeddedGroupSettings(num_of_players=4),
    )
    # 対戦自身は3人麻雀だった時点のスナップショットを持つ
    match = match_repository.create(
        Match(
            line_group_id=line_group_id,
            settings=EmbeddedGroupSettings(num_of_players=3),
        ),
    )
    hanchan = hanchan_repository.create(
        Hanchan(
            line_group_id=line_group_id,
            match_id=match._id,
            raw_scores={"U1": 40000, "U2": 35000, "U3": 30000},
            converted_scores={"U1": 1, "U2": 0, "U3": -1},
        ),
    )

    new_scores = {"U1": 45000, "U2": 35000, "U3": 25000}
    resp = client.put(
        f"/api/v1/hanchans/{hanchan._id}/scores",
        json={"raw_scores": new_scores},
        headers=_auth(token),
    )
    assert resp.status_code == 200

    updated_hanchan = hanchan_repository.find({"_id": hanchan._id})[0]
    assert updated_hanchan.raw_scores == new_scores
    assert len(updated_hanchan.converted_scores) == 3
    # グループには push せず、次の返信で知らせる
    mock_push.assert_not_called()
    assert group_service.take_pending_web_edits(line_group_id) == 1


def test_update_scores_accepts_three_player_group(jwt_authenticated_client, mocker):
    """num_of_players=3のグループでは、3人分の素点(合計105000)で更新できること"""
    mock_push = mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_scores_3p_00001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    group_repository.update_settings(
        line_group_id, EmbeddedGroupSettings(num_of_players=3),
    )
    match, hanchan = _make_match_with_hanchan(
        line_group_id,
        raw_scores={"U1": 40000, "U2": 35000, "U3": 30000},
    )

    new_scores = {"U1": 45000, "U2": 35000, "U3": 25000}
    resp = client.put(
        f"/api/v1/hanchans/{hanchan._id}/scores",
        json={"raw_scores": new_scores},
        headers=_auth(token),
    )
    assert resp.status_code == 200

    updated_hanchan = hanchan_repository.find({"_id": hanchan._id})[0]
    assert updated_hanchan.raw_scores == new_scores
    assert len(updated_hanchan.converted_scores) == 3

    updated_match = match_repository.find({"_id": match._id})[0]
    assert updated_match.sum_scores == updated_hanchan.converted_scores
    # グループには push せず、次の返信で知らせる
    mock_push.assert_not_called()
    assert group_service.take_pending_web_edits(line_group_id) == 1


# ─── DELETE /api/v1/matches/<id> ───────────────────────────────

def test_delete_match_returns_404_for_invalid_id(jwt_authenticated_client):
    client, token, _web_user, _line_user = jwt_authenticated_client
    resp = client.delete("/api/v1/matches/not-an-object-id", headers=_auth(token))
    assert resp.status_code == 404


def test_delete_match_allows_destination_group_member_after_merge(
    jwt_authenticated_client, mocker,
):
    """グループ統合(merged_into)後、統合先グループのメンバーは統合元グループ由来の
    対戦も削除できることを確認する(FEZ-58、Codex review指摘)
    """
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    source_group_id = "G_edits_merge_src_match_00001"
    destination_group_id = "G_edits_merge_dst_match_00001"
    group_repository.create(Group(line_group_id=source_group_id))
    group_repository.create(
        Group(line_group_id=destination_group_id, merged_into=None),
    )
    group_repository.update(
        {"line_group_id": source_group_id},
        {"merged_into": destination_group_id},
    )
    # line_userは統合先グループにのみ所属(統合元へのメンバーシップは引き継がれない)
    user_group_repository.create(
        UserGroup(line_user_id=line_user.line_user_id, line_group_id=destination_group_id),
    )
    match, hanchan = _make_match_with_hanchan(source_group_id)

    resp = client.delete(f"/api/v1/matches/{match._id}", headers=_auth(token))
    assert resp.status_code == 200

    assert match_repository.find({"_id": match._id}) == []
    assert hanchan_repository.find({"_id": hanchan._id}) == []


def test_delete_match_marks_match_and_hanchans_deleted(jwt_authenticated_client, mocker):
    mock_push = mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_delete_match_ok_000001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchan = _make_match_with_hanchan(line_group_id)

    resp = client.delete(f"/api/v1/matches/{match._id}", headers=_auth(token))
    assert resp.status_code == 200

    assert match_repository.find({"_id": match._id}) == []
    assert hanchan_repository.find({"_id": hanchan._id}) == []

    # グループには push せず、次の返信で知らせる
    mock_push.assert_not_called()
    assert group_service.take_pending_web_edits(line_group_id) == 1
    assert audit_logs_collection.count_documents({"action": "delete_match"}) == 1


# ─── PUT /api/v1/matches/<id>/chips ────────────────────────────

def test_update_chips_returns_403_when_not_member(jwt_authenticated_client, mocker):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, _line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_chips_403_00001"
    match = match_repository.create(Match(line_group_id=line_group_id))
    # メンバー登録はしない

    resp = client.put(
        f"/api/v1/matches/{match._id}/chips",
        json={"chip_scores": {"U1": 5}},
        headers=_auth(token),
    )
    assert resp.status_code == 403


def test_update_chips_updates_match(jwt_authenticated_client, mocker):
    mock_push = mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_chips_ok_000001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, _hanchan = _make_match_with_hanchan(line_group_id)

    new_chips = {"U1": 5, "U2": -5}
    resp = client.put(
        f"/api/v1/matches/{match._id}/chips",
        json={"chip_scores": new_chips},
        headers=_auth(token),
    )
    assert resp.status_code == 200

    updated_match = match_repository.find({"_id": match._id})[0]
    assert updated_match.chip_scores == new_chips

    # グループには push せず、次の返信で知らせる
    mock_push.assert_not_called()
    assert group_service.take_pending_web_edits(line_group_id) == 1
    assert audit_logs_collection.count_documents({"action": "update_chips"}) == 1


def test_update_chips_rejects_nonzero_total(jwt_authenticated_client, mocker):
    """LINE のチップ入力と同じく、合計が0でないチップは保存しない"""
    mock_push = mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_update_chips_nonzero_01"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match = match_repository.create(
        Match(line_group_id=line_group_id, chip_scores={"U1": 1, "U2": -1}),
    )

    resp = client.put(
        f"/api/v1/matches/{match._id}/chips",
        json={"chip_scores": {"U1": 5, "U2": -3}},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert match_repository.find({"_id": match._id})[0].chip_scores == {"U1": 1, "U2": -1}
    mock_push.assert_not_called()
    assert group_service.take_pending_web_edits(line_group_id) == 0


# ─── 精算済み対戦の金額の再計算 ────────────────────────────────

# 五捨六入・返し30000・順位点20/10/-10/-20 での VALID_SCORES の得点
VALID_CONVERTED = {"U1": 50, "U2": 10, "U3": -20, "U4": -40}


def _make_settled_match(line_group_id, status=MatchStatus.settled.value, chip_rate=1):
    match = match_repository.create(
        Match(
            line_group_id=line_group_id,
            status=status,
            settings=EmbeddedGroupSettings(rate=3, chip_rate=chip_rate),
            chip_scores={"U1": 2, "U4": -2},
            sum_scores={"U1": 1},
            sum_prices={"U1": 30} if status == MatchStatus.settled.value else {},
            sum_prices_with_chip={"U1": 30} if status == MatchStatus.settled.value else {},
        ),
    )
    hanchans = [
        hanchan_repository.create(
            Hanchan(
                line_group_id=line_group_id,
                match_id=match._id,
                raw_scores=dict(VALID_SCORES),
                converted_scores=dict(VALID_CONVERTED),
            ),
        )
        for _ in range(2)
    ]
    return match, hanchans


def _assert_prices(match_id, chips):
    match = match_repository.find({"_id": match_id})[0]
    assert match.sum_scores
    assert match.sum_prices == {u: s * 30 for u, s in match.sum_scores.items()}
    assert match.sum_prices_with_chip == {
        u: (s + chips.get(u, 0)) * 30 for u, s in match.sum_scores.items()
    }
    assert match.status == MatchStatus.settled.value
    return match


def test_update_scores_recalculates_settled_prices(jwt_authenticated_client, mocker):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_settled_scores_000001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchans = _make_settled_match(line_group_id)

    resp = client.put(
        f"/api/v1/hanchans/{hanchans[0]._id}/scores",
        json={"raw_scores": {"U1": 10000, "U2": 30000, "U3": 20000, "U4": 40000}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    updated = _assert_prices(match._id, {"U1": 2, "U4": -2})
    assert updated.sum_scores == {"U1": 10, "U2": 20, "U3": -40, "U4": 10}


def test_delete_hanchan_recalculates_settled_prices(jwt_authenticated_client, mocker):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_settled_delete_000001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchans = _make_settled_match(line_group_id)

    resp = client.delete(f"/api/v1/hanchans/{hanchans[0]._id}", headers=_auth(token))
    assert resp.status_code == 200
    updated = _assert_prices(match._id, {"U1": 2, "U4": -2})
    assert updated.sum_scores == VALID_CONVERTED


def test_update_chips_recalculates_settled_prices(jwt_authenticated_client, mocker):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_settled_chips_0000001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, _hanchans = _make_settled_match(line_group_id)
    match_repository.update({"_id": match._id}, {"sum_scores": dict(VALID_CONVERTED)})

    new_chips = {"U1": -4, "U4": 4}
    resp = client.put(
        f"/api/v1/matches/{match._id}/chips",
        json={"chip_scores": new_chips},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    _assert_prices(match._id, new_chips)


def test_update_scores_does_not_set_prices_on_open_match(jwt_authenticated_client, mocker):
    """未精算の対戦に金額を入れると精算済みとして扱われうるため、空のままにする"""
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_open_scores_00000001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchans = _make_settled_match(line_group_id, status=MatchStatus.open.value)

    resp = client.put(
        f"/api/v1/hanchans/{hanchans[0]._id}/scores",
        json={"raw_scores": VALID_SCORES},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    updated = match_repository.find({"_id": match._id})[0]
    assert updated.sum_prices == {}
    assert updated.sum_prices_with_chip == {}


# ─── 素点の修正の境目と、保存される内容 ──────────────────────────

def _put_scores(jwt_authenticated_client, body, line_group_id="G_edits_scores_0000001"):
    client, token, _web_user, line_user = jwt_authenticated_client
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchan = _make_match_with_hanchan(line_group_id)
    resp = client.put(f"/api/v1/hanchans/{hanchan._id}/scores", json=body, headers=_auth(token))
    return resp, match_repository.find({"_id": match._id})[0], hanchan_repository.find({"_id": hanchan._id})[0]


@pytest.mark.parametrize(("scores", "error"), [
    ({}, "4人分の素点が必要です"),
    ({"U1": 50000, "U2": 30000, "U3": 20000}, "4人分の素点が必要です"),
    ({**VALID_SCORES, "U5": 0}, "4人分の素点が必要です"),
    ({**VALID_SCORES, "U4": 9999}, "素点の合計が不正です: 99999"),
    ({**VALID_SCORES, "U4": 10100}, "素点の合計が不正です: 100100"),
    ({"U1": 35000, "U2": 35000, "U3": 20000, "U4": 10000}, "同点は許可されていません"),
    ({**VALID_SCORES, "U4": "abc"}, "素点は整数で指定してください"),
    ({**VALID_SCORES, "U4": None}, "素点は整数で指定してください"),
    ({**VALID_SCORES, "U4": 10000.9}, "素点は整数で指定してください"),
    ({**VALID_SCORES, "U4": True}, "素点は整数で指定してください"),
    ([40000, 30000, 20000, 10000], "素点は整数で指定してください"),
    (None, "素点は整数で指定してください"),
    ({**VALID_SCORES, "U3": 10**30, "U4": 10000 - 10**30}, "素点の値が大きすぎます"),
    ({"U1": 40000, "U2": 30000, "U3": 20000, "U9": 10000}, "この半荘の参加者の素点を指定してください"),
    ({"U1": 40000, "U2": 30000, "U3": 20000, "U4.x": 10000}, "この半荘の参加者の素点を指定してください"),
    ({"U1": 40000, "U2": 30000, "U3": 20000, "": 10000}, "この半荘の参加者の素点を指定してください"),
])
def test_update_scores_tells_the_reason_and_saves_nothing(jwt_authenticated_client, scores, error):
    resp, match, hanchan = _put_scores(jwt_authenticated_client, {"raw_scores": scores})
    assert (resp.status_code, resp.get_json()) == (400, {"error": error})
    assert (hanchan.raw_scores, hanchan.converted_scores, match.sum_scores) == (VALID_SCORES, OLD_CONVERTED, {})
    assert audit_logs_collection.count_documents({}) == 0


@pytest.mark.parametrize("body", [[], [1], "x", 1, None, {}])
@pytest.mark.parametrize(("path", "error"), [
    ("/hanchans/{hanchan}/scores", "素点は整数で指定してください"),
    ("/matches/{match}/chips", "チップ数は整数で指定してください"),
])
def test_edit_rejects_body_without_values(jwt_authenticated_client, path, error, body):
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_bad_body_00000001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchan = _make_match_with_hanchan(line_group_id)
    match_repository.update({"_id": match._id}, {"chip_scores": {"U1": 1, "U2": -1}})

    url = "/api/v1" + path.format(hanchan=hanchan._id, match=match._id)
    resp = client.put(url, json=body, headers=_auth(token))

    assert (resp.status_code, resp.get_json()) == (400, {"error": error})
    assert hanchan_repository.find({"_id": hanchan._id})[0].raw_scores == VALID_SCORES
    assert match_repository.find({"_id": match._id})[0].chip_scores == {"U1": 1, "U2": -1}


def test_update_scores_rejects_unconfirmed_hanchan(jwt_authenticated_client):
    """入力中の半荘に得点を付けると、LINE で入力中のまま累計に入ってしまう。"""
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_unconfirmed_00001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchan = _make_match_with_hanchan(line_group_id, confirmed=False)

    resp = client.put(
        f"/api/v1/hanchans/{hanchan._id}/scores",
        json={"raw_scores": {**VALID_SCORES, "U1": 45000, "U4": 5000}},
        headers=_auth(token),
    )

    assert (resp.status_code, resp.get_json()) == (400, {"error": "確定前の半荘は修正できません"})
    saved = hanchan_repository.find({"_id": hanchan._id})[0]
    assert (saved.raw_scores, saved.converted_scores) == (VALID_SCORES, {})
    assert match_repository.find({"_id": match._id})[0].sum_scores == {}
    assert audit_logs_collection.count_documents({}) == 0


def _put_chips(jwt_authenticated_client, chips, **match_fields):
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_chips_people_0001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, _hanchan = _make_match_with_hanchan(line_group_id)
    if match_fields:
        match_repository.update({"_id": match._id}, match_fields)
    resp = client.put(
        f"/api/v1/matches/{match._id}/chips", json={"chip_scores": chips}, headers=_auth(token),
    )
    return resp, match_repository.find({"_id": match._id})[0]


@pytest.mark.parametrize(("chips", "error"), [
    ({"U1": 1, "U9": -1}, "この対戦の参加者のチップを指定してください"),
    ({"U1": 1, "U2.x": -1}, "この対戦の参加者のチップを指定してください"),
    ({"U1": 1, "": -1}, "この対戦の参加者のチップを指定してください"),
    ([1, -1], "チップ数は整数で指定してください"),
    (None, "チップ数は整数で指定してください"),
    ({"U1": 1.5, "U2": -1.5}, "チップ数は整数で指定してください"),
    ({"U1": 10**30, "U2": -(10**30)}, "チップ数の値が大きすぎます"),
])
def test_update_chips_tells_the_reason_and_saves_nothing(jwt_authenticated_client, chips, error):
    resp, match = _put_chips(jwt_authenticated_client, chips)
    assert (resp.status_code, resp.get_json()) == (400, {"error": error})
    assert match.chip_scores == {}
    assert audit_logs_collection.count_documents({}) == 0


@pytest.mark.parametrize("match_fields", [
    {"chip_scores": {"U5": 3, "U1": -3}},  # 半荘を削除され、チップだけ残った人
    {"sum_scores": {"U5": 0}},  # 半荘の記録がなく、累計だけ残る人
])
def test_update_chips_accepts_player_without_hanchan(jwt_authenticated_client, match_fields):
    resp, match = _put_chips(jwt_authenticated_client, {"U5": 4, "U1": -4}, **match_fields)
    assert resp.status_code == 200
    assert match.chip_scores == {"U5": 4, "U1": -4}


@pytest.mark.parametrize("last", [10000, 10099])
def test_update_scores_total_may_exceed_by_99(jwt_authenticated_client, last):
    resp, match, hanchan = _put_scores(
        jwt_authenticated_client, {"raw_scores": {**VALID_SCORES, "U4": last}},
    )
    assert resp.status_code == 200
    assert hanchan.raw_scores["U4"] == last
    assert match.sum_scores == hanchan.converted_scores


def test_update_scores_zero_points_does_not_require_tobashita(jwt_authenticated_client):
    scores = {"U1": 50000, "U2": 30000, "U3": 20000, "U4": 0}
    resp, _match, _hanchan = _put_scores(jwt_authenticated_client, {"raw_scores": scores})
    assert resp.status_code == 200


def test_update_scores_saves_ranks_and_audit_log(jwt_authenticated_client):
    """順位は半荘と旧形式の両方で更新され、変更の前後が操作の記録に残る。"""
    scores = {"U1": 10000, "U2": 40000, "U3": 20000, "U4": 30000}
    _resp, _match, hanchan = _put_scores(jwt_authenticated_client, {"raw_scores": scores})
    ranks = [("U2", 40000, 1), ("U4", 30000, 2), ("U3", 20000, 3), ("U1", 10000, 4)]
    assert [(r.line_user_id, r.point, r.rank) for r in hanchan.results] == ranks
    for line_user_id, _point, rank in ranks:
        (old,) = user_hanchan_repository.find({"line_user_id": line_user_id})
        assert (old.point, old.rank) == (hanchan.converted_scores[line_user_id], rank)
    (log,) = audit_logs_collection.find()
    assert log["target_id"] == str(hanchan._id)
    assert log["before"] == {"raw_scores": VALID_SCORES, "converted_scores": OLD_CONVERTED}
    assert log["after"] == {
        "raw_scores": scores,
        "converted_scores": hanchan.converted_scores,
        "tobashita_player_id": None,
    }


# ─── 飛ばした人の指定 ──────────────────────────────────────────

TOBI_SCORES = {"U1": 60000, "U2": 30000, "U3": 15000, "U4": -5000}


def _put_tobi_scores(jwt_authenticated_client, mocker, line_group_id, **extra):
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    _match, hanchan = _make_match_with_hanchan(line_group_id)
    resp = client.put(
        f"/api/v1/hanchans/{hanchan._id}/scores",
        json={"raw_scores": TOBI_SCORES, **extra},
        headers=_auth(token),
    )
    return resp, hanchan_repository.find({"_id": hanchan._id})[0]


def test_update_scores_requires_tobashita_when_tobi(jwt_authenticated_client, mocker):
    resp, hanchan = _put_tobi_scores(jwt_authenticated_client, mocker, "G_edits_tobi_missing_01")
    assert resp.status_code == 400
    assert hanchan.raw_scores == VALID_SCORES


def test_update_scores_rejects_invalid_tobashita(jwt_authenticated_client, mocker):
    for i, invalid in enumerate(["U4", "U_unknown", "", 1, ["U1"]]):
        resp, hanchan = _put_tobi_scores(
            jwt_authenticated_client, mocker, f"G_edits_tobi_invalid_{i}", tobashita_player_id=invalid,
        )
        assert resp.status_code == 400, invalid
        assert hanchan.raw_scores == VALID_SCORES


def test_update_scores_gives_tobi_prize_to_specified_player(jwt_authenticated_client, mocker):
    """最高得点者ではなく、指定した人に飛び賞が付くこと"""
    resp, hanchan = _put_tobi_scores(
        jwt_authenticated_client, mocker, "G_edits_tobi_specified_1", tobashita_player_id="U2",
    )
    assert resp.status_code == 200
    without, with_prize = _tobi_base(), hanchan.converted_scores
    assert with_prize["U1"] == without["U1"]
    assert with_prize["U2"] == without["U2"] + 10
    assert with_prize["U4"] == without["U4"] - 10


def test_update_scores_without_tobi_prize_when_nobody(jwt_authenticated_client, mocker):
    """飛ばした人が null なら「誰も飛ばしていない」。飛び賞は動かない"""
    resp, hanchan = _put_tobi_scores(
        jwt_authenticated_client, mocker, "G_edits_tobi_nobody_0001", tobashita_player_id=None,
    )
    assert resp.status_code == 200
    assert hanchan.converted_scores == _tobi_base()


def _tobi_base():
    s = EmbeddedGroupSettings()
    return calculate_service.run(
        points=TOBI_SCORES,
        ranking_prize=s.ranking_prize,
        tobi_prize=s.tobi_prize,
        rounding_method=s.rounding_method,
        return_points=s.return_points,
    )


# ─── 編集のお知らせの記録の失敗 ─────────────────────────────────────────────

@pytest.mark.parametrize(
    ("method", "path", "body", "action"),
    [
        ("delete", "/hanchans/{hanchan}", None, "delete_hanchan"),
        ("put", "/hanchans/{hanchan}/scores", {"raw_scores": VALID_SCORES}, "update_hanchan_scores"),
        ("delete", "/matches/{match}", None, "delete_match"),
        ("put", "/matches/{match}/chips", {"chip_scores": {"U1": 1, "U2": -1}}, "update_chips"),
    ],
)
def test_edit_succeeds_even_if_notice_is_not_recorded(
    jwt_authenticated_client, mocker, method, path, body, action,
):
    """お知らせを記録できなくても、保存済みの編集は成功として返し、操作の記録も残す。"""
    record = mocker.patch.object(
        group_service, "add_pending_web_edits", side_effect=RuntimeError("db"),
    )
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_notification_fails_0001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match, hanchan = _make_match_with_hanchan(line_group_id)

    url = "/api/v1" + path.format(hanchan=hanchan._id, match=match._id)
    resp = getattr(client, method)(url, json=body, headers=_auth(token))

    assert resp.status_code == 200
    record.assert_called_once()
    assert audit_logs_collection.count_documents({"action": action}) == 1


# ─── 半荘の削除で得点がなくなった参加者のチップ ─────────────────

def test_delete_hanchan_keeps_chips_of_player_without_hanchan(jwt_authenticated_client, mocker):
    """唯一の半荘を削除された人のチップも精算に残り、合計が0のままになる。"""
    mocker.patch.object(line_bot_api, "push_message", return_value=None)
    client, token, _web_user, line_user = jwt_authenticated_client
    line_group_id = "G_edits_chip_only_player_0001"
    _make_group_and_membership(line_group_id, line_user.line_user_id)
    match = match_repository.create(
        Match(
            line_group_id=line_group_id,
            status=MatchStatus.settled.value,
            settings=EmbeddedGroupSettings(rate=1, chip_rate=1),
            chip_scores={"U1": -5, "U2": 0, "U5": 5},
        ),
    )
    hanchans = [
        hanchan_repository.create(
            Hanchan(
                line_group_id=line_group_id,
                match_id=match._id,
                raw_scores=VALID_SCORES,
                converted_scores={"U1": 40, "U2": 10, "U3": -20, last: -30},
            ),
        )
        for last in ("U4", "U5")
    ]

    resp = client.delete(f"/api/v1/hanchans/{hanchans[1]._id}", headers=_auth(token))

    assert resp.status_code == 200
    updated = match_repository.find({"_id": match._id})[0]
    assert updated.sum_prices == {"U1": 400, "U2": 100, "U3": -200, "U4": -300, "U5": 0}
    assert updated.sum_prices_with_chip == {"U1": 350, "U2": 100, "U3": -200, "U4": -300, "U5": 50}
    result = message_service.create_show_match_result(updated)
    assert "友達未登録: 50pt (0 / チップ+5枚)" in result


def test_calculate_prices_ignores_chips_when_disabled():
    prices, with_chip = calculate_service.calculate_prices({"U1": 10}, {"U2": 5}, rate=1, chip_rate=0)
    assert prices == with_chip == {"U1": 100}
