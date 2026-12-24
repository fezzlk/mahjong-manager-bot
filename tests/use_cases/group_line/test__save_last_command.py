"""直前コマンドの保存が、並行する別リクエストの変更を巻き戻さないことのテスト（LINTEST-187）。

本番では複数メンバーのWebhookが別スレッドで並行処理される。「グループの読み込み」と
「last_command の書き込み」の間に別リクエストの _input が割り込む順番を固定して再現する。
"""
import threading
from datetime import datetime

from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.group import Group, GroupMode
from domain_model.entities.user import User, UserMode
from line_models.event import Event
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_repository,
)
from routing_by_text_in_group_line import routing_by_text_in_group_line

LINE_GROUP_ID = "G0123456789abcdefghijklmnopqrstu1"
USER_A = "U0123456789abcdefghijklmnopqrstu1"
USER_B = "U0123456789abcdefghijklmnopqrstu2"


def _send(user_id: str, text: str) -> None:
    # 本番と同じく、リクエストごとに前の状態（コマンドなど）を消す
    request_info_service.delete_req_info()
    request_info_service.set_req_info(
        event=Event(
            type="message",
            source_type="group",
            user_id=user_id,
            group_id=LINE_GROUP_ID,
            message_type="text",
            text=text,
        ),
    )
    routing_by_text_in_group_line()


def _setup() -> None:
    for i, user_id in enumerate((USER_A, USER_B), start=1):
        user_repository.create(
            User(
                line_user_name=f"test_user{i}",
                line_user_id=user_id,
                mode=UserMode.wait.value,
                _id=i,
            ),
        )
    group_repository.create(
        Group(line_group_id=LINE_GROUP_ID, mode=GroupMode.wait.value, _id=1),
    )


def _interrupt_before_saving_command(mocker, command: str, interrupt) -> list:
    """last_command=command が書き込まれる直前に、別スレッドで interrupt を1回だけ実行する。"""
    original_update = group_repository.update
    errors = []
    interrupted = []

    def run():
        try:
            interrupt()
        except Exception as exc:  # スレッド内の失敗をテスト側へ渡す
            errors.append(exc)

    def update(query, new_values):
        if new_values.get("last_command") == command and not interrupted:
            interrupted.append(True)
            thread = threading.Thread(target=run)
            thread.start()
            thread.join()
            assert errors == []
        return original_update(query, new_values)

    mocker.patch.object(group_repository, "update", side_effect=update)
    return interrupted


def test_concurrent_input_is_not_rolled_back(mocker):
    # Purpose: 他の人のコマンドと _input が重なっても入力モードが維持され、続く点数が記録される。
    # Input: Bの _help の処理中(グループ読み込み後・last_command 書き込み前)にAが _input、その後Aが 35000
    # Input rationale: 書き込み対象外の mode / active_match_id まで古い値で書き戻すと、点数が返信なしで消える
    # Expected output: mode=input、入力対象の対戦が維持され、半荘に35000点が入る
    # reply_service: texts (点数の返信が1件)
    # DB ops: group update, match create, hanchan create/update
    _setup()
    interrupted = _interrupt_before_saving_command(
        mocker, "help", lambda: _send(USER_A, "_input"),
    )

    _send(USER_B, "_help")

    assert interrupted == [True]
    group = group_repository.find({"line_group_id": LINE_GROUP_ID})[0]
    matches = match_repository.find()
    assert len(matches) == 1
    assert group.mode == GroupMode.input.value
    assert group.current_input_match_id == matches[0]._id
    assert group.last_command == "help"

    reply_service.reset()
    _send(USER_A, "35000")

    hanchans = hanchan_repository.find()
    assert len(hanchans) == 1
    assert hanchans[0].raw_scores == {USER_A: 35000}
    assert len(reply_service.texts) == 1


def test_only_last_command_fields_are_changed():
    # Purpose: コマンドの保存で last_command / last_command_at 以外の項目が変わらない。
    # Input: 全項目に値が入った入力中のグループで _help
    # Input rationale: 状態を変えないコマンドを使い、保存処理だけの影響を見る
    # Expected output: last_command=help、last_command_at が更新され、他の項目は元のまま
    # reply_service: 対象外
    # DB ops: group update
    _setup()
    group_repository.update(
        {"line_group_id": LINE_GROUP_ID},
        {
            "mode": GroupMode.input.value,
            "active_match_id": 10,
            "sim_match_id": 11,
            "badai_match_id": 12,
            "group_name": "group",
            "last_command": "input",
            "last_command_at": datetime(2020, 1, 1),
        },
    )
    before = group_repository.find({"line_group_id": LINE_GROUP_ID})[0]

    _send(USER_B, "_help")

    after = group_repository.find({"line_group_id": LINE_GROUP_ID})[0]
    assert after.last_command == "help"
    assert after.last_command_at > before.last_command_at
    ignored = {"last_command", "last_command_at", "updated_at"}
    assert {k: v for k, v in vars(after).items() if k not in ignored} == {
        k: v for k, v in vars(before).items() if k not in ignored
    }
