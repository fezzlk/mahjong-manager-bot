# 画面と応答の設計書を作り直す

`docs/design/index.html` は、本物のコードを架空のデータで動かして作ります。画面や Bot の応答を変えたら、同じ PR で作り直してください。

```bash
scripts/design_docs/generate.sh
```

必要なもの:

- Docker
- `requirements.txt` のパッケージと、Playwright の Chromium が入った Python。venv に入れた場合は、`PYTHON=<venv>/bin/python scripts/design_docs/generate.sh` のように指定する

外へ出られない専用のネットワークで動かし、本番や開発用の DB、LINE には接続しません。日時と乱数を固定しているので、コードが同じなら結果も同じになります。

| 直したいもの | ファイル |
|---|---|
| 画面・応答の説明文、載せる場面 | `content.py` |
| 遷移図・状態遷移図 | `svg.py` |
| Bot に送る会話 | `drive.py` |
| 撮る画面 | `shots.py` |

画面や応答に影響しない変更なら、作り直す代わりに、コミットメッセージに理由を書きます。

```
Design-Docs: none（内部の整理だけで、応答は変わらない）
```
