from html import escape


class Fig:
    def __init__(self, w, h, label, mid):
        self.w, self.h, self.label, self.id, self.o = w, h, label, mid, []

    def box(self, x, y, w, h, title, sub="", cls=""):
        self.o.append(
            f'<rect class="n {cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>',
        )
        subs = [sub] if isinstance(sub, str) else sub
        subs = [t for t in subs if t]
        cy = y + h / 2 - len(subs) * 8.5 + 5
        self.o.append(
            f'<text class="t" x="{x + w / 2}" y="{cy:g}">{escape(title)}</text>',
        )
        for i, t in enumerate(subs):
            self.o.append(
                f'<text class="s" x="{x + w / 2}" y="{cy + 17 * (i + 1):g}">{escape(t)}</text>',
            )

    def lane(self, x, y, w, h, title, cls="", tx=14):
        self.o.append(
            f'<rect class="lane {cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="12"/><text class="lt" x="{x + tx}" y="{y + 22}">{escape(title)}</text>',
        )

    def arrow(self, pts, label="", lx=0, ly=0, anchor="middle", cls="", end=True):
        d = "M" + " L".join(f"{a} {b}" for a, b in pts)
        self.o.append(
            f'<path class="a {cls}" d="{d}"'
            + (f' marker-end="url(#{self.id})"' if end else "")
            + "/>",
        )
        if label:
            self.o.append(
                f'<text class="l" x="{lx}" y="{ly}" text-anchor="{anchor}">{escape(label)}</text>',
            )

    def text(self, x, y, t, anchor="start"):
        self.o.append(
            f'<text class="l" x="{x}" y="{y}" text-anchor="{anchor}">{escape(t)}</text>',
        )

    def html(self, cap, minw=None):
        return (
            f'<figure class="dia"><div class="scroll" tabindex="0" role="group" aria-label="{escape(self.label)}（横にスクロールできます）"><svg viewBox="0 0 {self.w} {self.h}" style="min-width:{minw or self.w * 0.8:g}px" role="img" aria-label="{escape(self.label)}">'
            f'<defs><marker id="{self.id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="mk" d="M0 0L10 5L0 10z"/></marker></defs>'
            + "".join(self.o)
            + f"</svg></div><figcaption>{cap}</figcaption></figure>"
        )


def overall():
    f = Fig(1080, 320, "LINE、サーバー、Web の関係", "m1")
    f.box(
        20,
        30,
        270,
        110,
        "LINE グループ",
        ["点数入力・精算・設定", "成績の画像と表"],
        "hot",
    )
    f.box(20, 195, 270, 90, "LINE 個人チャット", ["自分の成績をコマンドで照会"])
    f.box(
        430,
        30,
        220,
        255,
        "Mahjong Manager",
        ["対戦・半荘・設定を保存", "点数計算、画像の作成"],
        "core",
    )
    f.box(
        790,
        30,
        270,
        110,
        "Web（ブラウザ）",
        ["成績の閲覧", "素点・チップの修正、削除"],
    )
    f.arrow([(290, 66), (428, 66)], "ボタン・点数", 359, 58)
    f.arrow([(430, 110), (292, 110)], "返信・修正の通知", 360, 102)
    f.arrow([(290, 225), (428, 225)], "コマンド", 359, 217)
    f.arrow([(430, 262), (292, 262)], "返信", 360, 254)
    f.arrow([(790, 66), (652, 66)], "修正・削除", 721, 58)
    f.arrow([(650, 110), (788, 110)], "成績データ", 719, 102)
    return f.html(
        "点数の入力と精算は LINE グループだけでできます。Web は閲覧と、あとからの訂正を受け持ちます。",
        760,
    )


