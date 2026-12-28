"""Web サイトの基本: 画面の URL、公開ファイル、404、安全のためのヘッダー"""
import re
from pathlib import Path

import pytest
from flask import Flask

from security_headers import register_security_headers
from spa import SPA_ROUTES, register_spa

FRONTEND = Path(__file__).parents[2] / "frontend"


@pytest.fixture
def site(tmp_path):
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "robots.txt").write_text("User-agent: *\n")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path.parent / "secret.txt").write_text("secret")
    app = Flask(__name__, static_folder=None)
    register_spa(app, tmp_path)
    register_security_headers(app)
    return app.test_client()


def test_spa_routes_match_react_routes():
    """サーバーと React のページの一覧がずれると、開ける画面が 404 になる"""
    source = (FRONTEND / "src/App.tsx").read_text()
    paths = {p for p in re.findall(r'<Route\s[^>]*?path="([^"]+)"', source) if p != "*"}
    assert re.search(r"<Route\s+index\b", source)
    assert paths | {"/"} == set(SPA_ROUTES)


@pytest.mark.parametrize(
    "path",
    ["/", "/login", "/login/", "/groups/abc", "/groups/a/matches/b", "/players/me", "/login?error=1"],
)
def test_pages_return_app(site, path):
    resp = site.get(path)
    assert resp.status_code == 200
    assert resp.mimetype == "text/html"


@pytest.mark.parametrize(
    ("path", "mimetype"), [("/robots.txt", "text/plain"), ("/favicon.svg", "image/svg+xml")],
)
def test_public_files_are_served(site, path, mimetype):
    resp = site.get(path)
    assert resp.status_code == 200
    assert resp.mimetype == mimetype


@pytest.mark.parametrize(
    "path",
    ["/no-such-page", "/favicon.ico", "/sitemap.xml", "/groups/a/unknown", "/index.html",
     "/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"],
)
def test_unknown_url_returns_app_with_404(site, path):
    """画面側で「ページが見つかりません」を出す"""
    resp = site.get(path)
    assert resp.status_code == 404
    assert b"secret" not in resp.data


def test_security_headers(site):
    resp = site.get("/", base_url="https://example.com")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
    assert resp.headers["Strict-Transport-Security"].startswith("max-age=")
    assert "Strict-Transport-Security" not in site.get("/").headers


def test_app_has_security_headers(client):
    """本物のアプリの API の応答にも付く"""
    assert client.get("/health").headers["X-Content-Type-Options"] == "nosniff"


def test_index_html_names_real_files():
    """index.html が指すアイコンと共有画像が実在する"""
    html = (FRONTEND / "index.html").read_text()
    assert '<html lang="ja">' in html
    names = re.findall(r'<link rel="(?:icon|apple-touch-icon)"[^>]*href="/([^"]+)"', html)
    names += re.findall(r'og:image" content="https://[^/]+/([^"]+)"', html)
    assert len(names) == 3
    for name in names:
        assert (FRONTEND / "public" / name).is_file()
