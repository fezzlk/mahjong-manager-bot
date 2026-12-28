"""精算結果の「場代を入力」→数字送信で最終会計を表示するフロー(FEZ-234)。"""
from datetime import datetime

import pytest

from application_service import (
    reply_service,
    request_info_service,
)
from domain_model.entities.group import Group, GroupMode
from domain_model.entities.match import Match, MatchStatus
from domain_model.entities.user import User
from domain_service import group_service
from line_models.event import Event
from repositories import (
    group_repository,
    match_repository,
    user_repository,
)
from use_cases.group_line.exit_use_case import ExitUseCase
from use_cases.group_line.reply_apply_badai_use_case import ReplyApplyBadaiUseCase

_LINE_GROUP_ID = "G0123456789abcdefghijklmnopqrstu1"

dummy_event = Event(
    type="message",
    source_type="group",
    user_id="U0123456789abcdefghijklmnopqrstu1",
    group_id=_LINE_GROUP_ID,
    message_type="text",
    text="dummy",
)


def _setup(mode=GroupMode.wait.value, status=MatchStatus.settled.value):
    group_repository.create(Group(line_group_id=_LINE_GROUP_ID, mode=mode))
    for i, name in enumerate(["Alice", "Bob"]):
        user_repository.create(User(line_user_id=f"U_badai_{i}", line_user_name=name))
    match = match_repository.create(
        Match(
            line_group_id=_LINE_GROUP_ID,
            status=status,
            created_at=datetime(2026, 9, 1),
            sum_prices_with_chip={"U_badai_0": 1000, "U_badai_1": -1000},
        ),
    )
    request_info_service.set_req_info(event=dummy_event)
    return match


def _group():
    return group_repository.find({"line_group_id": _LINE_GROUP_ID})[0]


def test_start_enters_badai_input_mode():
    match = _setup()
    request_info_service.params = {"to": str(match._id)}

    ReplyApplyBadaiUseCase().start()

    group = _group()
    assert group.mode == GroupMode.badai_input.value
    assert group.badai_match_id == match._id
    # 入力中の対戦を指すポインタには触れない
    assert group.current_input_match_id is None
    assert reply_service.texts[0].quick_reply.items[0].action.data == "_exit"
    assert reply_service.texts[0].quick_reply.items[1].action.data == f"_badai_food?to={match._id}"


def test_start_rejects_switching_target_during_badai_input():
    """別の対戦の場代入力中に対象を差し替えない(入力中の金額が別の対戦に適用されるため)。"""
    match = _setup()
    other = match_repository.create(
        Match(
            line_group_id=_LINE_GROUP_ID,
            status=MatchStatus.settled.value,
            created_at=datetime(2026, 9, 2),
            sum_prices_with_chip={"U_badai_0": 500, "U_badai_1": -500},
        ),
    )
    request_info_service.params = {"to": str(match._id)}
    ReplyApplyBadaiUseCase().start()
    reply_service.reset()

    request_info_service.params = {"to": str(other._id)}
    ReplyApplyBadaiUseCase().start()

    assert "別の対戦の場代を入力中です" in reply_service.texts[0].text
    assert _group().badai_match_id == match._id


def test_start_rejected_while_other_input_in_progress():
    match = _setup(mode=GroupMode.input.value)
    request_info_service.params = {"to": str(match._id)}

    ReplyApplyBadaiUseCase().start()

    assert _group().mode == GroupMode.input.value
    assert "別の入力が進行中" in reply_service.texts[0].text


def test_start_rejects_unsettled_match():
    match = _setup(status=MatchStatus.open.value)
    request_info_service.params = {"to": str(match._id)}

    ReplyApplyBadaiUseCase().start()

    assert _group().mode == GroupMode.wait.value
    assert reply_service.texts[0].text == "指定された対戦が見つかりません。"


def test_input_shows_result_and_returns_to_wait():
    match = _setup()
    request_info_service.params = {"to": str(match._id)}
    ReplyApplyBadaiUseCase().start()
    reply_service.reset()

    ReplyApplyBadaiUseCase().input("2,000")

    texts = [t.text for t in reply_service.texts]
    assert texts[0] == "場代込みの最終会計を表示します。"
    assert texts[1] == "対戦開始日: 2026年09月01日\n場代: 2000pt(1000pt×2人)\nAlice: 0pt\nBob: -2000pt"
    group = _group()
    assert group.mode == GroupMode.wait.value
    assert group.badai_match_id is None


