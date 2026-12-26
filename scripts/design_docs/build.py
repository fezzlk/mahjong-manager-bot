"""記録した会話と画面から docs/design/ のページを組み立てる。

使い方: python3 build.py <作業フォルダ> <出力先>
"""

import json
import re
import shutil
import sys
from html import escape
from pathlib import Path

import svg
from content import FLOWS, PERSONAL, SCREENS
from PIL import Image

WORK = Path(sys.argv[1])
OUT = Path(sys.argv[2])
CSS = (Path(__file__).parent / "style.css").read_text()
flows = json.loads((WORK / "flows.json").read_text())
shutil.rmtree(OUT / "img", ignore_errors=True)
(OUT / "img").mkdir(parents=True)
used = {}


def img(src, name, w, alt, cls=""):
    if name not in used:
        i = Image.open(src).convert("RGB")
        if i.width > w:
            i = i.resize((w, round(i.height * w / i.width)), Image.LANCZOS)
        i.save(OUT / "img" / f"{name}.webp", quality=84, method=6)
        used[name] = i.size
    a, b = used[name]
    return f'<img class="{cls}" src="img/{name}.webp" width="{a}" height="{b}" alt="{escape(alt)}" loading="lazy">'


ALT = {
    "finish": "対戦の半荘ごとの推移グラフ",
    "active": "途中経過の推移グラフ",
    "matches": "対戦の推移グラフ",
    "history": "グループ全員の成績推移グラフ",
    "p_history": "自分の成績推移グラフ",
    "ranking": "累計の成績表",
    "rank": "順位推移のグラフ",
    "rank_detail": "順位分布のグラフ",
}


def nl(t):
    return escape(t.strip()).replace("\n", "<br>")


def btns(a):
    return "".join(f'<span class="b">{escape(x["label"])}</span>' for x in a)


def flat(n, o):
    if isinstance(n, list):
        [flat(c, o) for c in n]
    elif isinstance(n, dict):
        if n.get("type") == "text":
            o.append(("t", n["text"]))
        if n.get("type") == "button":
            o.append(("b", n["action"]["label"]))
        for k in ("header", "hero", "body", "contents", "footer"):
            flat(n.get(k), o)


def msg(m, k):
    t = m["type"]
    q = (m.get("quickReply") or {}).get("items", [])
    if t == "text":
        h = f'<div class="m">{nl(m["text"])}</div>'
    elif t == "image":
        h = (
            '<div class="m im">'
            + img(
                WORK / "img" / m["file"],
                m["file"][:-4],
                560,
                ALT.get(k, "成績のグラフ"),
            )
            + "</div>"
        )
    elif t == "template":
        c = m["template"]
        h = f'<div class="m card"><b>{escape(c["title"])}</b><p>{nl(c["text"])}</p>{btns(c["actions"])}</div>'
    else:
        h = '<div class="car" tabindex="0" role="group" aria-label="カード（横にスクロールできます）">'
        for b in m["contents"]["contents"]:
            o = []
            flat(b, o)
            h += (
                '<div class="m card">'
                + "".join(
                    f"<b>{escape(v)}</b>"
                    if a == "t"
                    else f'<span class="b">{escape(v)}</span>'
                    for a, v in o
                )
                + "</div>"
            )
        h += "</div>"
    if q:
        h += (
            '<div class="qr">'
            + "".join(f"<span>{escape(i['action']['label'])}</span>" for i in q)
            + "</div>"
        )
    return h


