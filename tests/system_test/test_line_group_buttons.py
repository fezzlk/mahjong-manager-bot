"""システムテスト: グループのLINEトークを、実際のボタン操作だけで通す。

fez167_multi_match_checklist.md のLINE側の項目に対応する。操作と応答は
line_chat.LineTalk を通し、LINEへの送信以外は本物の処理を動かす。
"""
from types import SimpleNamespace

import pytest

from application_service import graph_service
from domain_model.entities.user import User
from domain_model.entities.user_group import UserGroup
from domain_service import group_service
from repositories import (
    group_repository,
    hanchan_repository,
    match_repository,
    user_group_repository,
    user_repository,
)

NAMES = ["東田", "南野", "西川", "北村"]
# 25000点持ち30000点返し・五捨六入・順位点20/10/-10/-20 で +50/+10/-20/-40
SCORES = [40000, 30000, 20000, 10000]


@pytest.fixture
def room(line):
    users = [line.follow(name) for name in NAMES]
    return SimpleNamespace(line=line, talk=line.invite("金曜会"), users=users)


# ─── 操作の部品 ──────────────────────────────────────────────

def manage(room, label):
    room.talk.tap(room.users[0], "対戦管理")
    return room.talk.tap(room.users[0], label)


def set_rule(room, item, choice):
    room.talk.tap(room.users[0], "設定")
    room.talk.tap(room.users[0], item)
    return room.talk.tap(room.users[0], choice)


def start_input(room):
    return room.talk.tap(room.users[0], "結果を入力")


def new_match(room):
    manage(room, "新しい対戦を始める")
    return room.talk.tap(room.users[0], "作成する")


def enter(room, scores=SCORES):
    for user, score in zip(room.users, scores):
        text = room.talk.say(user, str(score))
    return text


def settle(room):
    # 対象を選ぶ従来の導線は、履歴に残ったスタートメニューから操作する。
    button = next(b for b in room.talk.history_buttons if b.data == "_finish_confirm")
    room.talk.press(room.users[0], button)
    return room.talk.tap(room.users[0], "はい")


def play_and_settle(room, scores=SCORES):
    start_input(room)
    enter(room, scores)
    return settle(room)


def open_detail(room, index):
    manage(room, "対戦履歴")
    return room.talk.tap(room.users[0], f"第{index}回")


# ─── 状態の確認 ──────────────────────────────────────────────

def matches(room, status=None):
    query = {"line_group_id": room.talk.group_id}
    if status:
        query["status"] = status
    return sorted(match_repository.find(query), key=lambda m: m._id)


def hanchan_count(match):
    return len([
        h for h in hanchan_repository.find({"match_id": match._id}) if h.converted_scores
    ])


def mode(room):
    return group_service.get_mode(room.talk.group_id)


def by_name(room, values):
    names = dict(zip(room.users, NAMES))
    return {names[u]: v for u, v in values.items()}


# ─── 新規対戦・入力対象の選択 ─────────────────────────────────

def test_first_game_from_start_menu_to_settlement(room):
    set_rule(room, "レート", "点3")

    assert "第1回戦お疲れ様です" in start_input(room)
    assert "東田: +50 (+50)" in enter(room)
    assert room.talk.labels == ["次の半荘を入力", "途中経過を確認", "登録した半荘を修正(Web)", "精算"]
    text = settle(room)

    # 対戦が1件だけのグループでは対戦名を出さない
    header, *rows = text.splitlines()
    assert header == "【対戦結果】 "
    assert sorted(rows) == sorted([
        "東田: 1500pt (+50)", "南野: 300pt (+10)", "西川: -600pt (-20)", "北村: -1200pt (-40)",
    ])
    assert len(room.talk.images) == 1
    assert room.talk.labels == ["場代を入力"]
    assert mode(room) == "wait"


def test_new_match_shows_current_settings_and_adds_second_match(room):
    set_rule(room, "レート", "点5")
    set_rule(room, "チップ", "あり(1枚=1点)")
    manage(room, "新しい対戦を始める")
    assert "点5/チップあり" in room.talk.last[0]["template"]["text"]
    assert matches(room) == []

    assert "第1回戦お疲れ様です" in room.talk.tap(room.users[0], "作成する")
    assert room.talk.labels == ["中断する"]
    enter(room)
    first = matches(room)[0]

    new_match(room)
    enter(room, SCORES[::-1])
    assert len(matches(room, "open")) == 2
    assert matches(room)[0].sum_scores == first.sum_scores


def test_new_match_is_rejected_while_entering_scores(room):
    start_input(room)
    assert manage(room, "新しい対戦を始める") == "すでに入力モードです。"
    assert len(matches(room)) == 1


def test_input_continues_the_only_open_match(room):
    start_input(room)
    enter(room)
    assert "第2回戦お疲れ様です" in start_input(room)
    assert len(matches(room)) == 1


