"""Playwright E2E テスト: React の Web 画面。

LINEのトーク(tests/line_chat.py)で作った対戦をブラウザで表示・修正し、
LINE側の表示にも反映されることまで確かめる。
事前に `cd frontend && npm ci && npm run build` が必要。
"""
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from flask_jwt_extended import create_access_token
from playwright.sync_api import expect

import server
from domain_model.entities.web_user import WebUser
from repositories import web_user_repository

pytestmark = pytest.mark.skipif(
    not (Path(__file__).parents[3] / "frontend/dist/index.html").exists(),
    reason="frontend/dist がありません。frontend をビルドしてください",
)

NAMES = ["東田", "南野", "西川", "北村"]
SCORES = [40000, 30000, 20000, 10000]


@pytest.fixture
def room(line):
    """点1・チップありで、1半荘を精算済み(東田+3枚・南野-3枚)のグループ。"""
    users = [line.follow(name) for name in NAMES]
    talk = line.invite("金曜会")
    talk.say(users[0], "_update_config レート 1")
    talk.say(users[0], "_update_config チップ 1")
    room = SimpleNamespace(line=line, talk=talk, users=users)
    play(room)
    talk.say(users[0], "_finish")
    talk.say(users[0], "3")
    talk.say(users[1], "-3")
    assert "東田: 530pt" in talk.tap(users[0], "入力完了")
    return room


def play(room, scores=SCORES):
    room.talk.say(room.users[0], "_input")
    for user, score in zip(room.users, scores):
        text = room.talk.say(user, str(score))
    return text


@pytest.fixture
def web(page, live_server_url, line):
    """ブラウザ。画面のエラーとAPIの失敗を記録し、想定外のものがあれば失敗させる。"""
    problems = []
    page.set_default_timeout(5000)
    page.on("pageerror", lambda e: problems.append(f"画面エラー: {e}"))
    page.on(
        "response",
        lambda r: problems.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 else None,
    )
    browser = SimpleNamespace(page=page, url=live_server_url, problems=problems)
    yield browser
    assert problems == []


def login(web, line_user_id=None, name="Web太郎"):
    """LINEログインのコールバック直後と同じ状態(短命のCookie)から画面を開く。"""
    user = web_user_repository.create(WebUser(
        user_code=f"line:{name}", name=name, linked_line_user_id=line_user_id,
    ))
    with server.app.app_context():
        token = create_access_token(identity=str(user._id))
    web.page.context.add_cookies([
        {"name": "pending_token", "value": token, "url": web.url, "httpOnly": True},
    ])
    web.page.goto(web.url)
    expect(heading(web, "ダッシュボード")).to_be_visible()


def heading(web, name):
    return web.page.get_by_role("heading", name=name, exact=True)


def open_match(web, group="金曜会"):
    web.page.goto(web.url)
    web.page.get_by_role("link", name=group).click()
    web.page.get_by_role("link", name="対局履歴").click()
    web.page.get_by_role("link", name="半荘").first.click()
    expect(web.page.get_by_text("1半荘目")).to_be_visible()


def hanchan_button(web, index, label):
    header = web.page.get_by_text(f"{index}半荘目").locator("xpath=..")
    return header.get_by_role("button").nth({"修正": 0, "削除": 1}[label])


def modal(web, title):
    return heading(web, title).locator("xpath=..")


def field(dialog, name):
    return dialog.locator("label", has_text=name).locator("xpath=..").locator("input")


def row(web, name):
    return web.page.get_by_role("row").filter(has_text=name)


# ─── ログイン ──────────────────────────────────────────────

@pytest.mark.parametrize("path", ["/", "/groups", "/players/me", "/settings"])
def test_pages_require_login(web, path):
    web.page.goto(web.url + path)
    expect(web.page).to_have_url(web.url + "/login")
    expect(web.page.get_by_role("link", name="LINE でログイン")).to_be_visible()


