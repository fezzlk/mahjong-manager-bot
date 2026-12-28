"""実際のLINEボタン・DB・認証APIを通したフリー記録の検証。"""
from copy import deepcopy
from datetime import datetime, timedelta

import pytest
from bson import ObjectId
from flask_jwt_extended import create_access_token

import server
from domain_model.entities.hanchan import Hanchan
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_hanchan import UserHanchan, UserHanchanResult
from domain_model.entities.web_user import WebUser
from domain_model.free_play import DEFAULT_RULE, calculate_record
from domain_service.personal_stats_service import personal_results
from repositories import (
    hanchan_repository,
    user_group_repository,
    user_hanchan_repository,
    web_user_repository,
)
from repositories.free_play_repository import free_play_repository as repo
from repositories.free_play_repository import utcnow


def rule(name="標準"):
    return {"name": name, **deepcopy(DEFAULT_RULE)}


def create_rule(talk, owner, name="標準", starting=25000, returning=30000):
    talk.tap(owner, "ルールを作成")
    for value in [name, str(starting), str(returning), "20 10 -10 -20"]:
        talk.say(owner, value)
    talk.tap(owner, "五捨六入")
    talk.say(owner, "0")
    talk.tap(owner, "ルールを保存")


def enter(talk, owner, scores=(40000, 30000, 20000, 10000)):
    talk.tap(owner, "戦績を登録")
    talk.tap(owner, "標準")
    for score in scores:
        text = talk.say(owner, str(score))
    return text


@pytest.fixture
def player(line):
    owner = line.follow("本人")
    talk = line.direct(owner)
    # 友だち追加時に出る入口から開始できる。
    talk.say(owner, "こんにちは")
    talk.tap(owner, "フリー記録")
    return owner, talk


def test_line_full_flow_snapshot_stats_and_idempotent_confirmation(player):
    owner, talk = player
    create_rule(talk, owner)
    assert "自分" in talk.tap(owner, "戦績を登録") or "ルール" in "\n".join(m.get("text", "") for m in talk.last)
    talk.tap(owner, "標準")
    for score in [40000, 30000, 20000]:
        talk.say(owner, str(score))
    assert repo.list_records(owner) == []
    talk.say(owner, "10000")
    assert "任意" in "\n".join(m.get("text", "") for m in talk.last)
    talk.say(owner, "駅前")
    confirm = talk.button("登録する")
    assert "1位 / +50pt" in "\n".join(m.get("text", "") for m in talk.last)
    assert "登録しました" in talk.press(owner, confirm)
    talk.press(owner, confirm)
    records = repo.list_records(owner)
    assert len(records) == 1
    assert records[0]["scores"] == [40000, 30000, 20000, 10000]
    assert records[0]["shop"] == "駅前"
    saved_rule = repo.list_rules(owner)[0]
    repo.rules.update_one({"_id": saved_rule["_id"]}, {"$set": {"ranking_prize": [30, 10, -10, -30]}})
    assert repo.list_records(owner)[0]["rule"]["ranking_prize"] == [20, 10, -10, -20]
    talk.say(owner, "戻る")
    assert "1半荘" in talk.tap(owner, "個人成績")
    assert "対局履歴がありません" in talk.tap(owner, "セットのみ")
    assert "累計 +50pt" in talk.tap(owner, "フリーのみ")
    assert "累計 +50pt" in talk.tap(owner, "全体")
    # フリーではグループの対戦を一切作らない。
    assert hanchan_repository.find() == []


def test_rule_multiple_saved_and_large_starting_points(player):
    owner, talk = player
    create_rule(talk, owner)
    create_rule(talk, owner, name="高開始点", starting=35000, returning=40000)
    assert len(repo.list_rules(owner)) == 2
    talk.tap(owner, "戦績を登録")
    assert "標準" in talk.labels
    assert "高開始点" in talk.labels


def test_missing_scores_wrong_total_cancel_and_stale_buttons(player):
    owner, talk = player
    create_rule(talk, owner)
    talk.tap(owner, "戦績を登録")
    choice = talk.button("標準")
    talk.press(owner, choice)
    talk.say(owner, "40000")
    assert "入力が進んで" in talk.press(owner, choice)
    assert repo.active(owner)["scores"] == [40000]
    talk.say(owner, "30000")
    talk.say(owner, "20000")
    assert "合計" in talk.say(owner, "9999")
    assert repo.list_records(owner) == []
    assert repo.active(owner)["scores"] == []
    talk.tap(owner, "中断する")
    assert repo.active(owner) is None


def test_ties_keep_real_points_and_ask_for_order(player):
    owner, talk = player
    create_rule(talk, owner)
    enter(talk, owner, [30000, 30000, 20000, 20000])
    talk.tap(owner, "メモなし")
    assert "同点" in "\n".join(m.get("text", "") for m in talk.last)
    talk.tap(owner, "上家")
    talk.tap(owner, "下家")
    assert "2位" in "\n".join(m.get("text", "") for m in talk.last)
    talk.tap(owner, "登録する")
    record = repo.list_records(owner)[0]
    assert record["scores"] == [30000, 30000, 20000, 20000]
    assert record["rank"] == 2