def test_input_picker_with_two_open_matches(room):
    for _ in range(2):
        new_match(room)
        enter(room)
    a, b = matches(room)

    assert start_input(room) == "どの対戦の入力を始めますか？"
    assert room.talk.labels == [a.name, b.name, "新しい対戦を始める"]
    room.talk.tap(room.users[0], b.name)
    enter(room, SCORES[::-1])
    assert [hanchan_count(m) for m in matches(room)] == [1, 2]

    start_input(room)
    room.talk.press(room.users[0], room.talk.quick_replies[-1])
    assert "第1回戦お疲れ様です" in room.talk.tap(room.users[0], "作成する")
    assert len(matches(room, "open")) == 3


# ─── 精算・途中経過の対象の選択 ────────────────────────────────

def test_settle_and_progress_without_open_match(room):
    assert settle(room) == "計算対象の試合が見つかりません。"
    assert manage(room, "途中経過を確認") == "現在進行中の対戦がありません。"


def test_settle_can_be_cancelled(room):
    start_input(room)
    enter(room)
    room.talk.tap(room.users[0], "精算")
    room.talk.tap(room.users[0], "いいえ")
    assert room.talk.labels == ["結果を入力", "精算", "対戦管理", "設定"]
    assert len(matches(room, "open")) == 1


def test_two_series_are_independent_and_use_their_own_rate(room):
    set_rule(room, "レート", "点1")
    new_match(room)
    enter(room)
    set_rule(room, "レート", "点5")
    new_match(room)
    enter(room, SCORES[::-1])
    a, b = matches(room)

    # 交互に入力しても、もう一方の対戦は変わらない
    start_input(room)
    room.talk.tap(room.users[0], a.name)
    enter(room)
    assert matches(room)[1].sum_scores == b.sum_scores
    start_input(room)
    room.talk.tap(room.users[0], b.name)
    enter(room, SCORES[::-1])
    assert [hanchan_count(m) for m in matches(room)] == [2, 2]

    assert manage(room, "途中経過を確認") == "どの対戦の途中経過を確認しますか？"
    text = room.talk.tap(room.users[0], b.name)
    assert "北村: +50 (+100)" in text
    assert "東田: +50" not in text

    assert settle(room) == "どの対戦を精算しますか？"
    text = room.talk.tap(room.users[0], a.name)
    assert f"「{a.name}」" in text
    assert "東田: 1000pt (+100)" in text
    assert [m.status for m in matches(room)] == ["settled", "open"]

    assert "北村: 5000pt (+100)" in settle(room)


# ─── ガード ──────────────────────────────────────────────

def test_settling_another_match_is_blocked_while_entering(room):
    for _ in range(2):
        new_match(room)
        enter(room)
    a, b = matches(room)
    start_input(room)
    room.talk.tap(room.users[0], a.name)
    exit_button = room.talk.button("中断する")

    settle(room)
    text = room.talk.tap(room.users[0], b.name)
    assert text.startswith(f"現在「{a.name}」の入力中です。")
    assert len(matches(room, "open")) == 2

    room.talk.press(room.users[0], exit_button)
    settle(room)
    assert "【対戦結果】" in room.talk.tap(room.users[0], b.name)
    assert [m.status for m in matches(room)] == ["open", "settled"]


def test_exit_removes_only_a_match_without_hanchan(room):
    new_match(room)
    room.talk.tap(room.users[0], "中断する")
    assert manage(room, "途中経過を確認") == "現在進行中の対戦がありません。"

    start_input(room)
    enter(room)
    start_input(room)
    room.talk.tap(room.users[0], "中断する")
    assert "途中経過を表示します。" in manage(room, "途中経過を確認")


def test_merge_is_blocked_by_open_match_on_either_side(room):
    # 統合先の候補に出るには、押す人が統合先の対戦に参加している必要がある
    source = room.talk
    destination = SimpleNamespace(line=room.line, talk=room.line.invite("新・金曜会"), users=room.users)
    play_and_settle(destination)
    blocked = "進行中の対戦があるため統合できません"

    def merge():
        room.talk.tap(room.users[0], "設定")
        room.talk.tap(room.users[0], "他グループへ統合")
        assert room.talk.labels == ["新・金曜会"]
        return room.talk.tap(room.users[0], "新・金曜会")

    start_input(room)
    enter(room)
    assert blocked in merge()
    settle(room)

    start_input(destination)
    assert blocked in merge()
    destination.talk.tap(room.users[0], "中断する")

    assert "「新・金曜会」に統合しました" in merge()
    assert group_repository.find({"line_group_id": source.group_id})[0].merged_into == destination.talk.group_id
    # 統合先の成績に、統合元の対戦が含まれる
    manage(destination, "累計得点表・順位表")
    assert len(destination.talk.images) == 2


# ─── チップ ──────────────────────────────────────────────

