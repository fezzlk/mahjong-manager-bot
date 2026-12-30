"""集計が遅い・失敗する場合も、基本情報とナビゲーションを使える。"""

import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from flask_jwt_extended import create_access_token
from playwright.sync_api import expect

import server
from domain_model.entities.group import Group
from domain_model.entities.match import Match
from domain_model.entities.user import User
from domain_model.entities.user_group import UserGroup
from domain_model.entities.web_user import WebUser
from extensions import limiter
from mongo_client import hanchans_collection
from repositories import (
    group_repository,
    match_repository,
    user_group_repository,
    user_repository,
    web_user_repository,
)


@pytest.fixture
def browser_group(page, live_server_url, monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)
    user = user_repository.create(User(line_user_id="performance-user", line_user_name="検証太郎"))
    web_user = web_user_repository.create(WebUser(
        user_code="performance@example.com", name="検証太郎", linked_line_user_id=user.line_user_id,
    ))
    group = group_repository.create(Group(line_group_id="performance-group", group_name="速度確認会"))
    user_group_repository.create(UserGroup(line_user_id=user.line_user_id, line_group_id=group.line_group_id))
    match_repository.create(Match(line_group_id=group.line_group_id))
    with server.app.app_context():
        token = create_access_token(identity=str(web_user._id))
    page.add_init_script(f"localStorage.setItem('mahjong_access_token', {json.dumps(token)})")
    page.route("**/api/v1/auth/exchange", lambda route: route.fulfill(status=204, body=""))
    return page, live_server_url, group


def test_group_navigation_does_not_wait_for_ranking(browser_group):
    page, base, group = browser_group
    pending = []
    def hold(route):
        pending.append(route)
    page.route("**/api/v1/groups/*/ranking", hold)
    page.goto(f"{base}/groups/{group._id}", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="速度確認会")).to_be_visible()
    expect(page.get_by_role("status")).to_contain_text("ランキングを読み込み中")
    page.get_by_role("link", name="対局履歴", exact=True).click()
    expect(page.get_by_role("heading", name="対局履歴")).to_be_visible()
    assert pending


def test_ranking_failure_has_local_retry(browser_group):
    page, base, group = browser_group
    pattern = "**/api/v1/groups/*/ranking"
    page.route(pattern, lambda route: route.fulfill(status=503, json={"error": "temporarily unavailable"}))
    page.goto(f"{base}/groups/{group._id}")
    expect(page.get_by_role("heading", name="速度確認会")).to_be_visible()
    expect(page.get_by_role("alert")).to_contain_text("ランキングを読み込めませんでした")
    page.unroute(pattern)
    page.get_by_role("button", name="再試行").click()
    expect(page.get_by_role("alert")).to_have_count(0)


def test_player_identity_does_not_wait_for_stats(browser_group):
    page, base, _ = browser_group
    pending = []
    def hold(route):
        pending.append(route)
    page.route("**/api/v1/users/me/stats*", hold)
    page.goto(f"{base}/players/me", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="検証太郎")).to_be_visible()
    expect(page.get_by_role("status")).to_contain_text("成績を読み込み中")
    assert pending


def test_match_pages_show_twenty_and_navigate_both_ways(browser_group):
    page, base, group = browser_group
    for _ in range(44):
        match_repository.create(Match(line_group_id=group.line_group_id))
    requests = []
    endpoint = f"/api/v1/groups/{group._id}/matches"
    page.on("request", lambda request: requests.append(request.url) if endpoint in request.url else None)
    page.goto(f"{base}/groups/{group._id}/matches")
    links = page.locator('main a[href*="/matches/"]')
    expect(links).to_have_count(20)
    previous = page.get_by_role("button", name="前へ", exact=True)
    next_page = page.get_by_role("button", name="次へ", exact=True)
    expect(previous).to_be_disabled()
    expect(next_page).to_be_enabled()
    first = {links.nth(i).get_attribute("href") for i in range(20)}
    next_page.click()
    expect(page.get_by_text("2ページ", exact=True)).to_be_visible()
    expect(links).to_have_count(20)
    second = {links.nth(i).get_attribute("href") for i in range(20)}
    assert first.isdisjoint(second)
    next_page.click()
    expect(page.get_by_text("3ページ", exact=True)).to_be_visible()
    expect(links).to_have_count(5)
    expect(next_page).to_be_disabled()
    previous.click()
    expect(page.get_by_text("2ページ", exact=True)).to_be_visible()
    expect(links).to_have_count(20)
    previous.click()
    expect(page.get_by_text("1ページ", exact=True)).to_be_visible()
    expect(links).to_have_count(20)
    assert {links.nth(i).get_attribute("href") for i in range(20)} == first
    assert all(parse_qs(urlsplit(url).query)["limit"] == ["20"] for url in requests)
    assert any("cursor" in parse_qs(urlsplit(url).query) for url in requests)


def test_failed_next_page_can_retry_or_return(browser_group):
    page, base, group = browser_group
    for _ in range(21):
        match_repository.create(Match(line_group_id=group.line_group_id))
    pattern = "**/api/v1/groups/*/matches?*"
    def fail_next(route):
        if "cursor" in parse_qs(urlsplit(route.request.url).query):
            route.fulfill(status=503, json={"error": "unavailable"})
        else:
            route.continue_()
    page.route(pattern, fail_next)
    page.goto(f"{base}/groups/{group._id}/matches")
    page.get_by_role("button", name="次へ", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("対局履歴を読み込めませんでした")
    expect(page.get_by_role("button", name="前へ", exact=True)).to_be_enabled()
    page.unroute(pattern)
    page.get_by_role("button", name="再試行").click()
    expect(page.locator('main a[href*="/matches/"]')).to_have_count(2)
    expect(page.get_by_role("alert")).to_have_count(0)
    page.get_by_role("button", name="前へ", exact=True).click()
    expect(page.locator('main a[href*="/matches/"]')).to_have_count(20)


@pytest.mark.parametrize("target", ["group", "personal"])
def test_large_graph_explains_sampling_and_retains_all_totals(browser_group, target):
    page, base, group = browser_group
    match = match_repository.find({"line_group_id": group.line_group_id})[0]
    hanchans_collection.insert_many([
        {
            "line_group_id": group.line_group_id, "match_id": match._id,
            "converted_scores": {"performance-user": 50},
            "results": [{"line_user_id": "performance-user", "point": 40000, "rank": 1}],
            "created_at": datetime(2020, 1, 1) + timedelta(days=i),
        }
        for i in range(601)
    ])
    path = f"/groups/{group._id}/stats" if target == "group" else "/players/me"
    page.goto(base + path)
    expect(page.get_by_text("全601半荘の推移を500点で表示しています。", exact=True)).to_be_visible()
    if target == "personal":
        expect(page.get_by_text("601", exact=True)).to_be_visible()
        expect(page.get_by_text("+30050.0", exact=True)).to_be_visible()