def test_delete_flow_requires_confirmation_and_updates_own_stats(player):
    owner, talk = player
    create_rule(talk, owner)
    enter(talk, owner)
    talk.tap(owner, "メモなし")
    talk.tap(owner, "登録する")
    talk.tap(owner, "フリー履歴")
    talk.tap(owner, "1. 取り消す")
    assert len(repo.list_records(owner)) == 1
    delete = talk.button("取り消す")
    talk.press(owner, delete)
    talk.press(owner, delete)
    assert repo.list_records(owner) == []
    assert personal_results(owner) == []


def test_other_person_cannot_select_rule_or_cancel_record(player, line):
    owner, talk = player
    create_rule(talk, owner)
    enter(talk, owner)
    talk.tap(owner, "メモなし")
    confirm = talk.button("登録する")
    other = line.follow("別人")
    other_talk = line.direct(other)
    assert "期限切れ" in other_talk.press(other, confirm)
    assert repo.list_records(owner) == []
    talk.press(owner, confirm)
    record = repo.list_records(owner)[0]
    assert not repo.delete_record(other, str(record["_id"]))
    assert repo.get_rule(other, str(repo.list_rules(owner)[0]["_id"])) is None


def test_expired_session_cannot_save(player):
    owner, talk = player
    create_rule(talk, owner)
    enter(talk, owner)
    talk.tap(owner, "メモなし")
    confirm = talk.button("登録する")
    repo.sessions.update_one({"_id": owner}, {"$set": {"expires_at": utcnow() - timedelta(seconds=1)}})
    assert "期限切れ" in talk.press(owner, confirm)
    assert not repo.list_records(owner)


@pytest.mark.parametrize("scores", [[40000, 30000, 20000], [40000, 30000, 20000, 9999], [40000, 30000, True, 29999]])
def test_score_validation_does_not_fill_missing_points(scores):
    with pytest.raises(ValueError):
        calculate_record(rule(), scores)


def test_rounding_tobi_and_zero_are_not_missing():
    result = calculate_record(rule(), [40000, 30000, 30000, 0], tie_order=[1])
    assert result["rank"] == 1
    assert sum(result["converted_scores"]) == 0
    tobi_rule = {**rule(), "tobi_prize": 10}
    with pytest.raises(ValueError, match="受取人"):
        calculate_record(tobi_rule, [50000, 30000, 21000, -1000])
    result = calculate_record(tobi_rule, [50000, 30000, 21000, -1000], tobi_receiver=0)
    assert result["point"] == 70
    assert sum(result["converted_scores"]) == 0


def web_auth(owner):
    user = web_user_repository.create(WebUser(user_code=owner, name=owner, linked_line_user_id=owner))
    with server.app.app_context():
        token = create_access_token(identity=str(user._id))
    return user, {"Authorization": f"Bearer {token}"}


def test_mixed_stats_include_legacy_once_and_do_not_leak_to_group_peer():
    owner, other = "Uowner", "Uother"
    now = datetime(2026, 12, 1)
    h = hanchan_repository.create(Hanchan(line_group_id="Cgroup", match_id=ObjectId(),
        raw_scores={owner: 10000}, converted_scores={owner: -40}, created_at=now))
    user_hanchan_repository.create(UserHanchan(line_user_id=owner, hanchan_id=h._id, point=10000, rank=4))
    embedded = hanchan_repository.create(Hanchan(line_group_id="Cgroup", match_id=ObjectId(),
        raw_scores={owner: 40000}, converted_scores={owner: 50},
        results=[UserHanchanResult(line_user_id=owner, point=40000, rank=1)], created_at=now + timedelta(days=1)))
    user_hanchan_repository.create(UserHanchan(line_user_id=owner, hanchan_id=embedded._id, point=40000, rank=1))
    repo.save_record(owner, str(ObjectId()), {**calculate_record(rule(), [30000, 40000, 20000, 10000]),
                                           "scores": [30000, 40000, 20000, 10000], "rule": rule()})
    assert len(personal_results(owner)) == 3
    assert len(personal_results(owner, "set")) == 2
    assert len(personal_results(owner, "free")) == 1
    assert len(personal_results(owner, from_dt=now, to_dt=now)) == 1
    owner_web, auth = web_auth(owner)
    _, peer_auth = web_auth(other)
    for user_id in [owner, other]:
        user_group_repository.create(UserGroup(line_user_id=user_id, line_group_id="Cgroup"))
    client = server.app.test_client()
    def stats(headers, query="", target="me"):
        response = client.get(f"/api/v1/users/{target}/stats{query}", headers=headers)
        assert response.status_code == 200
        return response.json
    all_stats = stats(auth)
    assert all_stats["total_hanchan"] == 3
    assert all_stats["total_point"] == 20
    assert stats(auth, "?kind=set")["total_point"] == 10
    assert stats(auth, "?kind=free")["total_hanchan"] == 1
    assert stats(peer_auth, target=str(owner_web._id))["total_hanchan"] == 2
    assert client.get(f"/api/v1/users/{owner_web._id}/stats?kind=free", headers=peer_auth).status_code == 403
    assert client.get("/api/v1/users/me/stats?kind=invalid", headers=auth).status_code == 400
    assert len(personal_results(owner, group_ids=["Cgroup"])) == 2