def test_chip_settlement(room):
    set_rule(room, "レート", "点1")
    set_rule(room, "チップ", "あり(1枚=1点)")
    start_input(room)
    enter(room)
    settle(room)
    assert room.talk.labels == ["入力完了"]
    done = room.talk.button("入力完了")
    old = done

    # チップ入力中は、別の対戦を始められない
    assert manage(room, "新しい対戦を始める").startswith("チップの入力中です。")
    assert room.talk.labels == ["中断する"]

    room.talk.say(room.users[0], "3")
    assert "合計が+3です" in room.talk.press(room.users[0], done)
    assert "南野: -3" in room.talk.say(room.users[1], "-3")
    text = room.talk.press(room.users[0], done)
    assert "東田: 530pt (+50 / チップ+3枚)" in text
    assert "南野: 70pt (+10 / チップ-3枚)" in text
    assert sum(matches(room)[0].sum_prices_with_chip.values()) == 0

    # 古い「入力完了」では、入力中の別の対戦を精算しない
    start_input(room)
    assert room.talk.press(room.users[0], old).startswith("この対戦のチップ入力中ではありません。")
    enter(room)
    assert room.talk.press(room.users[0], old).startswith("この対戦のチップ入力中ではありません。")
    assert [m.status for m in matches(room)] == ["settled", "open"]


# ─── 半荘の削除と素点一覧の貼り付け ─────────────────────────────

def test_drop_hanchan_then_paste_back(room):
    set_rule(room, "レート", "点1")
    start_input(room)
    enter(room)
    start_input(room)
    enter(room, SCORES[::-1])

    manage(room, "途中経過を確認")
    assert room.talk.labels == ["第1回を削除", "第2回を削除"]
    drop = room.talk.button("第2回を削除")
    text = room.talk.press(room.users[0], drop)
    assert "第2半荘の結果を削除しました" in text
    points = room.talk.last[-1]["text"]
    assert by_name(room, matches(room)[0].sum_scores) == {"東田": 50, "南野": 10, "西川": -20, "北村": -40}
    assert room.talk.press(room.users[0], drop) == "指定された半荘が見つかりません。"

    assert "一半荘お疲れ様でした" in room.talk.say(room.users[2], points)
    assert by_name(room, matches(room)[0].sum_scores) == {"東田": 10, "南野": -10, "西川": -10, "北村": 10}

    manage(room, "途中経過を確認")
    room.talk.tap(room.users[0], "第2回を削除")
    assert "東田: 500pt (+50)" in settle(room)


def _points(*scores, names=NAMES):
    return "\n".join(f"{n}: {s}" for n, s in zip(names, scores))


@pytest.fixture
def played_room(room):
    """全員が、このグループの参加者として登録されている状態。"""
    for user_id in room.users:
        user_group_repository.create(UserGroup(line_user_id=user_id, line_group_id=room.talk.group_id))
    return room


def test_paste_creates_match_and_joins_open_match(played_room):
    room = played_room
    assert "東田: +50 (+50)" in room.talk.say(room.users[0], _points(*SCORES))
    assert "東田: +50 (+100)" in room.talk.say(room.users[0], _points(*SCORES))
    start_input(room)
    assert "東田: +50 (+150)" in room.talk.say(room.users[0], _points(*SCORES))
    assert [hanchan_count(m) for m in matches(room)] == [3]


def test_paste_is_refused_when_target_is_ambiguous(room):
    for _ in range(2):
        new_match(room)
        enter(room)
    assert "登録先の対戦を選び" in room.talk.say(room.users[0], _points(*SCORES))
    assert [hanchan_count(m) for m in matches(room)] == [1, 1]


@pytest.mark.parametrize(("text", "reason"), [
    (_points(40000, 35000, 25000), "4人分の素点一覧"),
    (_points(*SCORES, names=["東田", "南野", "西川", "誰か"]), "名前を特定できません"),
    (_points(*SCORES, names=["東田", "東田", "西川", "北村"]), "名前を特定できません"),
    (_points(40000, 30000, 20000, 11000), "点数の合計が101000点"),
    (_points(30000, 30000, 20000, 20000), "同点のユーザー"),
])
def test_invalid_paste_is_not_registered(played_room, text, reason):
    room = played_room
    reply = room.talk.say(room.users[0], text)
    assert reason in reply
    assert reply.endswith("登録していません。")
    assert matches(room) == []


def test_paste_does_not_overwrite_partial_input(played_room):
    room = played_room
    start_input(room)
    room.talk.say(room.users[0], "40000")
    assert "上書きしていません" in room.talk.say(room.users[0], _points(*SCORES))
    assert "東田: 40000\n南野: 30000" in room.talk.say(room.users[1], "30000")