def test_input_invalid_keeps_mode():
    match = _setup()
    request_info_service.params = {"to": str(match._id)}
    ReplyApplyBadaiUseCase().start()
    reply_service.reset()

    ReplyApplyBadaiUseCase().input("にせん")

    assert reply_service.texts[0].text.startswith("場代は自然数で入力してください。")
    assert reply_service.texts[0].quick_reply.items[-1].action.label == "個人ごとの食事代を分ける"
    assert _group().mode == GroupMode.badai_input.value


def test_exit_cancels_badai_input():
    match = _setup()
    request_info_service.params = {"to": str(match._id)}
    ReplyApplyBadaiUseCase().start()

    ExitUseCase().execute()

    group = _group()
    assert group.mode == GroupMode.wait.value
    assert group.badai_match_id is None
    # 精算済みの対戦には触れない
    assert match_repository.find({"_id": match._id})[0].status == MatchStatus.settled.value


def _start_food():
    match = _setup()
    request_info_service.params = {"to": str(match._id)}
    request_info_service.req_line_user_id = "U_badai_0"
    ReplyApplyBadaiUseCase().start()
    ReplyApplyBadaiUseCase().start_food()
    reply_service.reset()
    return match


def test_food_is_charged_only_to_person_who_ate():
    match = _start_food()
    ReplyApplyBadaiUseCase().input_food("600")
    request_info_service.req_line_user_id = "U_badai_1"
    ReplyApplyBadaiUseCase().input_food("400")
    ReplyApplyBadaiUseCase().start_total()
    reply_service.reset()
    ReplyApplyBadaiUseCase().input("5,000")
    text = reply_service.texts[-1].text
    assert "会計合計: 5000pt / 食事代: 1000pt" in text
    assert "場代: 4000pt(2000pt×2人)" in text
    assert "Alice: -1600pt (食事代600ptを含む)" in text
    assert "Bob: -3400pt (食事代400ptを含む)" in text
    assert _group().badai_personal_expenses == {}
    assert _group().mode == GroupMode.wait.value
    assert match_repository.find({"_id": match._id})[0].sum_prices_with_chip == match.sum_prices_with_chip


@pytest.mark.parametrize("cancel", ["0", "-"])
def test_food_can_be_replaced_and_cancelled(cancel):
    _start_food()
    use_case = ReplyApplyBadaiUseCase()
    use_case.input_food("600")
    use_case.input_food("800")
    assert _group().badai_personal_expenses == {"U_badai_0": 800}
    use_case.input_food(cancel)
    assert sum(_group().badai_personal_expenses.values()) == 0


@pytest.mark.parametrize("value", ["-100", "やきそば", "1.5", "²"])
def test_invalid_food_keeps_amount_and_buttons(value):
    _start_food()
    ReplyApplyBadaiUseCase().input_food("600")
    reply_service.reset()
    ReplyApplyBadaiUseCase().input_food(value)
    assert _group().badai_personal_expenses == {"U_badai_0": 600}
    assert _group().mode == GroupMode.badai_food_input.value
    assert reply_service.texts[-1].quick_reply.items[-1].action.label == "合計額を入力"


def test_nonparticipant_cannot_enter_food():
    _start_food()
    request_info_service.req_line_user_id = "U_outsider"
    ReplyApplyBadaiUseCase().input_food("600")
    assert _group().badai_personal_expenses == {}
    assert "参加者" in reply_service.texts[-1].text


def test_total_less_than_food_can_be_retried():
    _start_food()
    use_case = ReplyApplyBadaiUseCase()
    use_case.input_food("600")
    use_case.start_total()
    reply_service.reset()
    use_case.input("500")
    assert "食事代の合計より少なく" in reply_service.texts[-1].text
    assert _group().mode == GroupMode.badai_input.value
    assert _group().badai_personal_expenses == {"U_badai_0": 600}
    use_case.input("600")
    assert "場代: 0pt(0pt×2人)" in reply_service.texts[-1].text
    assert "Alice: 400pt" in reply_service.texts[-1].text


