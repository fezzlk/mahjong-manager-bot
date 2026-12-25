from datetime import datetime, timedelta

from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.match import Match
from line_models.event import Event
from repositories import (
    match_repository,
)
from use_cases.group_line.reply_matches_use_case import ReplyMatchesUseCase

dummy_matches = [
    Match(
        _id=1,
        line_group_id="G0123456789abcdefghijklmnopqrstu1",
        created_at=datetime(2010, 1, 1, 1, 1, 1),
        sum_prices_with_chip={
            "U0123456789abcdefghijklmnopqrstu1": 1000,
            "U0123456789abcdefghijklmnopqrstu2": 1800,
            "U0123456789abcdefghijklmnopqrstu3": -1800,
            "U0123456789abcdefghijklmnopqrstu4": -400,
            "U0123456789abcdefghijklmnopqrstu5": -300,
            "dummy": -300,
        },
    ),
    Match(
        _id=2,
        line_group_id="G0123456789abcdefghijklmnopqrstu1",
        created_at=datetime(2010, 1, 1, 1, 1, 2),
        sum_scores={
            "U0123456789abcdefghijklmnopqrstu1": 30,
            "U0123456789abcdefghijklmnopqrstu2": 60,
            "U0123456789abcdefghijklmnopqrstu3": -60,
            "U0123456789abcdefghijklmnopqrstu4": -10,
            "U0123456789abcdefghijklmnopqrstu5": -10,
            "dummy": -10,
        },
        sum_prices={
            "U0123456789abcdefghijklmnopqrstu1": 900,
            "U0123456789abcdefghijklmnopqrstu2": 1800,
            "U0123456789abcdefghijklmnopqrstu3": -1800,
            "U0123456789abcdefghijklmnopqrstu4": -300,
            "U0123456789abcdefghijklmnopqrstu5": -300,
            "dummy": -300,
        },
        chip_scores={
            "U0123456789abcdefghijklmnopqrstu1": 10,
            "U0123456789abcdefghijklmnopqrstu4": -10,
        },
        chip_prices={
            "U0123456789abcdefghijklmnopqrstu1": 100,
            "U0123456789abcdefghijklmnopqrstu4": -100,
        },
        sum_prices_with_chip={
            "U0123456789abcdefghijklmnopqrstu1": 1000,
            "U0123456789abcdefghijklmnopqrstu2": 1800,
            "U0123456789abcdefghijklmnopqrstu3": -1800,
            "U0123456789abcdefghijklmnopqrstu4": -400,
            "U0123456789abcdefghijklmnopqrstu5": -300,
            "dummy": -300,
        },
    ),
    Match(
        _id=3,
        line_group_id="G0123456789abcdefghijklmnopqrstu1",
        is_deleted=True,
        created_at=datetime(2010, 1, 1, 1, 1, 3),
    ),
    Match(
        _id=4,
        line_group_id="dummy",
        created_at=datetime(2010, 1, 1, 1, 1, 4),
    ),
]

dummy_event = Event(
    type="message",
    source_type="group",
    user_id="U0123456789abcdefghijklmnopqrstu1",
    group_id="G0123456789abcdefghijklmnopqrstu1",
    message_type="text",
    text="_matches",
)


def test_execute():
    # 目的: test_execute の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: reply_service.texts の件数が 2 件 / ( / reply_service.texts[1].text が "第1回 2010-01-01\n第2回 2010-01-01" である
    # reply_service: texts
    # DB操作: match_repository.create(dummy_match)
    # Arrange
    for dummy_match in dummy_matches:
        match_repository.create(dummy_match)
    request_info_service.set_req_info(event=dummy_event)
    use_case = ReplyMatchesUseCase()

    # Act
    use_case.execute()

    # Assert
    assert len(reply_service.texts) == 3
    assert (
        reply_service.texts[0].text
        == "このトークルームで行われた対戦一覧を表示します。"
    )
    # このグループにはmatch1・match2の2件(is_deleted除く)があり、対戦名表示の
    # 閾値>1を超えるため各対戦名(未設定なので_idにフォールバック)が
    # 付く(FEZ-66 Phase F)
    assert reply_service.texts[1].text == "第1回 2010-01-01「1」\n第2回 2010-01-01「2」"
    # 直近10件(この場合は2件とも)に詳細表示ボタンが付与される
    quick_reply = reply_service.texts[2].quick_reply
    assert quick_reply is not None
    assert len(quick_reply.items) == 3
    assert quick_reply.items[0].action.label == "第1回"
    assert quick_reply.items[1].action.label == "第2回"
    # 末尾に「まとめて精算」の入口(FEZ-234)
    assert quick_reply.items[2].action.data == "_sum_matches"


def test_execute_no_match():
    # 目的: test_execute_no_match の挙動を検証する。
    # 入力: なし
    # 入力の意図: 指定入力・状態に対するユースケースの出力/副作用を確認する。
    # 想定出力: reply_service.texts の件数が 1 件 / reply_service.texts[0].text が "まだ対戦結果がありません。" である
    # reply_service: texts
    # DB操作: なし
    # Arrange
    request_info_service.set_req_info(event=dummy_event)
    use_case = ReplyMatchesUseCase()

    # Act
    use_case.execute()

    # Assert
    assert len(reply_service.texts) == 1
    assert reply_service.texts[0].text == "まだ対戦結果がありません。"


def _create_matches(count: int):
    for i in range(count):
        match_repository.create(
            Match(
                line_group_id=dummy_event.source.group_id,
                created_at=datetime(2010, 1, 1) + timedelta(days=i),
                name=f"対戦{i + 1}",
                sum_prices_with_chip={"dummy": 0},
            ),
        )


def test_execute_lists_only_recent_matches():
    """対戦が多いグループでも LINE の1通の上限に収まり、番号は全体の通し番号のまま"""
    _create_matches(400)
    request_info_service.set_req_info(event=dummy_event)

    ReplyMatchesUseCase().execute()

    assert reply_service.texts[0].text.endswith("\n全400件中、直近100件を表示しています。")
    assert all(len(t.text) <= 5000 for t in reply_service.texts)
    lines = reply_service.texts[1].text.split("\n")
    assert len(lines) == 100
    assert lines[0].startswith("第301回 ")
    assert lines[0].endswith("「対戦301」")
    assert lines[-1].startswith("第400回 ")
    assert lines[-1].endswith("「対戦400」")
    labels = [i.action.label for i in reply_service.texts[2].quick_reply.items]
    assert labels[:10] == [f"第{n}回" for n in range(391, 401)]


def test_execute_lists_all_matches_up_to_limit():
    _create_matches(100)
    request_info_service.set_req_info(event=dummy_event)

    ReplyMatchesUseCase().execute()

    assert reply_service.texts[0].text == "このトークルームで行われた対戦一覧を表示します。"
    lines = reply_service.texts[1].text.split("\n")
    assert len(lines) == 100
    assert lines[0].startswith("第1回 ")