@pytest.mark.parametrize("text", ["お疲れさまでした", "東田: 40000", "明日\n集合: 10時"])
def test_ordinary_message_is_ignored(room, text):
    assert room.talk.say(room.users[0], text) == ""
    assert matches(room) == []


# ─── 再オープン・対戦の削除 ────────────────────────────────────

def test_reopen_does_not_break_other_input_session(room):
    set_rule(room, "レート", "点1")
    play_and_settle(room)
    open_detail(room, 1)
    assert room.talk.labels == ["この対戦を再オープン", "この対戦を削除"]
    reopen = room.talk.button("この対戦を再オープン")

    new_match(room)
    room.talk.say(room.users[0], "40000")
    assert "を再オープンしました" in room.talk.press(room.users[0], reopen)
    assert "既に別の状態になっています" in room.talk.press(room.users[0], reopen)
    assert [m.status for m in matches(room)] == ["open", "open"]

    # 別の対戦の入力は続けられる
    for user, score in zip(room.users[1:], SCORES[1:]):
        room.talk.say(user, str(score))
    assert [hanchan_count(m) for m in matches(room)] == [1, 1]

    # 精算し直した後は、同じボタンでもう一度再オープンできる
    settle(room)
    room.talk.tap(room.users[0], matches(room)[0].name)
    assert "を再オープンしました" in room.talk.press(room.users[0], reopen)


def test_reopened_match_is_settled_with_changed_rate(room):
    set_rule(room, "レート", "点1")
    assert "東田: 500pt" in play_and_settle(room)
    set_rule(room, "レート", "点5")
    set_rule(room, "順位点", "30/10/-10/-30")
    open_detail(room, 1)
    assert "レート: 点5" in room.talk.tap(room.users[0], "この対戦を再オープン")
    # レート以外は、対戦を始めたときの設定のまま
    assert matches(room)[0].settings.ranking_prize == [20, 10, -10, -20]
    assert "東田: 2500pt" in settle(room)


def test_delete_match_after_confirmation(room):
    play_and_settle(room)
    play_and_settle(room)
    first, second = matches(room)

    assert "削除すると元に戻せません" in (open_detail(room, 1) and room.talk.tap(room.users[0], "この対戦を削除"))
    delete = room.talk.button("削除する")
    room.talk.tap(room.users[0], "やめる")
    assert room.talk.labels == ["結果を入力", "精算", "対戦管理", "設定"]
    assert len(matches(room)) == 2

    assert "削除しました" in room.talk.press(room.users[0], delete)
    assert room.talk.press(room.users[0], delete) == "指定された対戦が見つかりません。"
    assert [m._id for m in matches(room)] == [second._id]
    manage(room, "対戦履歴")
    assert room.talk.labels == ["第1回", "まとめて精算"]


def test_match_name_is_shown_after_second_match(room):
    play_and_settle(room)
    name = matches(room)[0].name
    assert name not in manage(room, "対戦履歴").splitlines()[1].split(" ")[-1]
    assert f"「{name}」" not in open_detail(room, 1)

    play_and_settle(room)
    assert f"「{name}」" in manage(room, "対戦履歴")
    assert f"「{name}」" in open_detail(room, 1)


# ─── 飛び賞・端数計算 ────────────────────────────────────────

BUST = [60000, 35000, 10000, -5000]


def test_tobi_prize_goes_to_selected_player(room):
    set_rule(room, "レート", "点1")
    start_input(room)
    enter(room, BUST)
    assert room.talk.labels == ["東田", "南野", "西川", "誰も飛ばしていません", "中断する"]
    text = room.talk.tap(room.users[0], "南野")
    assert "南野: +25 (+25)" in text
    assert "北村: -65 (-65)" in text
    settle(room)
    assert sum(matches(room)[0].sum_prices_with_chip.values()) == 0


def test_tobi_prize_is_not_moved_when_nobody(room):
    start_input(room)
    enter(room, BUST)
    text = room.talk.tap(room.users[0], "誰も飛ばしていません")
    assert "南野: +15 (+15)" in text
    assert "北村: -55 (-55)" in text


def test_old_tobi_button_does_not_confirm_next_hanchan(room):
    start_input(room)
    enter(room, BUST)
    old = room.talk.button("南野")
    # 点数を訂正して確定し、次の半荘へ進む
    room.talk.say(room.users[0], "50000")
    room.talk.say(room.users[3], "5000")
    assert [hanchan_count(m) for m in matches(room)] == [1]
    start_input(room)
    enter(room, BUST)
    assert "入力対象が変わったため" in room.talk.press(room.users[0], old)
    assert "入力対象が変わったため" in room.talk.say(room.users[0], f"_tobi {room.users[1]}")
    assert [hanchan_count(m) for m in matches(room)] == [1]