def test_login_button_links_directly_to_line(web):
    web.page.route("https://access.line.me/**", lambda r: r.fulfill(body="LINE"))
    web.page.goto(web.url + "/login")
    button = web.page.get_by_role("link", name="LINE でログイン")
    expect(button).to_have_attribute("href", re.compile(r"^https://access\.line\.me/oauth2/v2\.1/authorize\?"))
    button.click()
    expect(web.page).to_have_url(re.compile(r"^https://access\.line\.me/"))


def test_login_button_works_without_line_url(web):
    web.page.route("**/auth/line/url", lambda r: r.abort())
    web.page.goto(web.url + "/login")
    expect(web.page.get_by_role("link", name="LINE でログイン")).to_have_attribute("href", "/auth/line/login")


def test_failed_login_guides_to_web_login(web):
    web.page.goto(web.url + "/auth/line/authorize?code=x&state=x")
    expect(web.page).to_have_url(web.url + "/login?error=line")
    expect(web.page.get_by_role("alert")).to_contain_text("ログインできませんでした")
    expect(web.page.get_by_role("link", name="メールアドレスか QR コードでログイン")).to_have_attribute(
        "href", "/auth/line/login?web=1",
    )


def test_login_is_kept_after_reload_and_cleared_by_logout(web, room):
    login(web, room.users[0])
    assert not [c for c in web.page.context.cookies() if c["name"] == "pending_token"]
    web.page.reload()
    expect(web.page.get_by_role("link", name="金曜会")).to_contain_text("4 人のメンバー")

    web.page.get_by_role("link", name="設定").click()
    web.page.get_by_role("main").get_by_role("button", name="ログアウト").click()
    expect(web.page).to_have_url(web.url + "/login")
    web.page.goto(web.url + "/groups")
    expect(web.page).to_have_url(web.url + "/login")


def test_rejected_token_returns_to_login(web, room):
    login(web, room.users[0])
    # 期限は残っているが、サーバーが受け付けないトークン
    web.page.evaluate(
        "localStorage.setItem('mahjong_access_token', 'x.' + btoa('{\"exp\": 9999999999}') + '.x')",
    )
    web.page.goto(web.url + "/groups")
    expect(web.page).to_have_url(web.url + "/login")
    assert web.problems
    assert all(p.startswith(("401", "422")) for p in web.problems)
    web.problems.clear()


@pytest.mark.parametrize(("path", "title"), [
    ("/privacy", "プライバシーポリシー"), ("/terms", "利用規約"),
])
def test_public_pages(web, path, title):
    web.page.goto(web.url + path)
    expect(heading(web, title)).to_be_visible()


@pytest.mark.parametrize("title", ["利用規約", "プライバシーポリシー"])
@pytest.mark.parametrize("start", ["/login", "/settings"])
def test_legal_pages_are_linked(web, room, start, title):
    if start == "/settings":
        login(web, room.users[0])
    web.page.goto(web.url + start)
    web.page.get_by_role("link", name=title).click()
    expect(heading(web, title)).to_be_visible()


# ─── 表示 ──────────────────────────────────────────────

def test_user_without_group(web):
    login(web, None)
    expect(web.page.get_by_text("参加中のグループはありません。")).to_be_visible()
    web.page.get_by_role("link", name="マイページ").click()
    expect(web.page.get_by_text("総局数")).to_be_visible()
    web.page.get_by_role("link", name="設定").click()
    expect(web.page.get_by_text("未連携")).to_be_visible()


def test_unknown_url_shows_not_found_page(web):
    login(web, None)
    web.page.goto(web.url + "/no-such-page")
    expect(heading(web, "ページが見つかりません")).to_be_visible()
    assert web.problems == [f"404 GET {web.url}/no-such-page"]
    web.problems.clear()
    web.page.get_by_role("link", name="トップへ戻る").click()
    expect(heading(web, "ダッシュボード")).to_be_visible()