def test_food_keeps_existing_rounding_of_shared_amount():
    _start_food()
    use_case = ReplyApplyBadaiUseCase()
    use_case.input_food("600")
    use_case.start_total()
    use_case.input("1601")
    assert "場代: 1001pt(501pt×2人-1pt)" in reply_service.texts[-1].text
    assert "Alice: -101pt" in reply_service.texts[-1].text
    assert "Bob: -1501pt" in reply_service.texts[-1].text


@pytest.mark.parametrize("total_mode", [False, True])
def test_exit_clears_food_and_next_session_starts_empty(total_mode):
    _start_food()
    use_case = ReplyApplyBadaiUseCase()
    use_case.input_food("600")
    if total_mode:
        use_case.start_total()
    ExitUseCase().execute()
    assert _group().badai_personal_expenses == {}
    use_case.start()
    assert _group().mode == GroupMode.badai_input.value
    assert _group().badai_personal_expenses == {}


def test_repeat_start_preserves_food():
    _start_food()
    use_case = ReplyApplyBadaiUseCase()
    use_case.input_food("600")
    use_case.start()
    assert _group().badai_personal_expenses == {"U_badai_0": 600}


def test_old_total_button_cannot_change_another_session():
    _start_food()
    request_info_service.params = {"to": "000000000000000000000001"}
    ReplyApplyBadaiUseCase().start_total()
    assert _group().mode == GroupMode.badai_food_input.value


def test_food_requires_button_and_preserves_expenses_when_reopened():
    match = _setup()
    request_info_service.params = {"to": str(match._id)}
    request_info_service.req_line_user_id = "U_badai_0"
    use_case = ReplyApplyBadaiUseCase()
    use_case.start()
    use_case.input_food("600")
    assert _group().badai_personal_expenses == {}
    assert _group().mode == GroupMode.badai_input.value
    use_case.start_food()
    use_case.input_food("600")
    use_case.start_total()
    use_case.start_food()
    assert _group().badai_personal_expenses == {"U_badai_0": 600}
    use_case.input_food("800")
    use_case.start_total()
    use_case.input("2000")
    assert "場代: 1200pt(600pt×2人)" in reply_service.texts[-1].text


@pytest.mark.parametrize("other_input", [False, True])
def test_stale_food_button_preserves_current_session(other_input):
    match = _setup()
    request_info_service.params = {"to": str(match._id)}
    use_case = ReplyApplyBadaiUseCase()
    use_case.start()
    if other_input:
        group = _group()
        group.mode = GroupMode.input.value
        group_service.update(group)
    else:
        request_info_service.params = {"to": "000000000000000000000001"}
    use_case.start_food()
    assert _group().mode == (GroupMode.input.value if other_input else GroupMode.badai_input.value)
    assert _group().badai_personal_expenses == {}


def test_parallel_food_updates_preserve_both_people_and_transition():
    _start_food()
    first = _group()
    second = _group()
    assert group_service.set_badai_expense(first, "U_badai_0", 600)
    assert group_service.set_badai_expense(second, "U_badai_1", 400)
    assert group_service.start_badai_total(first)
    assert _group().badai_personal_expenses == {"U_badai_0": 600, "U_badai_1": 400}
    assert not group_service.set_badai_expense(second, "U_badai_1", 900)
    assert _group().badai_personal_expenses["U_badai_1"] == 400


@pytest.mark.parametrize("stage", ["food", "total", "amount"])
def test_reopened_target_clears_session_without_calculation(stage):
    match = _start_food()
    use_case = ReplyApplyBadaiUseCase()
    use_case.input_food("600")
    if stage == "amount":
        use_case.start_total()
    match_repository.update({"_id": match._id}, {"status": MatchStatus.open.value})
    reply_service.reset()
    if stage == "food":
        use_case.input_food("700")
    elif stage == "total":
        use_case.start_total()
    else:
        use_case.input("5000")
    assert "対象の対戦が見つかりません" in reply_service.texts[-1].text
    assert _group().mode == GroupMode.wait.value
    assert _group().badai_personal_expenses == {}