@pytest.mark.parametrize("chip", ["なし", "あり(1枚=1点)"])
def test_settlement_waits_for_unanswered_tobi(room, chip):
    set_rule(room, "レート", "点1")
    set_rule(room, "チップ", chip)
    start_input(room)
    enter(room)
    start_input(room)
    enter(room, BUST)

    text = settle(room)
    assert "第2回戦の結果が確定していない" in text
    assert "【対戦結果】" not in text
    assert room.talk.labels == ["東田", "南野", "西川", "誰も飛ばしていません", "中断する"]
    assert mode(room) == "input"
    assert len(matches(room, "open")) == 1

    # 聞き直した飛び賞に答えれば確定し、精算に全半荘が入る
    room.talk.tap(room.users[0], "南野")
    settle(room)
    if chip != "なし":
        room.talk.tap(room.users[0], "入力完了")
    match = matches(room, "settled")[0]
    assert hanchan_count(match) == 2
    assert by_name(room, match.sum_scores) == {"東田": 120, "南野": 35, "西川": -50, "北村": -105}


def test_settlement_waits_when_first_hanchan_is_unconfirmed(room):
    start_input(room)
    enter(room, BUST)
    assert "第1回戦の結果が確定していない" in settle(room)
    assert "誰も飛ばしていません" in room.talk.labels


def test_settlement_shows_what_is_wrong_with_unconfirmed_scores(room):
    start_input(room)
    enter(room)
    start_input(room)
    enter(room, [40000, 30000, 20000, 9000])
    text = settle(room)
    assert "第2回戦の結果が確定していない" in text
    assert "点数の合計が99000点です" in text
    assert room.talk.labels == ["中断する"]
    room.talk.tap(room.users[0], "中断する")
    assert "【対戦結果】" in settle(room)


def test_settlement_is_not_blocked_by_empty_input(room):
    start_input(room)
    enter(room)
    start_input(room)
    assert "【対戦結果】" in settle(room)


@pytest.mark.parametrize(("path", "second"), [
    # 2着 28600点 → 30000点返しで -1.4、順位点 +10
    (["返し点以下切り上げ/以上切り捨て"], 9),
    (["五捨六入"], 9),
    (["四捨五入"], 9),
    (["その他", "切り捨て"], 8),
    (["その他", "切り上げ"], 9),
])
def test_rounding_method(room, path, second):
    room.talk.tap(room.users[0], "設定")
    room.talk.tap(room.users[0], "端数計算方法")
    for label in path:
        room.talk.tap(room.users[0], label)
    start_input(room)
    enter(room, [41400, 28600, 20000, 10000])
    scores = by_name(room, matches(room)[0].sum_scores)
    assert scores["南野"] == second
    assert sum(scores.values()) == 0


# ─── 3人麻雀 ──────────────────────────────────────────────

def test_three_player_game(room):
    set_rule(room, "順位点", "30/10/-10/-30")
    assert "[人数]を[3人]" in set_rule(room, "人数", "3人")
    text = room.talk.tap(room.users[0], "設定")
    assert "3人麻雀" in text
    assert "順位点: 1着30/2着0/3着-30" in text
    set_rule(room, "レート", "点1")

    start_input(room)
    room.talk.say(room.users[0], "50000")
    room.talk.say(room.users[1], "35000")
    assert hanchan_count(matches(room)[0]) == 0
    text = room.talk.say(room.users[2], "20000")
    # 35000点持ち40000点返し
    assert "東田: +55 (+55)" in text
    assert "南野: -5 (-5)" in text
    assert "西川: -50 (-50)" in text
    assert "東田: 550pt" in settle(room)

    assert "変更できません" in room.talk.say(room.users[0], "_update_config 順位点 20,10,-10,-20")
    assert "合計が0" in room.talk.say(room.users[0], "_update_config 順位点 30,10,-30")
    assert "1着 20/2着 0/3着 -20" in set_rule(room, "順位点", "20/0/-20")

    set_rule(room, "人数", "4人")
    assert "順位点: 1着30/2着10/3着-10/4着-30" in room.talk.tap(room.users[0], "設定")


def test_exit_button_stays_while_entering_scores(room):
    start_input(room)
    for user, sent, expected in [
        (room.users[0], "40000", "東田: 40000"),
        (room.users[0], "四万", "整数で入力してください。"),
        (room.users[0], "-", "点数を入力してください。"),
        (room.users[0], "40000", "東田: 40000"),
        (room.users[1], "30000", "南野: 30000"),
        (room.users[2], "20000", "西川: 20000"),
        (room.users[3], "20000", "点数の合計が110000点です"),
        (room.users[3], "10000", "一半荘お疲れ様でした"),
    ]:
        assert expected in room.talk.say(user, sent)
        in_progress = "お疲れ様" not in expected
        assert (room.talk.labels == ["中断する"]) is in_progress, (sent, room.talk.labels)

    # 途中まで入れた点数を破棄しても、確定済みの半荘は残る
    start_input(room)
    room.talk.say(room.users[0], "40000")
    room.talk.tap(room.users[0], "中断する")
    assert mode(room) == "wait"
    assert [hanchan_count(m) for m in matches(room, "open")] == [1]