def web():
    f = Fig(1250, 800, "現在の Web の画面遷移図", "m2")
    f.lane(10, 14, 1000, 166, "未ログイン")
    f.lane(
        10,
        222,
        850,
        560,
        "ログイン後（4つのタブにはどの画面からでも移れる）",
        tx=112,
    )
    f.lane(905, 222, 335, 118, "どの画面からもリンクがない", "fut")
    f.lane(905, 356, 335, 206, "ログイン・設定・LINE のヘルプから開く")
    f.box(30, 84, 150, 66, "ログイン", "/login", "hot")
    f.box(290, 84, 150, 66, "LINE の認可", "LINE の画面", "ext")
    f.box(550, 84, 150, 66, "サーバー処理", "初回は自動で登録", "ext")
    f.arrow([(180, 117), (288, 117)], "LINE でログイン", 234, 107)
    f.arrow([(440, 117), (548, 117)], "許可", 494, 107)
    f.arrow([(625, 150), (625, 288)], "ログイン完了", 635, 206, "start")
    f.arrow([(105, 290), (105, 152)], "ログアウト・期限切れ", 115, 206, "start")
    f.box(30, 290, 150, 64, "設定", "/settings", "tab")
    f.box(290, 290, 150, 64, "グループ一覧", "/groups", "tab")
    f.box(550, 290, 150, 64, "ダッシュボード", "/", "tab")
    f.box(720, 290, 125, 64, "マイページ", "/players/me", "tab")
    f.box(420, 430, 150, 64, "グループ詳細", "/groups/:id", "hot")
    f.arrow([(365, 354), (365, 462), (418, 462)], "選ぶ", 355, 412, "end")
    f.arrow([(625, 354), (625, 462), (572, 462)], "選ぶ", 635, 412, "start")
    f.box(230, 570, 150, 64, "ランキング", "…/ranking")
    f.box(420, 570, 150, 64, "対局履歴", "…/matches")
    f.box(610, 570, 150, 64, "統計", "…/stats")
    f.arrow([(495, 494), (495, 568)])
    f.arrow([(495, 530), (305, 530), (305, 568)])
    f.arrow([(495, 530), (685, 530), (685, 568)])
    f.box(420, 694, 150, 68, "対戦詳細", "…/matches/:matchId", "hot")
    f.arrow([(495, 634), (495, 692)], "日付を選ぶ", 505, 668, "start")
    f.lane(905, 590, 335, 192, "対戦詳細の上に開くモーダル")
    f.box(922, 624, 146, 62, "素点修正", "鉛筆")
    f.box(1080, 624, 146, 62, "チップ修正", "鉛筆")
    f.box(922, 700, 146, 62, "半荘削除", "ごみ箱")
    f.box(1080, 700, 146, 62, "対戦削除", "削除後は前の画面へ")
    f.arrow([(570, 728), (903, 728)], "鉛筆・ごみ箱・対戦削除", 760, 718)
    f.box(925, 262, 295, 64, "他のメンバーのマイページ", "/players/:id", "fut")
    f.box(925, 394, 295, 64, "利用規約", "/terms")
    f.box(925, 480, 295, 64, "プライバシーポリシー", "/privacy")
    return f.html(
        "緑の枠は、その先の画面への入口になる主要画面です。ログインしていない状態で他の URL を開くとログインへ、存在しない URL を開くと「ページが見つかりません」を出します。",
        980,
    )


def modes():
    f = Fig(1000, 560, "LINE グループの入力モードの状態遷移図", "m3")
    f.box(400, 230, 200, 80, "待機中", ["メンションとボタンだけに反応"], "hot")
    f.box(400, 30, 200, 76, "点数入力中", ["数字を点数として受け取る"])
    f.box(30, 230, 190, 80, "シミュレーション中", ["結果は保存しない"])
    f.box(780, 230, 190, 80, "チップ入力中", ["数字をチップとして受け取る"])
    f.box(780, 430, 190, 76, "精算結果を表示", ["状態は待機中に戻る"], "ext")
    f.box(30, 430, 190, 76, "場代合計入力中", ["数字を合計金額として受け取る"])
    f.box(300, 365, 190, 70, "食事代入力中", ["ボタンを押した場合だけ入力"])
    f.arrow([(450, 230), (450, 108)], "結果を入力・貼り付け", 440, 174, "end")
    f.arrow([(550, 106), (550, 228)], "半荘が確定・中断する", 560, 174, "start")
    f.arrow([(400, 250), (222, 250)], "シミュレーション", 311, 241)
    f.arrow([(220, 290), (398, 290)], "4人分そろう・中断する", 309, 281)
    f.arrow([(600, 250), (778, 250)], "精算（チップあり）", 689, 241)
    f.arrow([(780, 290), (602, 290)], "_exit で中断", 691, 281)
    f.arrow([(875, 310), (875, 428)], "入力完了（合計が 0）", 865, 374, "end")
    f.arrow([(560, 310), (560, 468), (778, 468)], "精算（チップなし）", 669, 459)
    f.arrow([(875, 506), (875, 536), (125, 536), (125, 508)], "場代を入力", 500, 528)
    f.arrow([(220, 450), (260, 450), (260, 400), (298, 400)], "食事代を分ける", 305, 460)
    f.arrow([(300, 385), (240, 385), (240, 420), (180, 420), (180, 428)], "合計額を入力", 250, 376)
    f.arrow([(80, 430), (80, 340), (440, 340), (440, 312)], "合計を送る", 250, 331)
    return f.html(
        "状態はグループごとに1つです。食事代と会計合計の入力は中断すると待機中に戻ります。待機中は、ボタン・コマンド・貼り付け・メンション以外の会話に反応しません。",
        800,
    )
