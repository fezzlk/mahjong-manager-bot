"""React の画面と、frontend/public のファイルを返す。"""

import re
from pathlib import Path

from flask import Flask, send_from_directory

# frontend/src/App.tsx の Route の path と同じ一覧。
SPA_ROUTES = (
    "/",
    "/login",
    "/privacy",
    "/terms",
    "/groups",
    "/groups/:id",
    "/groups/:id/matches",
    "/groups/:id/matches/:matchId",
    "/groups/:id/ranking",
    "/groups/:id/stats",
    "/players/:id",
    "/settings",
)
_ROUTE_PATTERN = re.compile(
    "|".join(re.sub(r":\w+", "[^/]+", route) for route in SPA_ROUTES),
)


def is_spa_route(path: str) -> bool:
    return _ROUTE_PATTERN.fullmatch("/" + path.strip("/")) is not None


def register_spa(app: Flask, dist: Path) -> None:
    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def serve_spa(path: str):
        """画面の URL には index.html を、実在するファイルにはそのファイルを返す。

        どちらでもない URL は、React の「ページが見つかりません」を 404 で返す。
        """
        if not (dist / "index.html").exists():
            return "Frontend not built. Run: cd frontend && npm run build", 404
        if is_spa_route(path):
            return send_from_directory(dist, "index.html")
        # index.html は画面の URL からだけ返す。ファイルの有無は dist の直下だけを見る
        if "/" not in path and path != "index.html" and (dist / path).is_file():
            return send_from_directory(dist, path)
        return send_from_directory(dist, "index.html"), 404