@pytest.mark.parametrize("width", [375, 1280])
def test_all_pages_show_results(web, room, width):
    web.page.set_viewport_size({"width": width, "height": 800})
    login(web, room.users[0])
    web.page.get_by_role("link", name="グループ", exact=True).click()
    expect(heading(web, "グループ一覧")).to_be_visible()
    web.page.get_by_role("link", name="金曜会").click()
    expect(heading(web, "金曜会")).to_be_visible()
    expect(web.page.get_by_text("+50.0pt")).to_be_visible()

    web.page.get_by_role("link", name="ランキング").first.click()
    for rank, (name, point) in enumerate(zip(NAMES, ["+50.0", "+10.0", "-20.0", "-40.0"]), 1):
        expect(row(web, name)).to_contain_text(point)
        expect(row(web, name).get_by_role("cell").first).to_have_text(str(rank))
    web.page.go_back()

    web.page.get_by_role("link", name="統計").click()
    expect(heading(web, "グループ統計")).to_be_visible()
    for title in ("ポイント推移", "着順分布"):
        expect(heading(web, title).locator("xpath=..").locator("svg.recharts-surface").first).to_be_visible()
    web.page.go_back()

    web.page.get_by_role("link", name="対局履歴").click()
    web.page.get_by_role("link", name="1半荘").click()
    expect(row(web, "東田")).to_contain_text("40,000")
    expect(row(web, "東田")).to_contain_text("+50.0")
    expect(web.page.get_by_text("東田+3")).to_be_visible()

    web.page.get_by_role("link", name="マイページ").click()
    expect(heading(web, "Web太郎")).to_be_visible()
    expect(web.page.get_by_text("合計pt").locator("xpath=..")).to_contain_text("+50.0")
    # 横スクロールが出る画面崩れがない
    assert web.page.evaluate("document.documentElement.scrollWidth") <= width

    web.page.get_by_role("link", name="設定").click()
    expect(web.page.get_by_text("連携済み", exact=True)).to_be_visible()


def test_my_page_can_be_filtered_by_group(web, room):
    other = SimpleNamespace(line=room.line, talk=room.line.invite("土曜会"), users=room.users)
    play(other, SCORES[::-1])
    login(web, room.users[0])
    web.page.get_by_role("link", name="マイページ").click()
    total = web.page.get_by_text("合計pt").locator("xpath=..")
    expect(total).to_contain_text("+10.0")
    web.page.get_by_role("button", name="セットのみ", exact=True).click()
    web.page.get_by_role("button", name="金曜会").click()
    expect(total).to_contain_text("+50.0")
    web.page.get_by_role("button", name="土曜会").click()
    expect(total).to_contain_text("-40.0")



def test_my_page_combines_free_play_and_switches_kind(web, room):
    owner = room.users[0]
    direct = room.line.direct(owner)
    direct.say(owner, "こんにちは")
    direct.tap(owner, "フリー記録")
    direct.tap(owner, "ルールを作成")
    for value in ("フリー標準", "25000", "30000", "20 10 -10 -20"):
        direct.say(owner, value)
    direct.tap(owner, "五捨六入")
    direct.say(owner, "0")
    direct.tap(owner, "ルールを保存")
    direct.tap(owner, "戦績を登録")
    direct.tap(owner, "フリー標準")
    for value in (30000, 40000, 20000, 10000):
        direct.say(owner, str(value))
    direct.tap(owner, "メモなし")
    direct.tap(owner, "登録する")

    login(web, owner)
    web.page.get_by_role("link", name="マイページ").click()
    total = web.page.get_by_text("合計pt").locator("xpath=..")
    count = web.page.get_by_text("総局数").locator("xpath=..")
    expect(total).to_contain_text("+60.0")
    expect(count).to_contain_text("2")
    web.page.get_by_role("button", name="フリーのみ", exact=True).click()
    expect(total).to_contain_text("+10.0")
    expect(count).to_contain_text("1")
    web.page.get_by_role("button", name="セットのみ", exact=True).click()
    expect(total).to_contain_text("+50.0")
    expect(count).to_contain_text("1")
    web.page.get_by_role("button", name="全体", exact=True).click()
    expect(total).to_contain_text("+60.0")
    expect(count).to_contain_text("2")


