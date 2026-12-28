"""すべての応答に、ブラウザ向けの安全のためのヘッダーを付ける。"""

from flask import Flask, Response, request

_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    # ほかのサイトの枠の中に表示させない（クリックの乗っ取りを防ぐ）
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}
# 180日。サブドメインは別のサービスなので含めない
_HSTS = "max-age=15552000"


def register_security_headers(app: Flask) -> None:
    @app.after_request
    def add_security_headers(response: Response) -> Response:
        for name, value in _HEADERS.items():
            response.headers.setdefault(name, value)
        if request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", _HSTS)
        return response
