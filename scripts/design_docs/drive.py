"""架空の会話を本物の Bot に流し、返信と Web API の応答を書き出す(generate.sh がコンテナ内で実行)。"""

import json
import random
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import line_chat
from flask_jwt_extended import create_access_token

import mongo_client as db
import server
from extensions import limiter
from messaging_api_setting import line_bot_api

OUT = Path("/out")
UPLOADS = Path("/app/src/uploads")

limiter.enabled = False
platform = line_chat.LineServer(server.app.test_client())
for method in (
    "reply_message",
    "push_message",
    "get_profile",
    "get_group_member_profile",
    "get_group_summary",
):
    setattr(line_bot_api, method, getattr(platform, method))

# --- 記録 ---
flows = {}
names = {}
recording = None


def flow(key):
    """これ以降のやり取りを key の場面として記録する。None なら記録しない。"""
    global recording  # noqa: PLW0603
    recording = key
    if key:
        flows[key] = []


def record(who, kind, text, messages, **extra):
    if recording is None:
        return
    steps = flows[recording]
    bot = []
    for i, original in enumerate(messages):
        message = original
        if message["type"] == "image":
            name = f"{recording}_{len(steps)}_{i}.png"
            upload = message["originalContentUrl"].split("/uploads/")[1]
            shutil.copy(UPLOADS / upload, OUT / "img" / name)
            message = {
                "type": "image",
                "file": name,
                "quickReply": message.get("quickReply"),
            }
        bot.append(message)
    steps.append({"who": who, "kind": kind, "text": text, "bot": bot, **extra})


def say(talk, user, text, **mention):
    talk.say(user, text, **mention)
    record(names[user], "say", text, talk.last)


def tap(talk, user, label):
    button = talk.button(label)
    talk.press(user, button)
    text = button.display_text or f"({label})"
    record(names[user], "tap", text, talk.last, label=label)


def new_group(number, name):
    group_id = "C" + str(number).rjust(32, "0")
    platform.group_names[group_id] = name
    talk = line_chat.LineTalk(platform, group_id=group_id)
    talk.send(None, {"type": "join"})
    return talk


def follow(name):
    user = f"U{len(names) + 1:032x}"
    platform.names[user] = names[user] = name
    talk = platform.direct(user)
    talk.send(user, {"type": "follow", "follow": {"isUnblocked": False}})
    return user, talk


def send_scores(talk, users, scores):
    for user, score in zip(users, scores):
        say(talk, user, str(score))


# --- 参加と設定 ---
flow("join")
group = new_group(1, "金曜麻雀会")
record("", "event", "Bot をグループに招待", group.last)
flow("follow")
taro, taro_direct = follow("たろう")
record("たろう", "event", "友だち追加", taro_direct.last)
flow(None)
hana, _ = follow("はなこ")
ken, _ = follow("けん")
misa, _ = follow("みさき")
yu, _ = follow("ゆう")
members = [taro, hana, ken, misa]

flow("start")
say(group, taro, "@Mahjong Manager", mention_bot=True)
tap(group, taro, "対戦管理")
tap(group, taro, "設定")
flow("setting")
for item in (
    "設定",
    "レート",
    "点1",
    "チップ",
    "あり(1枚=1点)",
    "順位点",
    "20/10/-10/-20",
    "飛び賞",
    "端数計算方法",
    "その他",
    "人数",
):
    tap(group, taro, item)
flow(None)

# --- 過去の対戦 ---
random.seed(7)
skill = {taro: 900, hana: 700, ken: -1600, misa: 0, yu: 0}


def random_scores(users):
    while True:
        raw = [random.gauss(25000 + skill[u], 13500) for u in users]
        shift = (100000 - sum(raw)) / 4
        scores = [int(round((x + shift) / 100) * 100) for x in raw]
        scores[0] += 100000 - sum(scores)
        if len(set(scores)) == 4 and min(scores) > -9000 and max(scores) < 72000:
            return scores