def test_exit_button_on_tie_too_many_players_and_tobi_menu(room):
    start_input(room)
    assert "同点のユーザーがいます" in enter(room, [30000, 30000, 25000, 15000])
    assert room.talk.labels == ["中断する"]

    enter(room, [60000, 30000, 20000, -10000])
    assert "誰も飛ばしていません" in room.talk.labels
    room.talk.tap(room.users[0], "中断する")
    assert mode(room) == "wait"
    assert matches(room, "open") == []

    set_rule(room, "人数", "3人")
    start_input(room)
    assert "4人以上入力されています" in enter(room, [50000, 35000, 10000, 10000])
    assert room.talk.labels == ["中断する"]


def test_exit_button_stays_while_simulating(room):
    manage(room, "シミュレーション")
    for user, sent in zip(room.users, ["40000", "30000", "20000", "20000"]):
        room.talk.say(user, sent)
        assert room.talk.labels == ["中断する"]
    room.talk.tap(room.users[0], "中断する")
    assert mode(room) == "wait"


def test_chip_input_error_has_no_exit_button(room):
    set_rule(room, "チップ", "あり(1枚=1点)")
    play_and_settle(room)
    assert room.talk.say(room.users[0], "三") == "整数で入力してください。"
    assert room.talk.labels == []


def test_fourth_player_is_rejected_in_three_player_game(room):
    set_rule(room, "人数", "3人")
    start_input(room)
    # 合計が合わず確定しない状態で4人目が入力する
    for user, score in zip(room.users, [50000, 35000, 10000, 10000]):
        text = room.talk.say(user, str(score))
    assert "4人以上入力されています" in text
    assert hanchan_count(matches(room)[0]) == 0


def test_extra_score_is_removed_by_mention_as_guided(room):
    guest = room.line.follow("中田")
    start_input(room)
    # 同点で確定しない状態で5人目が入力する
    enter(room, [30000, 30000, 20000, 20000])
    assert "@[ユーザー名] で不要な入力を消してください" in room.talk.say(guest, "1000")

    text = room.talk.say(room.users[0], "@中田", mention=guest)
    assert "中田" not in text
    assert "北村: 20000" in text


def test_mention_without_space_does_not_remove_score(room):
    start_input(room)
    room.talk.say(room.users[1], "30000")
    users = room.users
    mention = {"mentionees": [{"index": 0, "length": 3, "type": "user", "userId": users[1], "isSelf": False}]}
    message = {"type": "text", "id": "1", "text": "@南野42300", "quoteToken": "q", "mention": mention}
    assert room.talk.send(users[0], {"type": "message", "message": message}) == "整数で入力してください。"
    assert "南野: 30000" in room.talk.say(users[0], "40000")


# ─── シミュレーション ─────────────────────────────────────────

@pytest.mark.parametrize(("players", "scores", "top"), [
    ("4人", SCORES, "1位 東田(40000点): +50"),
    ("3人", [50000, 35000, 20000], "1位 東田(50000点): +55"),
])
def test_simulation_does_not_touch_open_match(room, players, scores, top):
    set_rule(room, "人数", players)
    start_input(room)
    enter(room, scores)
    before = matches(room, "open")

    assert "[シミュレーション]" in manage(room, "シミュレーション")
    assert room.talk.labels == ["中断する"]
    assert top in enter(room, scores)
    assert room.talk.labels == ["結果を入力", "精算", "対戦管理", "設定"]
    after = matches(room, "open")
    assert [(m._id, m.sum_scores) for m in after] == [(m._id, m.sum_scores) for m in before]

    manage(room, "シミュレーション")
    room.talk.say(room.users[0], "40000")
    room.talk.say(room.users[0], "_exit")
    assert mode(room) == "wait"
    assert hanchan_count(matches(room, "open")[0]) == 1


# ─── メニュー ──────────────────────────────────────────────

def test_menu_layout(room):
    room.talk.tap(room.users[0], "対戦管理")
    assert room.talk.labels == [
        "途中経過を確認", "新しい対戦を始める", "シミュレーション",
        "成績推移", "対戦履歴", "累計得点表・順位表", "個人の順位推移", "個人の順位分布",
    ]
    text = room.talk.tap(room.users[0], "設定")
    assert text.startswith("[設定]\n4人麻雀")
    # 未対応の「ゲスト」は出さない
    assert room.talk.labels == [
        "レート", "順位点", "チップ", "飛び賞", "端数計算方法", "人数", "他グループへ統合", "ヘルプ",
    ]
    assert "利用可能なコマンド一覧" in room.talk.tap(room.users[0], "ヘルプ")
    # 以前の設定メニューのボタンを押しても、新しいメニューが出る
    room.talk.say(room.users[0], "_setting メニュー2")
    assert "レート" in room.talk.labels