def chat(parts, direct=False):
    h = ""
    first = True
    for k, chosen in parts:
        st = flows[k]
        idx = list(range(len(st))) if chosen is None else chosen
        if not first:
            h += '<div class="gap">…</div>'
        prev = None
        for i in idx:
            s = st[i]
            if prev is not None and i != prev + 1:
                h += '<div class="gap">…</div>'
            prev = i
            if s["kind"] == "event":
                h += f'<div class="ev">{escape(s["text"])}</div>'
            else:
                me = s["who"] == "たろう"
                tap = s["text"].startswith("(") and s["kind"] == "tap"
                if tap:
                    h += f'<div class="ev">「{escape(s["label"])}」を押す</div>'
                else:
                    h += (
                        f'<div class="u{" me" if me else ""}">'
                        + ("" if me else f"<small>{escape(s['who'])}</small>")
                        + f"<div>{nl(s['text'])}</div></div>"
                    )
            if s["bot"]:
                h += (
                    '<div class="bot"><small>Mahjong Manager</small>'
                    + "".join(msg(m, k) for m in s["bot"])
                    + "</div>"
                )
            elif s["kind"] != "event":
                h += '<div class="ev">（反応なし）</div>'
        first = False
    c = (
        "chat long"
        if h.count('class="bot') > 4
        or h.count("<br>") + h.count('class="b"') + h.count('class="m') > 45
        or h.count("<img") > 1
        else "chat"
    )
    return f'<div class="{c}">{h}</div>'


def table(head, rows, cls="stack"):
    return (
        f'<table class="{cls}"><thead><tr>'
        + "".join(f'<th scope="col">{escape(h)}</th>' for h in head)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>"
            + "".join(
                f'<td data-l="{escape(head[i])}"><div>{c}</div></td>'
                for i, c in enumerate(r)
            )
            + "</tr>"
            for r in rows
        )
        + "</tbody></table>"
    )


def flow(f, direct=False):
    i, t, d, parts, rows = f
    r = (
        table(["こんなとき", "どうなるか"], [(escape(a), escape(b)) for a, b in rows])
        if rows
        else ""
    )
    return f'<article class="flow" id="{i}"><div class="ft"><h3>{escape(t)}</h3><p>{escape(d)}</p>{r}</div>{chat(parts, direct)}</article>'


def screen(s):
    i, t, path, ims, d, parts, data, err = s
    fig = "".join(
        f'<div class="ph">{img(WORK / "web" / f"{n}.png", n, 585, t + "の画面")}</div>'
        for n in ims
    )
    dl = ""
    if parts:
        dl += (
            "<dt>操作</dt><dd><ul>"
            + "".join(f"<li><b>{escape(a)}</b>：{escape(b)}</li>" for a, b in parts)
            + "</ul></dd>"
        )
    if err:
        dl += f"<dt>{'入力エラー' if i == 'modals' else '空・例外'}</dt><dd>{escape(err)}</dd>"
    if data != "なし":
        dl += f"<dt>データ</dt><dd><code>{escape(data)}</code></dd>"
    p = f"<code>{escape(path)}</code>" if path else ""
    return f'<article class="scr n{len(ims)}" id="s-{i}"><div class="st"><h3>{escape(t)}</h3>{p}<p>{escape(d)}</p><dl>{dl}</dl></div><div class="phs">{fig}</div></article>'


def menu():
    def col(t, items, href):
        return (
            f'<div class="mc"><h4><a href="#{href}">{escape(t)}</a></h4>'
            + "".join(
                (f"<h5>{escape(a)}</h5>" if a else "")
                + "<ul>"
                + "".join(f'<li><a href="#{h}">{escape(b)}</a></li>' for b, h in links)
                + "</ul>"
                for a, links in items
            )
            + "</div>"
        )

    return (
        '<div class="menu">'
        + col("結果を入力", [("", [("点数の入力がすぐ始まる", "f-input")])], "f-input")
        + col("精算", [("", [("確認してから精算する", "f-finish")])], "f-finish")
        + col(
            "対戦管理",
            [
                (
                    "進行中の対戦",
                    [
                        ("途中経過を確認", "f-active"),
                        ("新しい対戦を始める", "f-new"),
                        ("シミュレーション", "f-sim"),
                    ],
                ),
                (
                    "戦績",
                    [
                        ("成績推移", "f-history"),
                        ("対戦履歴", "f-matches"),
                        ("累計得点表・順位表", "f-rank"),
                        ("個人の順位推移", "f-rank"),
                        ("個人の順位分布", "f-rank"),
                    ],
                ),
            ],
            "f-menu",
        )
        + col(
            "設定",
            [
                (
                    "精算ルール",
                    [
                        (x, "f-setting")
                        for x in (
                            "レート",
                            "順位点",
                            "チップ",
                            "飛び賞",
                            "端数計算方法",
                        )
                    ],
                ),
                ("メンバー", [("人数", "f-setting")]),
                ("その他", [("他グループへ統合", "f-migrate"), ("ヘルプ", "f-menu")]),
            ],
            "f-setting",
        )
        + "</div>"
    )