past_days = [
    (9, 4), (9, 11), (9, 25), (10, 2), (10, 9), (10, 16), (10, 30),
    (11, 6), (11, 13), (11, 20), (12, 4), (12, 11), (12, 18),
]  # fmt: skip
for i, (month, day) in enumerate(past_days):
    players = [taro, hana, yu, misa] if i in (3, 8) else members
    for _ in range(random.choice([3, 4, 4, 5])):
        scores = random_scores(players)
        say(group, players[0], "_input")
        send_scores(group, players, scores)
        if min(scores) < 0:
            winner = players[scores.index(max(scores))]
            tap(group, players[0], names[winner])
    chips = [random.randint(-4, 4) for _ in range(3)]
    say(group, players[0], "_finish")
    send_scores(group, players, [*chips, -sum(chips)])
    say(group, players[0], "_chip_ok")
    match = db.matches_collection.find_one(sort=[("_id", -1)])
    held_at = datetime(2026, month, day, 11, 0)
    db.matches_collection.update_one(
        {"_id": match["_id"]},
        {
            "$set": {
                "created_at": held_at,
                "updated_at": held_at,
                "name": f"{month}/{day}",
            },
        },
    )
    hanchans = db.hanchans_collection.find({"match_id": match["_id"]}).sort("_id", 1)
    for n, hanchan in enumerate(list(hanchans), 1):
        db.hanchans_collection.update_one(
            {"_id": hanchan["_id"]},
            {"$set": {"created_at": held_at + timedelta(minutes=45 * n)}},
        )

# --- 点数の入力 ---
round_1 = [42300, 28100, 19600, 10000]
round_2 = [22400, 38700, 7700, 31200]
round_3 = [30900, 21400, -3500, 51200]
flow("input")
tap(group, taro, "結果を入力")
send_scores(group, members[:2], round_1)
say(group, hana, "@けん 19600", mention=ken)
say(group, misa, "10000")
flow("input_errors")
tap(group, taro, "次の半荘を入力")
tap(group, taro, "結果を入力")
say(group, taro, "2万")
send_scores(group, members[:3], round_2)
say(group, misa, "31000")
say(group, misa, "22400")
say(group, misa, "31200")
flow("tobi")
tap(group, taro, "次の半荘を入力")
send_scores(group, members, round_3)
tap(group, taro, "みさき")
flow("cancel")
tap(group, taro, "次の半荘を入力")
tap(group, taro, "中断する")
flow("active")
tap(group, taro, "対戦管理")
tap(group, taro, "途中経過を確認")
flow("del_hanchan")
tap(group, taro, "第3回を削除")
flow("paste")
say(group, taro, "たろう: 30900\nはなこ: 21400\nけん: -3500\nみさき: 51200")
tap(group, taro, "みさき")

# --- 精算と対戦履歴 ---
flow("finish")
tap(group, taro, "精算")
tap(group, taro, "はい")
send_scores(group, members, (3, -1, -3, 2))
tap(group, taro, "入力完了")
say(group, ken, "-4")
tap(group, taro, "入力完了")
flow("badai")
tap(group, taro, "場代を入力")
tap(group, taro, "個人ごとの食事代を分ける")
say(group, taro, "600")
say(group, hana, "400")
tap(group, taro, "合計額を入力")
say(group, taro, "5千円")
say(group, taro, "5000")
flow("newmatch")
tap(group, taro, "対戦管理")
tap(group, taro, "新しい対戦を始める")
flow("matches")
tap(group, taro, "対戦履歴")
tap(group, taro, "第14回")
flow("delete_match")
tap(group, taro, "この対戦を削除")
tap(group, taro, "やめる")
flow("sum")
tap(group, taro, "対戦履歴")
tap(group, taro, "まとめて精算")
tap(group, taro, group.labels[0])
tap(group, taro, group.labels[1])
tap(group, taro, next(x for x in group.labels if "合計を見る" in x))

# --- 成績 ---
flow("history")
tap(group, taro, "成績推移")
tap(group, taro, "グループ全員")
tap(group, taro, "全期間")
flow("history_pick")
tap(group, taro, "成績推移")
tap(group, taro, "ユーザを選ぶ")
tap(group, taro, "けん")
tap(group, taro, "たろう")
tap(group, taro, "表示する")
flow("ranking")
tap(group, taro, "累計得点表・順位表")
flow("rank")
tap(group, taro, "個人の順位推移")
flow("rank_detail")
tap(group, taro, "個人の順位分布")
flow("sim")
tap(group, taro, "シミュレーション")
send_scores(group, members, round_1)

# --- 個人チャットのフリー記録 ---
flow("free_rule")
direct = platform.direct(taro)
say(direct, taro, "こんばんは")
tap(direct, taro, "フリー記録")
tap(direct, taro, "ルールを作成")
for value in ("フリー標準", "25000", "30000", "20 10 -10 -20"):
    say(direct, taro, value)
tap(direct, taro, "五捨六入")
say(direct, taro, "0")
tap(direct, taro, "ルールを保存")
flow("free_record")
tap(direct, taro, "戦績を登録")
tap(direct, taro, "フリー標準")
for score in (40000, 30000, 20000, 10000):
    say(direct, taro, str(score))