def test_every_setting_can_be_changed_with_buttons(room):
    for item, choice in [
        ("レート", "なし"), ("レート", "点10"), ("順位点", "20/10/-10/-20"),
        ("チップ", "なし"), ("飛び賞", "0"), ("飛び賞", "30"), ("人数", "3人"), ("人数", "4人"),
    ]:
        assert "に変更しました" in set_rule(room, item, choice), (item, choice)


def test_mention_shows_start_menu_only_while_waiting(room):
    room.talk.say(room.users[0], "@麻雀Bot", mention_bot=True)
    assert room.talk.labels == ["結果を入力", "精算", "対戦管理", "設定"]

    start_input(room)
    room.talk.say(room.users[0], "40000")
    room.talk.say(room.users[0], "@麻雀Bot", mention_bot=True)
    assert mode(room) == "input"
    assert "東田: 40000\n南野: 30000" in room.talk.say(room.users[1], "30000")


def test_score_can_be_entered_and_removed_for_another_member(room):
    start_input(room)
    assert room.talk.say(room.users[0], "@南野 30000", mention=room.users[1]) == "南野: 30000"
    assert room.talk.say(room.users[0], "@南野 -", mention=room.users[1]) == "点数を入力してください。"


# ─── 戦績 ──────────────────────────────────────────────

def test_statistics_buttons(room):
    play_and_settle(room)
    for label, images in [("累計得点表・順位表", 2), ("個人の順位推移", 2), ("個人の順位分布", 1)]:
        manage(room, label)
        assert len(room.talk.images) == images, label

    for target in ["自分だけ", "グループ全員"]:
        assert manage(room, "成績推移") == "誰の成績推移を表示しますか？"
        room.talk.tap(room.users[0], target)
        room.talk.tap(room.users[0], "今月")
        assert len(room.talk.images) == 1, target

    room.talk.say(room.users[0], "_history")
    room.talk.tap(room.users[0], "ユーザを選ぶ")
    room.talk.tap(room.users[0], "南野")
    room.talk.tap(room.users[0], "表示する")
    room.talk.tap(room.users[0], "全期間")
    assert len(room.talk.images) == 1


def test_sum_of_selected_matches(room):
    set_rule(room, "レート", "点1")
    play_and_settle(room)
    play_and_settle(room)
    play_and_settle(room, SCORES[::-1])
    manage(room, "対戦履歴")
    assert room.talk.labels == ["第1回", "第2回", "第3回", "まとめて精算"]
    room.talk.tap(room.users[0], "まとめて精算")
    room.talk.tap(room.users[0], "第1回")
    room.talk.tap(room.users[0], "第2回")
    room.talk.tap(room.users[0], "第3回")
    room.talk.tap(room.users[0], "✓第2回")
    text = room.talk.tap(room.users[0], "合計を見る(2件選択中)")
    assert "選択した2件の対戦の合計" in text
    assert "東田: +100pt" in text
    assert "北村: +100pt" in text
    assert len(matches(room, "settled")) == 3


# ─── 場代 ──────────────────────────────────────────────

def test_badai_flow(room):
    set_rule(room, "レート", "点1")
    play_and_settle(room)
    badai = room.talk.button("場代を入力")

    room.talk.press(room.users[0], badai)
    assert room.talk.labels == ["中断する", "個人ごとの食事代を分ける"]
    assert room.talk.say(room.users[0], "五千").startswith("場代は自然数で入力してください。")
    assert "個人ごとの食事代を分ける" in room.talk.labels
    text = room.talk.say(room.users[0], "5000")
    assert "場代: 5000pt(1250pt×4人)" in text
    assert "東田: -750pt" in text
    assert mode(room) == "wait"

    room.talk.press(room.users[0], badai)
    room.talk.tap(room.users[0], "中断する")
    assert mode(room) == "wait"
    assert "東田: -750pt" in room.talk.say(room.users[0], "_badai 5000")

    start_input(room)
    room.talk.say(room.users[0], "40000")
    assert "場代を入力できません" in room.talk.press(room.users[0], badai)
    assert "東田: 40000\n南野: 30000" in room.talk.say(room.users[1], "30000")


# ─── Botを友だち追加していない参加者 ──────────────────────────────

@pytest.fixture
def mixed_room(line):
    """北村だけ、Botを友だち追加していないグループ。"""
    users = [line.follow(name) for name in NAMES[:3]] + [line.stranger(NAMES[3])]
    return SimpleNamespace(line=line, talk=line.invite("金曜会"), users=users)


def _saved_name(user_id):
    return user_repository.find_one_by_line_user_id(user_id).line_user_name


def _open_user_picker(room):
    manage(room, "成績推移")
    room.talk.tap(room.users[0], "ユーザを選ぶ")
    return room.talk.labels


