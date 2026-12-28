"""システムテスト: テスト用の印を付けたグループの対戦が、個人成績だけから外れること。"""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask_jwt_extended import create_access_token
from test_line_group_buttons import NAMES, manage, play_and_settle

import server
from domain_model.entities.web_user import WebUser
from domain_service import user_hanchan_service
from mongo_client import test_groups_collection as marks_collection
from repositories import group_repository, web_user_repository

_path = Path(__file__).parents[2] / "scripts" / "mark_test_group.py"
_spec = importlib.util.spec_from_file_location("mark_test_group", _path)
mark_test_group = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mark_test_group)


@pytest.fixture
def rooms(line):
    """同じ4人が、ふだんのグループとテスト用グループで1半荘ずつ打った状態。"""
    users = [line.follow(name) for name in NAMES]
    real, trial = (
        SimpleNamespace(line=line, talk=line.invite(name), users=users)
        for name in ("金曜会", "動作確認")
    )
    play_and_settle(real)  # 東田 +50、南野 +10
    play_and_settle(trial, [10000, 40000, 30000, 20000])  # 東田 -40、南野 +50
    return SimpleNamespace(real=real, trial=trial, users=users, line=line)


def _web_stats(viewer, target="me", group_id=None):
    """Web の個人成績の (半荘数, 合計)。"""
    def web_user(line_user_id):
        found = web_user_repository.find({"linked_line_user_id": line_user_id})
        return found[0] if found else web_user_repository.create(WebUser(
            user_code=line_user_id, name=line_user_id, linked_line_user_id=line_user_id,
        ))

    with server.app.app_context():
        token = create_access_token(identity=str(web_user(viewer)._id))
    target_id = target if target == "me" else web_user(target)._id
    response = server.app.test_client().get(
        f"/api/v1/users/{target_id}/stats" + (f"?group_id={group_id}" if group_id else ""),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.get_json()
    return body["total_hanchan"], body["total_point"]


def _line_total(rooms, user, choice):
    """個人チャットの対戦履歴に出る累計。"""
    talk = rooms.line.direct(user)
    talk.say(user, "_history")
    return talk.tap(user, choice).splitlines()[-1]


def _ranks(user):
    """個人の順位グラフ・順位分布が使う順位。"""
    return [uh.rank for uh in user_hanchan_service.find_all_each_line_user_id([user])]


def test_marked_group_is_excluded_from_personal_stats_only(rooms):
    # Purpose: 印を付けると全員の個人成績から外れ、外すと戻ることを、画面ごとに確認する
    # Input: 同じ4人がふだんのグループとテスト用グループで1半荘ずつ精算した後、印を付け外しする
    # Input rationale: 本番でテストしても、成績が汚れないようにするための機能
    # Expected output: 通算(Web・LINE履歴・順位)からだけ外れ、グループを選べば見られる
    # reply_service: texts, images
    # DB ops: test_groups に1件追加し、削除する
    east, south = rooms.users[:2]
    trial_id = rooms.trial.talk.group_id

    assert _web_stats(east) == (2, 10)
    assert _line_total(rooms, east, "全グループ") == "累計: +10"
    assert _ranks(east) == [1, 4]

    assert mark_test_group.main(["add", trial_id, "--apply"]) == 0

    assert _web_stats(east) == (1, 50)
    assert _web_stats(south) == (1, 10)
    assert _web_stats(east, target=south) == (1, 10)
    assert _line_total(rooms, east, "全グループ") == "累計: +50"
    assert _ranks(east) == [1]
    assert _ranks(south) == [2]

    # テスト用グループを選んだとき・グループの中では、今までどおり見られる
    assert _web_stats(east, group_id=trial_id) == (1, -40)
    assert _web_stats(east, target=south, group_id=trial_id) == (1, 50)
    assert _line_total(rooms, east, "動作確認") == "累計: -40"
    assert "第1回" in "".join(manage(rooms.trial, "対戦履歴"))

    assert mark_test_group.main(["remove", trial_id, "--apply"]) == 0

    assert _web_stats(east) == (2, 10)
    assert _line_total(rooms, east, "全グループ") == "累計: +10"
    assert _ranks(east) == [1, 4]


def test_mark_survives_bot_leaving_the_group(rooms):
    # Purpose: Botが退出しても、テストの点数が個人成績に戻らないことを確認する
    # Input: 印を付けたグループからBotを退出させる
    # Input rationale: 退出時に groups の記録は消えるため、印をそこに持たせると一緒に消える
    # Expected output: グループの記録は消えるが、個人成績からは外れたまま
    # reply_service: なし
    # DB ops: groups から削除
    east = rooms.users[0]
    trial = rooms.trial.talk
    mark_test_group.main(["add", trial.group_id, "--apply"])

    trial.send(None, {"type": "leave"})

    assert group_repository.find({"line_group_id": trial.group_id}) == []
    assert _web_stats(east) == (1, 50)
    assert _ranks(east) == [1]


def test_script_is_dry_run_by_default_and_idempotent(rooms, capsys):
    # Purpose: 管理用スクリプトが、誤操作で書き込まないことを確認する
    # Input: --apply なしの追加、2回続けての追加、存在しないグループの追加
    # Input rationale: 本番DBに対して手で実行する
    # Expected output: --apply なしと存在しないグループでは書き込まない。2回追加しても1件
    # reply_service: なし
    # DB ops: test_groups
    trial_id = rooms.trial.talk.group_id

    assert mark_test_group.main(["add", trial_id]) == 0
    assert marks_collection.count_documents({}) == 0
    assert mark_test_group.main(["add", "C_unknown", "--apply"]) == 1
    assert marks_collection.count_documents({}) == 0

    for _ in range(2):
        assert mark_test_group.main(["add", trial_id, "--apply"]) == 0
    assert group_repository.find_test_line_group_ids() == [trial_id]

    capsys.readouterr()
    assert mark_test_group.main(["list"]) == 0
    assert "動作確認" in capsys.readouterr().out