say(direct, taro, "駅前のお店")
tap(direct, taro, "登録する")
flow("free_stats")
tap(direct, taro, "個人成績")
tap(direct, taro, "フリーのみ")
tap(direct, taro, "セットのみ")
tap(direct, taro, "全体")
flow("free_history")
say(direct, taro, "フリー")
tap(direct, taro, "フリー記録")
tap(direct, taro, "フリー履歴")
tap(direct, taro, "1. 取り消す")
tap(direct, taro, "中断する")

# --- Web が使う API の応答。以降の操作でデータが変わる前に取る ---
now = datetime.now()
web_user = db.web_users_collection.insert_one(
    {
        "name": "たろう",
        "linked_line_user_id": taro,
        "created_at": now,
        "updated_at": now,
    },
).inserted_id
with server.app.app_context():
    token = create_access_token(
        identity=str(web_user),
        expires_delta=timedelta(days=3650),
    )
auth = {"Authorization": f"Bearer {token}"}
api = {}
api_headers = {}


def fetch(path, query=None):
    response = platform.client.get(f"/api/v1{path}", headers=auth, query_string=query)
    assert response.status_code == 200, (path, response.status_code)
    api[path] = response.get_json()
    cursor = response.headers.get("X-Next-Cursor")
    api_headers[path] = {"X-Next-Cursor": cursor} if cursor else {}
    return api[path]


web_group = fetch("/groups")[0]["id"]
fetch("/me")
fetch("/users/me/stats")
for kind in ("all", "set", "free"):
    fetch(f"/users/me/stats?kind={kind}")
for suffix in ("", "/ranking", "/stats", "/matches"):
    fetch(f"/groups/{web_group}{suffix}", {"limit": 20} if suffix == "/matches" else None)
latest_match = api[f"/groups/{web_group}/matches"][0]["id"]
fetch(f"/matches/{latest_match}")
(OUT / "api.json").write_text(
    json.dumps({"token": token, "group": web_group, "api": api, "api_headers": api_headers}, ensure_ascii=False),
)

# --- Web で直したあとのお知らせ ---
flow("web_edit")
response = platform.client.put(
    f"/api/v1/matches/{latest_match}/chips",
    headers=auth,
    json={"chip_scores": dict(zip(members, (3, -1, -4, 2)))},
)
assert response.status_code == 200, response.get_data(as_text=True)
record("", "event", "Web でチップを修正", [])
say(group, taro, "@Mahjong Manager", mention_bot=True)

# --- 再オープンと、2つの対戦の並行 ---
flow("reopen")
tap(group, taro, "対戦履歴")
tap(group, taro, "第14回")
tap(group, taro, "この対戦を再オープン")
flow(None)
tap(group, taro, "新しい対戦を始める")
tap(group, taro, "作成する")
send_scores(group, members, round_2)
flow("two_open")
tap(group, taro, "結果を入力")
tap(group, taro, "精算")
say(group, taro, "_active_match")
flow("tie")
tap(group, taro, "結果を入力")
tap(group, taro, group.labels[0])
send_scores(group, members, (30000, 30000, 20000, 20000))
say(group, yu, "1000")
say(group, taro, "@ゆう", mention=yu)
tap(group, taro, "中断する")

# --- 2つ目のグループ、個人チャット、統合 ---
flow(None)
other = new_group(2, "大学OB麻雀部")
for user in members:
    say(other, user, "_start")
say(other, taro, "_input")
send_scores(other, members, (33000, 18200, 27500, 21300))
say(other, taro, "_finish")
flow("p_history")
direct = platform.direct(taro)
say(direct, taro, "_history")
tap(direct, taro, "金曜麻雀会")
flow("migrate")
say(other, taro, "_setting")
tap(other, taro, "他グループへ統合")
destination = other.labels[0]
tap(other, taro, destination)
db.matches_collection.update_many({"status": "open"}, {"$set": {"status": "settled"}})
db.groups_collection.update_many(
    {},
    {"$set": {"active_match_id": None, "mode": "wait"}},
)
flow("p_migrate")
say(direct, taro, "_personal_migrate")
tap(direct, taro, direct.labels[0])
flow("migrate_ok")
say(other, taro, "_setting")
tap(other, taro, "他グループへ統合")
tap(other, taro, destination)
for key, text in (
    ("p_text", "こんばんは"),
    ("p_unknown", "_foo"),
    ("p_help", "_help"),
    ("p_fortune", "_fortune"),
    ("p_yaku", "_fortune_yaku"),
):
    flow(key)
    say(direct, taro, text)

(OUT / "flows.json").write_text(json.dumps(flows, ensure_ascii=False, default=str))
print(f"{len(flows)} 場面、API {len(api)} 件")