def test_unfinished_hanchan_is_not_counted(web, room):
    play(room)
    room.talk.say(room.users[0], "_input")
    room.talk.say(room.users[0], "40000")
    login(web, room.users[0])
    web.page.get_by_role("link", name="金曜会").click()
    web.page.get_by_role("link", name="対局履歴").click()
    expect(web.page.get_by_role("link", name="1半荘")).to_have_count(2)


def test_group_of_others_is_not_shown(web, room):
    login(web, room.line.follow("部外者"))
    from repositories import group_repository
    group = group_repository.find({"line_group_id": room.talk.group_id})[0]
    web.page.goto(f"{web.url}/groups/{group._id}/ranking")
    expect(heading(web, "ランキング")).to_be_visible(timeout=10000)
    expect(web.page.get_by_text("東田")).to_have_count(0)
    assert web.problems
    assert all(p.startswith("403") for p in web.problems)
    web.problems.clear()


# ─── 修正・削除 ──────────────────────────────────────────

def test_edit_scores_is_reflected_in_web_and_line(web, room):
    login(web, room.users[0])
    open_match(web)
    hanchan_button(web, 1, "修正").click()
    dialog = modal(web, "素点修正")
    field(dialog, "東田").fill("10000")
    field(dialog, "北村").fill("40000")
    dialog.get_by_role("button", name="更新").click()
    expect(row(web, "北村")).to_contain_text("+50.0")
    expect(row(web, "東田")).to_contain_text("-40.0")
    # 編集のたびには push せず、次の返信の先頭で1回だけ知らせる
    assert room.line.pushes == []
    notice = "[Web] 前回から成績が1件編集されています。"
    assert notice in room.talk.say(room.users[0], "_matches")
    assert notice not in room.talk.say(room.users[0], "_matches")
    text = room.talk.tap(room.users[0], "第1回")
    # -40点+チップ3枚、+50点
    assert "東田: -370pt" in text
    assert "北村: 500pt" in text


def test_ranking_follows_edited_scores(web, room):
    """ランキングを見た後に点数を直しても、再読み込みせずに新しい順位が出る。"""
    login(web, room.users[0])
    web.page.get_by_role("link", name="金曜会").click()
    expect(web.page.get_by_text("+50.0pt")).to_be_visible()
    web.page.get_by_role("link", name="対局履歴").click()
    web.page.get_by_role("link", name="1半荘").click()
    hanchan_button(web, 1, "修正").click()
    dialog = modal(web, "素点修正")
    field(dialog, "東田").fill("10000")
    field(dialog, "北村").fill("40000")
    dialog.get_by_role("button", name="更新").click()
    expect(row(web, "北村")).to_contain_text("+50.0")

    web.page.get_by_role("link", name="グループ", exact=True).click()
    web.page.get_by_role("link", name="金曜会").click()
    web.page.get_by_role("link", name="ランキング").first.click()
    expect(row(web, "北村").get_by_role("cell").first).to_have_text("1")


def test_wrong_total_is_shown_and_not_saved(web, room):
    login(web, room.users[0])
    open_match(web)
    hanchan_button(web, 1, "修正").click()
    dialog = modal(web, "素点修正")
    field(dialog, "東田").fill("50000")
    dialog.get_by_role("button", name="更新").click()
    expect(web.page.get_by_text("素点の合計が不正です: 110000")).to_be_visible()
    dialog.get_by_role("button", name="キャンセル").click()
    expect(row(web, "東田")).to_contain_text("40,000")
    assert [p[:7] for p in web.problems] == ["400 PUT"]
    web.problems.clear()


def test_negative_score_can_be_typed_and_requires_tobashita(web, room):
    login(web, room.users[0])
    open_match(web)
    hanchan_button(web, 1, "修正").click()
    dialog = modal(web, "素点修正")
    for name, score in zip(NAMES, ["60000", "35000", "10000", "-5000"]):
        box = field(dialog, name)
        box.click()
        box.press("ControlOrMeta+a")
        box.press_sequentially(score)
        expect(box).to_have_value(score)
    update = dialog.get_by_role("button", name="更新")
    expect(update).to_be_disabled()
    dialog.get_by_label("飛ばした人").select_option(label="南野")
    update.click()
    expect(row(web, "南野")).to_contain_text("+25.0")
    expect(row(web, "北村")).to_contain_text("-65.0")


