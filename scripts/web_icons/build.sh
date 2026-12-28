#!/bin/sh
# frontend/public の apple-touch-icon.png と ogp.png を、この場所の SVG から作り直す。
# 必要なもの: rsvg-convert（brew install librsvg）、日本語フォント
set -eu
cd "$(dirname "$0")"
OUT=../../frontend/public
rsvg-convert -w 180 -h 180 apple-touch-icon.svg -o "$OUT/apple-touch-icon.png"
rsvg-convert -w 1200 -h 630 ogp.svg -o "$OUT/ogp.png"