def test_replayed_text_event_does_not_fill_next_seat(player, monkeypatch):
    owner, talk = player
    create_rule(talk, owner)
    talk.tap(owner, "戦績を登録")
    talk.tap(owner, "標準")
    post = talk.server.post
    events = []
    def capture(event):
        events.append(deepcopy(event))
        return post(event)
    monkeypatch.setattr(talk.server, "post", capture)
    talk.say(owner, "40000")
    first = deepcopy(events[-1])
    post(first)
    assert repo.active(owner)["scores"] == [40000]
    assert repo.active(owner)["stage"] == "score_1"
    talk.say(owner, "30000")
    post(first)
    assert repo.active(owner)["scores"] == [40000, 30000]
    assert repo.active(owner)["stage"] == "score_2"


def test_session_competing_updates_preserve_the_first_change():
    draft = repo.start("owner", "score_0", scores=[])
    first = repo.advance("owner", draft, {"stage": "score_1", "scores": [40000]}, "event-1")
    assert first is not None
    assert repo.advance("owner", draft, {"stage": "score_1", "scores": [30000]}, "event-2") is None
    assert repo.active("owner")["scores"] == [40000]


@pytest.mark.parametrize("changes", [
    {"name": ""}, {"starting_points": 0}, {"return_points": 20000},
    {"ranking_prize": [20, 10, -10, -10]}, {"ranking_prize": [True, 0, 0, -1]},
    {"rounding_method": -1}, {"tobi_prize": -1},
])
def test_invalid_rule_does_not_produce_record(changes):
    with pytest.raises(ValueError):
        calculate_record({**rule(), **changes}, [40000, 30000, 20000, 10000])


def test_cannot_apply_another_owners_rule_with_own_valid_session(player, line):
    owner, talk = player
    create_rule(talk, owner)
    other = line.follow("別の利用者")
    other_rule_id = str(ObjectId())
    repo.save_rule(other, other_rule_id, rule("他人専用"))
    talk.tap(owner, "戦績を登録")
    choice = talk.button("標準")
    choice.data = choice.data.rsplit("=", 1)[0] + "=" + other_rule_id
    assert "見つかりません" in talk.press(owner, choice)
    assert repo.active(owner)["stage"] == "choose_rule"


def test_personal_graph_never_overwrites_group_image_url(player, monkeypatch):
    import matplotlib.pyplot as plt

    from application_service import graph_service

    owner, talk = player
    repo.save_record(owner, str(ObjectId()), {**calculate_record(rule(), [40000, 30000, 20000, 10000]),
                                           "scores": [40000, 30000, 20000, 10000], "rule": rule()})
    paths = []
    def save(fig, path):
        paths.append(path)
        plt.close(fig)
        return "https://example.com" + path, None
    monkeypatch.setattr(graph_service, "save_figure", save)
    talk.say(owner, "_rank")
    talk.say(owner, "_rank")
    talk.say(owner, "_rank_detail")
    assert len(paths) == 5
    assert len(set(paths)) == 5
    assert f"/rank_bar_chart/{owner}.png" not in paths
    assert f"/rank_history/{owner}.png" not in paths
    assert f"/rank_histogram/{owner}.png" not in paths


def test_test_groups_are_excluded_from_integrated_stats_but_explicit_group_is_visible():
    from mongo_client import test_groups_collection

    owner = "Uexclude"
    for group_id, score in [("Creal", 50), ("Ctest", -40)]:
        hanchan_repository.create(Hanchan(
            line_group_id=group_id, match_id=ObjectId(), raw_scores={owner: 40000},
            converted_scores={owner: score},
            results=[UserHanchanResult(line_user_id=owner, rank=1, point=40000)],
        ))
    test_groups_collection.insert_one({"line_group_id": "Ctest"})
    repo.save_record(owner, str(ObjectId()), {**calculate_record(rule(), [40000, 30000, 20000, 10000]),
                                           "scores": [40000, 30000, 20000, 10000], "rule": rule()})
    assert len(personal_results(owner)) == 2
    assert sum(r.point for r in personal_results(owner)) == 100
    assert len(personal_results(owner, "set")) == 1
    assert len(personal_results(owner, group_ids=["Ctest"])) == 1
    _, auth = web_auth(owner)
    client = server.app.test_client()
    assert client.get("/api/v1/users/me/stats", headers=auth).json["total_point"] == 100
    assert client.get("/api/v1/users/me/stats?kind=set", headers=auth).json["total_hanchan"] == 1
    assert client.get("/api/v1/users/me/stats?group_id=Ctest", headers=auth).json["total_point"] == -40
