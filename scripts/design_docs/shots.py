"""ビルド済みの Web に、記録した API の応答を返して全画面を撮る。

使い方: python3 shots.py <作業フォルダ>
"""

import json
import mimetypes
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

WORK = Path(sys.argv[1])
DIST = WORK / "dist"
OUT = WORK / "web"
OUT.mkdir(exist_ok=True)
ORIGIN = "https://app.test"

data = json.loads((WORK / "api.json").read_text())
api = data["api"]
group = f"/groups/{data['group']}"
match = f"{group}/matches/{api[group + '/matches'][0]['id']}"
empty = set()
problems = []


def respond(route):
    url = urlparse(route.request.url)
    if url.hostname != "app.test":
        route.abort()
        return
    if url.path.startswith("/api/v1"):
        path = url.path[len("/api/v1") :]
        if path == "/users/me/stats" and url.query:
            path += "?" + url.query
        if path == "/auth/exchange":
            route.fulfill(status=204, body="")
        elif path in empty:
            route.fulfill(json=[])
        elif path in api:
            route.fulfill(json=api[path], headers=data.get("api_headers", {}).get(path, {}))
        else:
            problems.append(f"記録していない API: {path}")
            route.fulfill(status=404, json={"error": "Not found"})
        return
    file = DIST / url.path.lstrip("/")
    if not file.is_file():
        file = DIST / "index.html"
    kind = mimetypes.guess_type(file.name)[0] or "text/html"
    route.fulfill(body=file.read_bytes(), content_type=kind)


def open_page(browser, width, height, *, login=True):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2,
        locale="ja-JP",
        timezone_id="Asia/Tokyo",
        reduced_motion="reduce",
    )
    if login:
        token = json.dumps(data["token"])
        context.add_init_script(f"localStorage.setItem('mahjong_access_token',{token})")
    context.route("**/*", respond)
    page = context.new_page()
    page.set_default_timeout(8000)
    page.on("pageerror", lambda error: problems.append(f"画面のエラー: {error}"))
    return page


def shoot(page, path, name, *, whole=True, click=None):
    size = dict(page.viewport_size)
    page.goto(ORIGIN + path)
    page.wait_for_load_state("networkidle")
    # グラフは描き終わるまで動く
    page.wait_for_timeout(1700 if name in ("stats", "player") else 250)
    if urlparse(page.url).path != path:
        problems.append(f"{path} を開くと {page.url} へ移った")
    if whole:
        height = page.evaluate(
            "Math.max(document.documentElement.scrollHeight,"
            "...[...document.querySelectorAll('main')].map(m => m.scrollHeight))",
        )
        if height > size["height"]:
            page.set_viewport_size({**size, "height": min(height, 1500)})
            page.wait_for_timeout(300)
    if click is not None:
        page.locator("main button").nth(click).click()
        page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / f"{name}.png"))
    page.set_viewport_size(size)


with sync_playwright() as playwright:
    chromium = playwright.chromium.launch()
    guest = open_page(chromium, 390, 720, login=False)
    shoot(guest, "/login", "login")
    shoot(guest, "/privacy", "privacy", whole=False)
    shoot(guest, "/terms", "terms", whole=False)
    shoot(guest, "/no-such-page", "notfound", whole=False)

    phone = open_page(chromium, 390, 720)
    shoot(phone, "/", "dashboard")
    shoot(phone, "/groups", "groups")
    shoot(phone, group, "group")
    shoot(phone, f"{group}/matches", "matches")
    shoot(phone, match, "match")
    # 対戦詳細のボタンは、対戦削除・チップ修正・半荘ごとの(素点修正・削除)の順に並ぶ
    last = phone.locator("main button").count() - 1
    shoot(phone, match, "modal_match_delete", whole=False, click=0)
    shoot(phone, match, "modal_chip", whole=False, click=1)
    shoot(phone, match, "modal_score", whole=False, click=last - 1)
    shoot(phone, match, "modal_hanchan_delete", whole=False, click=last)
    shoot(phone, f"{group}/ranking", "ranking")
    shoot(phone, f"{group}/stats", "stats")
    shoot(phone, "/players/me", "player")
    shoot(phone, "/settings", "settings")
    empty.update({"/groups", f"{group}/matches"})
    shoot(phone, "/", "dashboard_empty")
    shoot(phone, f"{group}/matches", "matches_empty")
    empty.clear()

    shoot(open_page(chromium, 1200, 760), group, "pc_group", whole=False)
    chromium.close()

if problems:
    sys.exit("\n".join(problems))
print(f"{len(list(OUT.glob('*.png')))} 画面")