def test_edit_chips(web, room):
    login(web, room.users[0])
    open_match(web)
    chip = web.page.get_by_text("チップ", exact=True).locator("xpath=..")
    chip.get_by_role("button").click()
    dialog = modal(web, "チップ修正")
    field(dialog, "東田").fill("5")
    expect(dialog.get_by_text("合計が+2です")).to_be_visible()
    expect(dialog.get_by_role("button", name="更新")).to_be_disabled()
    field(dialog, "南野").fill("-5")
    dialog.get_by_role("button", name="更新").click()
    expect(web.page.get_by_text("東田+5")).to_be_visible()

    room.talk.say(room.users[0], "_matches")
    text = room.talk.tap(room.users[0], "第1回")
    assert "東田: 550pt" in text
    assert "南野: 50pt" in text


def test_delete_hanchan(web, room):
    play(room)
    play(room, SCORES[::-1])
    login(web, room.users[0])
    open_match(web)
    hanchan_button(web, 2, "削除").click()
    modal(web, "半荘削除").get_by_role("button", name="キャンセル").click()
    expect(web.page.get_by_text("2半荘目")).to_be_visible()
    hanchan_button(web, 2, "削除").click()
    modal(web, "半荘削除").get_by_role("button", name="削除", exact=True).click()
    expect(web.page.get_by_text("2半荘目")).to_have_count(0)
    assert "東田: +50 (+50)" in room.talk.say(room.users[0], "_active_match")


def test_deleted_match_disappears_from_list(web, room):
    play(room)
    login(web, room.users[0])
    web.page.get_by_role("link", name="金曜会").click()
    web.page.get_by_role("link", name="対局履歴").click()
    matches = web.page.get_by_role("link", name=re.compile("半荘"))
    expect(matches).to_have_count(2)
    matches.first.click()
    web.page.get_by_role("button", name="対戦削除").click()
    modal(web, "対戦削除").get_by_role("button", name="削除", exact=True).click()
    expect(heading(web, "対局履歴")).to_be_visible()
    expect(matches).to_have_count(1)


def test_line_hanchan_edit_button_opens_the_registered_scores(web, room):
    login(web, room.users[0])
    uri = room.talk.button("登録した半荘を修正(Web)").uri
    link = urlsplit(uri)
    web.page.goto(web.url + link.path + "?" + link.query)
    dialog = modal(web, "素点修正")
    expect(dialog).to_be_visible()
    expect(field(dialog, "東田")).to_have_value("40000")
    field(dialog, "東田").fill("39000")
    field(dialog, "南野").fill("31000")
    dialog.get_by_role("button", name="更新", exact=True).click()
    expect(heading(web, "素点修正")).to_have_count(0)
    expect(row(web, "東田")).to_contain_text("39,000")
    assert "edit_hanchan" not in web.page.url


def test_line_hanchan_edit_link_is_preserved_at_login(web, room):
    uri = room.talk.button("登録した半荘を修正(Web)").uri
    link = urlsplit(uri)
    target = link.path + "?" + link.query
    requested = []
    web.page.on("request", lambda r: requested.append(r.url) if "/auth/line/url?" in r.url else None)
    web.page.goto(web.url + target)
    button = web.page.get_by_role("link", name="LINE でログイン")
    expect(button).to_have_attribute("href", re.compile(r"^https://access\.line\.me/"))
    assert parse_qs(urlsplit(requested[-1]).query)["next"] == [target]
    fallback = web.page.get_by_role("link", name="メールアドレスか QR コードでログイン")
    assert parse_qs(urlsplit(fallback.get_attribute("href")).query)["next"] == [target]
