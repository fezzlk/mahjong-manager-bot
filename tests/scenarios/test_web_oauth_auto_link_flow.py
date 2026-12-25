"""シナリオテスト: LINE OAuth初回ログイン → 自動登録 → グループAPI認可

FEZ-59/60対応。旧「メール連携申請→Web承認」フローを廃止し、LINE OAuth
ログイン時点で自動リンクする方式に置き換えたことを検証する。
未登録のLINEユーザーがOAuthログインすると、登録画面や承認ステップなしで
linked_line_user_idがセットされ、そのままグループAPIの認可
(assert_group_member)を通過できることを確認する。
"""

from flask import Flask

from apis.api._auth import assert_group_member
from domain_model.entities.user_group import UserGroup
from repositories import user_group_repository, web_user_repository

LINE_GROUP_ID = "G_scenario_oauth_link_001_abc"

_app = Flask(__name__)


def test_web_oauth_auto_link_flow():
    """OAuth自動リンクフロー。

    1. 未登録のLINEユーザーがログインすると、linked_line_user_id がセットされた
       WebUser が作られる
    2. そのユーザーが対象グループのメンバーとして登録されていれば、
       assert_group_member が None (認可OK) を返す
    """
    line_user_id = "U_scenario_oauth_link_001_abcdefgh"

    web_user = web_user_repository.find_or_create_by_line_user_id(line_user_id, "scenario_test_user")
    assert web_user.linked_line_user_id == line_user_id

    # === グループメンバーとして登録済みならAPI認可を通過する ===
    user_group_repository.create(
        UserGroup(line_user_id=line_user_id, line_group_id=LINE_GROUP_ID),
    )

    with _app.app_context():
        assert assert_group_member(web_user, LINE_GROUP_ID) is None


def test_web_oauth_auto_link_flow_rejects_non_member():
    """登録は完了していても、対象グループのメンバーでなければ403相当を返す。"""
    line_user_id = "U_scenario_oauth_link_002_abcdefgh"

    web_user = web_user_repository.find_or_create_by_line_user_id(line_user_id, "scenario_test_user_2")

    with _app.app_context():
        response = assert_group_member(web_user, LINE_GROUP_ID)
        assert response is not None
        assert response.status_code == 403