def test_name_of_a_non_friend_is_saved_and_shown(mixed_room, monkeypatch):
    drawn = []
    draw = graph_service.create_users_point_plot_graph_url

    def spy(line_id_name_dict, **kwargs):
        drawn.append(sorted(line_id_name_dict.values()))
        return draw(line_id_name_dict=line_id_name_dict, **kwargs)

    monkeypatch.setattr(graph_service, "create_users_point_plot_graph_url", spy)

    assert "北村: 0pt (-40)" in play_and_settle(mixed_room)
    assert _saved_name(mixed_room.users[3]) == "北村"
    assert drawn == [sorted(NAMES)]
    assert "北村" in _open_user_picker(mixed_room)
    # 素点一覧の貼り付けでも特定できる
    assert "北村: -40 (-40)" in mixed_room.talk.say(mixed_room.users[0], _points(*SCORES))


@pytest.mark.parametrize("empty", ["", None])
def test_empty_name_is_filled_when_the_member_plays_again(mixed_room, empty):
    member = mixed_room.users[3]
    user_repository.create(User(line_user_id=member, line_user_name=empty))

    play_and_settle(mixed_room)

    assert _saved_name(member) == "北村"
    assert len(user_repository.find({"line_user_id": member})) == 1


def test_empty_name_is_filled_when_the_member_follows(line):
    user_id = line.stranger("北村")
    user_repository.create(User(line_user_id=user_id, line_user_name=""))
    line.not_friends.clear()

    reply = line.direct(user_id).send(user_id, {"type": "follow", "follow": {"isUnblocked": False}})

    assert "北村 さん" in reply
    assert _saved_name(user_id) == "北村"


def test_unavailable_name_does_not_block_replies(mixed_room, monkeypatch):
    from messaging_api_setting import line_bot_api

    monkeypatch.setattr(line_bot_api, "get_group_member_profile", mixed_room.line.get_profile)

    assert "友達未登録: 0pt (-40)" in play_and_settle(mixed_room)
    assert "友達未登録" in _open_user_picker(mixed_room)


# 食事代を先に各自で入力してから、会計の合計を入力する。
def test_badai_food_self_proxy_correction_and_settlement(room):
    set_rule(room, "レート", "点1")
    play_and_settle(room)
    room.talk.tap(room.users[0], "場代を入力")
    room.talk.tap(room.users[0], "個人ごとの食事代を分ける")
    room.talk.say(room.users[0], "600")
    room.talk.say(room.users[1], "400")
    room.talk.say(room.users[0], "@南野 500", mention=room.users[1])
    assert "南野: 500pt" in room.talk.text
    room.talk.say(room.users[0], "@南野", mention=room.users[1])
    assert "南野: 500pt" not in room.talk.text
    room.talk.say(room.users[0], "@南野 400", mention=room.users[1])
    room.talk.tap(room.users[0], "合計額を入力")
    text = room.talk.say(room.users[0], "5000")
    assert "場代: 4000pt(1000pt×4人)" in text
    assert "東田: -1100pt (食事代600ptを含む)" in text
    assert "南野: -1300pt (食事代400ptを含む)" in text
    assert "西川: -1200pt" in text
    assert "北村: -1400pt" in text
    assert mode(room) == "wait"


def test_result_menu_targets_the_registered_match_and_hanchan(room):
    start_input(room)
    enter(room)
    first = matches(room)[0]
    next_button = room.talk.button("次の半荘を入力")
    progress_button = room.talk.button("途中経過を確認")
    edit_button = room.talk.button("登録した半荘を修正(Web)")
    finish_button = room.talk.button("精算")
    hanchan = hanchan_repository.find({"match_id": first._id})[0]
    group = group_service.find_one_by_line_group_id(room.talk.group_id)
    assert edit_button.uri.endswith(f"/groups/{group._id}/matches/{first._id}?edit_hanchan={hanchan._id}")
    new_match(room)
    enter(room, SCORES[::-1])
    second = matches(room)[1]
    assert "東田: +50" in room.talk.press(room.users[0], progress_button)
    assert "第2回戦" in room.talk.press(room.users[0], next_button)
    assert group_service.find_one_by_line_group_id(room.talk.group_id).current_input_match_id == first._id
    enter(room)
    room.talk.press(room.users[0], finish_button)
    assert room.talk.button("はい").data == f"_finish_select?to={first._id}"
    room.talk.tap(room.users[0], "はい")
    assert matches(room)[0].status == "settled"
    assert matches(room)[1]._id == second._id
    assert matches(room)[1].status == "open"
    assert "見つかりません" in room.talk.press(room.users[0], finish_button)
    assert "見つかりません" in room.talk.press(room.users[0], next_button)
    assert "見つかりません" in room.talk.press(room.users[0], progress_button)
