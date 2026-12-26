#!/bin/sh
# 今のコードから docs/design/ を作り直す。必要なもの: README.md を参照
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(dirname "$(dirname "$HERE")")
PYTHON=${PYTHON:-python3}
IMAGE=mahjong-manager-bot-design-docs
RUN="$IMAGE-$$"
WORK=$(mktemp -d)
mkdir "$WORK/img"
cleanup() {
  docker rm -f "$RUN-mongo" "$RUN-web" >/dev/null 2>&1 || true
  docker network rm "$RUN" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 1' INT TERM

echo "1/4 アプリをビルド"
docker build -q -t "$IMAGE-app" "$ROOT" >/dev/null
docker build -q -t "$IMAGE" - >/dev/null <<DOCKERFILE
FROM $IMAGE-app
RUN apt-get update && apt-get install -y --no-install-recommends faketime && rm -rf /var/lib/apt/lists/*
DOCKERFILE
docker create --name "$RUN-web" "$IMAGE-app" >/dev/null
docker cp -q "$RUN-web:/app/frontend/dist" "$WORK/dist"

echo "2/4 Bot に架空の会話を流す"
# 外へ出られないネットワークで動かす。日時と乱数を固定し、同じコードなら同じ結果にする
docker network create --internal "$RUN" >/dev/null
docker run -d --name "$RUN-mongo" --network "$RUN" --tmpfs /data/db --tmpfs /data/configdb mongo:8.0 >/dev/null
docker run --rm --network "$RUN" \
  -v "$ROOT/tests:/app/tests:ro" -v "$HERE:/design_docs:ro" -v "$WORK:/out" \
  -e PYTHONPATH=/app/src:/app/tests -e PYTHONHASHSEED=0 -e PYTHONWARNINGS=ignore \
  -e DATABASE_URL="mongodb://$RUN-mongo:27017/" -e DATABASE_NAME=design \
  -e FLASK_ENV=development -e SERVER_URL=http://localhost:5000/ \
  -e FLASK_SECRET_KEY=dummy -e JWT_SECRET_KEY=dummy-key-for-generating-design-docs \
  -e YOUR_CHANNEL_ACCESS_TOKEN=dummy -e YOUR_CHANNEL_SECRET=dummy \
  -e SERVER_ADMIN_LINE_USER_ID=dummy -e LINE_LOGIN_CHANNEL_ID=dummy -e LINE_LOGIN_CHANNEL_SECRET=dummy \
  "$IMAGE" sh -c 'mkdir -p src/uploads && FAKETIME_DONT_FAKE_MONOTONIC=1 faketime -f "@2026-12-26 03:00:00" python /design_docs/drive.py' 2>"$WORK/bot.log" ||
  { tail -40 "$WORK/bot.log" >&2; exit 1; }

echo "3/4 Web の画面を撮る"
"$PYTHON" "$HERE/shots.py" "$WORK"

echo "4/4 ページを組み立てる"
"$PYTHON" "$HERE/build.py" "$WORK" "$ROOT/docs/design"