nav = [
    ("web-map", "Web の画面遷移"),
    ("screens", "Web の画面"),
    ("line", "LINE グループ"),
    ("personal", "LINE 個人"),
]
body = f"""<header class="top"><h1>Mahjong Manager の画面と応答の設計図</h1>
<p>今の Web 全画面と LINE Bot の応答です。画面は本物のコードを架空のデータで動かして撮りました。Bot の返信も本物のコードが返した文です。画面や応答を変えたら、<code>scripts/design_docs/generate.sh</code> で作り直します。</p></header>
{svg.overall()}
<nav class="scroll toc" aria-label="目次">{"".join(f'<a href="#{a}">{b}</a>' for a, b in nav)}</nav>
<main>
<section id="web-map"><h2>Web の画面遷移</h2>{svg.web()}</section>
<section id="screens"><h2>Web の画面</h2><p>スマートフォンの幅で撮っています。PC では下のタブが左のメニューに変わり、中身は同じです。</p>
<figure class="pc">{img(WORK / "web/pc_group.png", "pc_group", 1400, "PC の幅で開いたグループ詳細")}<figcaption>PC の幅で開いたグループ詳細</figcaption></figure>
{"".join(screen(s) for s in SCREENS)}</section>
<section id="line"><h2>LINE グループの応答</h2><h3>メニューの構成</h3><p>スタートメニューの4つのボタンから、ほぼすべての機能に届きます。項目を押すと、下の応答例へ移ります。</p>{menu()}
<h3>入力モードの移り変わり</h3><p>同じ「3」でも、点数なのかチップなのかは今のモードで決まります。</p>{svg.modes()}
{table(["優先順", "届いたもの", "Bot の動き"], [("1", "「名前: 点数」が2行以上並んだ文", "半荘として登録する。どのモードでも最優先"), ("2", "「_」で始まるコマンド、ボタン", "その機能を動かす"), ("3", "入力モード中の文", "点数・チップ・場代・シミュレーションの値として読む"), ("4", "「結果を入力」の直後5秒以内の数字", "入力を始めて、点数として受け取る"), ("5", "Bot へのメンション", "スタートメニューを出す"), ("6", "それ以外", "反応しない")])}
<h3 class="ex">場面ごとの応答</h3><p>右側の吹き出しが「たろう」です。青い小さなボタンは最後の返信にだけ付き、次の発言があると消えます。「…」は途中のやり取りを省いた印です。どの場面でも、処理に失敗すると「システムエラーが発生しました。」と返し、管理者に通知します。</p>
{"".join(flow(f) for f in FLOWS)}</section>
<section id="personal"><h2>LINE 個人チャットの応答</h2><p>ボタンのメニューはなく、コマンドを手で打ちます。</p>{"".join(flow(f, direct=True) for f in PERSONAL)}</section>
</main>"""
html = f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>Mahjong Manager 設計図</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body>{body}</body></html>"""
(OUT / "index.html").write_text(html)

ids = set(re.findall(r'id="([^"]+)"', html))
broken = {h for h in re.findall(r'href="#([^"]+)"', html) if h not in ids}
if broken:
    sys.exit(f"行き先のないリンク: {sorted(broken)}")
print(f"{OUT / 'index.html'}: 画像 {len(used)} 枚")
