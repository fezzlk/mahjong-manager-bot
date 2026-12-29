"""成績推移で「ユーザを選ぶ」を、LINE と同じボタン操作で通す。"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

from application_service import graph_service, reply_service
from domain_model.entities.match import Match, MatchStatus
from domain_model.entities.user import User
from domain_model.entities.user_group import UserGroup
from domain_model.entities.user_match import UserMatch
from mongo_client import history_sessions_collection, line_users_collection
from repositories import (
    history_session_repository,
    match_repository,
    user_group_repository,
    user_match_repository,
    user_repository,
)


@pytest.fixture
def drawn(mocker):
    """グラフは実際に描き、保存だけ差し替える。描いた人の LINE ID の一覧を返す。"""
    build = mocker.spy(graph_service, "build_history_step_graph")
    mocker.patch.object(graph_service, "save_figure", return_value=("https://example.com/a.png", None))
    return lambda: list(build.call_args.kwargs["histories"])


def _open(line, count, *, players=None, unregistered=0):
    """Count 人のグループで一覧を開く。players 人だけが対戦に出ている。"""
    talk = line.invite("麻雀部")
    ids = [f"U{i:03d}" for i in range(count)]
    players = ids if players is None else ids[:players]
    match = match_repository.create(Match(
        line_group_id=talk.group_id, status=MatchStatus.settled.value,
        sum_scores=dict.fromkeys(players, 10),
    ))
    for i, line_id in enumerate(ids + [f"X{i}" for i in range(unregistered)]):
        user_group_repository.create(UserGroup(line_group_id=talk.group_id, line_user_id=line_id))
        if line_id in ids:
            user = user_repository.create(User(line_user_id=line_id, line_user_name=f"名前{i}"))
            line.names[line_id] = f"名前{i}"
            if line_id in players:
                user_match_repository.create(UserMatch(user_id=user._id, match_id=match._id))
    talk.say(ids[0], "_history")
    talk.tap(ids[0], "ユーザを選ぶ")
    return talk, ids


@pytest.mark.parametrize("count", [1, 2, 11, 12, 13, 40, 41, 100])
def test_every_member_is_on_the_list(line, count):
    talk, _ = _open(line, count)
    assert talk.labels == [f"名前{i}" for i in range(count)] + ["選び直す", "表示する"]
    for message in talk.last:
        (bubble,) = message["contents"]["contents"]  # 横にスクロールさせない
        assert len(json.dumps(bubble)) < 30_000


def test_size_limit_holds_with_long_names():
    members = [User(line_user_id=f"U{i:032d}", line_user_name="漢" * 20) for i in range(40)]
    reply_service.add_history_user_list(members)
    (message,) = reply_service.buttons
    assert len(json.dumps(message.to_dict()["contents"]["contents"][0])) < 30_000


def test_pick_several_without_resending_the_list(line, drawn):
    talk, ids = _open(line, 13)
    panel = {label: talk.button(label) for label in talk.labels}
    for i in (12, 0, 5):
        assert panel[f"名前{i}"].display_text == f"＋名前{i}"
        talk.press(ids[0], panel[f"名前{i}"])
        assert talk.last == []

    assert "名前12、名前0、名前5（3人）" in talk.press(ids[0], panel["表示する"])
    talk.tap(ids[0], "全期間")
    assert drawn() == [ids[12], ids[0], ids[5]]
    assert len(talk.images) == 1


def test_same_name_pressed_twice_is_counted_once(line):
    talk, ids = _open(line, 3)
    button = talk.button("名前1")
    talk.press(ids[0], button)
    talk.press(ids[0], button)
    assert "名前1（1人）" in talk.tap(ids[0], "表示する")


def test_many_members_with_long_names_fit_in_one_reply(line, drawn):
    # 返信の文字数の上限は LineServer が検査する
    talk, ids = _open(line, 200, players=1)
    line_users_collection.update_many({}, {"$set": {"line_user_name": "漢" * 20}})
    for line_id in ids:
        history_session_repository.add_selected_user(talk.group_id, line_id)
    assert "ほか180人（200人）" in talk.press(ids[0], talk.button("表示する"))
    assert "ほか179人" in talk.tap(ids[0], "全期間")
    assert drawn() == ids[:1]


def test_start_over(line, drawn):
    talk, ids = _open(line, 3)
    talk.tap(ids[0], "名前1")
    assert "選択を取り消しました" in talk.tap(ids[0], "選び直す")
    talk.tap(ids[0], "名前2")
    talk.tap(ids[0], "表示する")
    talk.tap(ids[0], "全期間")
    assert drawn() == [ids[2]]


def test_nobody_selected(line):
    talk, ids = _open(line, 3)
    assert talk.tap(ids[0], "表示する") == "一覧の名前を押してから、「表示する」を押してください。"
    talk.tap(ids[0], "名前1")
    assert "期間を選んでください。" in talk.tap(ids[0], "表示する")


def test_member_without_matches_is_named(line, drawn):
    talk, ids = _open(line, 3, players=2)
    for i in range(3):
        talk.tap(ids[0], f"名前{i}")
    talk.tap(ids[0], "表示する")
    assert "グラフに出していません: 名前2" in talk.tap(ids[0], "全期間")
    assert drawn() == ids[:2]


def test_whole_group_with_members_without_matches(line, drawn):
    talk, ids = _open(line, 13, players=4)
    talk.say(ids[0], "_history")
    talk.tap(ids[0], "グループ全員")
    talk.tap(ids[0], "全期間")
    assert drawn() == ids[:4]
    assert len(talk.images) == 1


def test_unregistered_participants_are_mentioned(line):
    talk, _ = _open(line, 2, unregistered=1)
    assert talk.text == "友達登録されていないユーザは表示されません。"


def test_group_without_participants(line):
    talk, _ = _open(line, 1)
    user_group_repository.delete({"line_group_id": talk.group_id})
    talk.say("U000", "_history")
    assert talk.tap("U000", "ユーザを選ぶ") == "対局履歴がありません。"


@pytest.mark.parametrize("label", ["名前1", "選び直す", "表示する"])
def test_expired_selection(line, label):
    talk, ids = _open(line, 3)
    history_sessions_collection.update_many(
        {}, {"$set": {"expires_at": datetime.now() - timedelta(seconds=1)}},
    )
    assert "タイムアウトしました" in talk.tap(ids[0], label)


def test_pressing_a_name_extends_the_time_limit(line):
    talk, ids = _open(line, 3)
    soon = datetime.now() + timedelta(seconds=30)
    history_sessions_collection.update_many({}, {"$set": {"expires_at": soon}})
    talk.tap(ids[0], "名前1")
    session = history_session_repository.find_active_by_group_id(talk.group_id)
    assert session.expires_at > datetime.now() + timedelta(minutes=4)


def test_names_pressed_at_the_same_time_are_all_kept(line):
    talk, ids = _open(line, 8)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(
            lambda i: history_session_repository.add_selected_user(talk.group_id, i), ids,
        ))
    session = history_session_repository.find_active_by_group_id(talk.group_id)
    assert set(session.selected_line_ids) == set(ids)
