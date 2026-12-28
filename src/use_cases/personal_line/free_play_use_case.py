"""個人LINE専用のフリー記録・ルール登録。ボタンは本人の有効セッションに結び付ける。"""
import re
from copy import deepcopy

from linebot.v3.messaging import PostbackAction, QuickReply, QuickReplyItem

from application_service import reply_service, request_info_service
from domain_model.constants import ROUNDING_METHOD_LIST
from domain_model.free_play import (
    DEFAULT_RULE,
    SEATS,
    calculate_record,
    tied_seats,
    validate_rule,
    validate_scores,
)
from repositories.free_play_repository import free_play_repository as repo

RULE_FIELDS = ("name", "starting_points", "return_points", "ranking_prize", "rounding_method", "tobi_prize")
RULE_PROMPTS = {
    "name": "ルール名を入力してください（40文字まで）。",
    "starting_points": "1人の開始点を入力してください（例: 25000）。",
    "return_points": "返し点を入力してください（例: 30000）。オカは開始点との差から計算します。",
    "ranking_prize": "1〜4位のウマを空白区切りで入力してください（例: 20 10 -10 -20）。合計0にしてください。",
    "rounding_method": "端数処理を選んでください。",
    "tobi_prize": "飛び賞をptで入力してください。使わない場合は0です。",
}


def buttons(items):
    return QuickReply(items=[QuickReplyItem(action=PostbackAction(
        label=label[:20], display_text=label[:300], data=data,
    )) for label, data in items])


def personal_menu(text="個人チャットのメニューです。"):
    reply_service.add_message(text, quick_reply=buttons([
        ("フリー記録", "_free"), ("個人成績", "_personal_stats"),
    ]))


def _integer(text):
    value = text.strip().replace(",", "")
    if not re.fullmatch(r"[+-]?\d{1,7}", value):
        raise ValueError("整数で入力してください（例: 25000、-1000）。")
    return int(value)


class FreePlayUseCase:
    @property
    def owner(self):
        return request_info_service.req_line_user_id

    def _data(self, action, draft=None, **params):
        value = f"_free?a={action}"
        if draft:
            value += f"&s={draft['token']}&v={draft['revision']}"
        return value + "".join(f"&{k}={v}" for k, v in params.items())

    def _reply(self, text, items=None, draft=None):
        items = list(items or [])
        if draft:
            items.append(("中断する", self._data("cancel", draft)))
        reply_service.add_message(text, quick_reply=buttons(items) if items else None)

    def execute(self):
        params = request_info_service.params
        action = params.get("a", "menu")
        try:
            if action == "menu":
                self._reply("フリーの戦績を登録・確認できます。", [
                    ("戦績を登録", self._data("new")),
                    ("ルールを作成", self._data("rule")),
                    ("フリー履歴", self._data("history")),
                    ("個人成績", "_personal_stats"),
                ])
                return
            if action == "history":
                self.history()
                return
            if action in {"new", "rule"}:
                if action == "rule":
                    draft = repo.start(self.owner, "rule_name", rule=deepcopy(DEFAULT_RULE))
                    self.prompt(draft)
                else:
                    draft = repo.start(self.owner, "choose_rule")
                    self.choose_rule(draft, 0)
                return
            draft = repo.active(self.owner)
            if not draft or draft["token"] != params.get("s") or str(draft["revision"]) != params.get("v"):
                if action == "save" and repo.get_record(self.owner, params.get("s", "")):
                    personal_menu("この戦績はすでに登録されています。履歴を確認してください。")
                else:
                    self._reply("このボタンは期限切れか、入力が進んでいます。最新の案内から操作してください。", [("フリー記録", "_free")])
                return
            if action == "cancel":
                repo.cancel(self.owner, draft["token"])
                personal_menu("フリーの入力を中断しました。")
                return
            self.action(action, draft, params)
        except (ValueError, KeyError) as exc:
            self._reply(str(exc) if isinstance(exc, ValueError) else "操作を選び直してください。",
                        [("フリー記録", "_free")])

    def change(self, draft, **values):
        changed = repo.advance(self.owner, draft, values, request_info_service.webhook_event_id)
        if changed is None:
            raise ValueError("入力が更新されました。最新の案内から操作してください。")
        return changed

    def choose_rule(self, draft, page):
        rules = repo.list_rules(self.owner)
        page = max(0, min(page, max(0, (len(rules) - 1) // 9)))
        selected = list(enumerate(rules[page * 9:(page + 1) * 9], page * 9 + 1))
        items = [(r["name"] if len(r["name"]) <= 20 else f"{number}. {r['name']}",
                  self._data("select_rule", draft, r=r["_id"])) for number, r in selected]
        if page:
            items.append(("前のルール", self._data("rules_page", draft, p=page - 1)))
        if (page + 1) * 9 < len(rules):
            items.append(("次のルール", self._data("rules_page", draft, p=page + 1)))
        items.append(("ルールを作成", self._data("replace_rule", draft)))
        text = "使用するルールを選んでください。" if rules else "先にルールを作成してください。"
        if any(len(r["name"]) > 20 for _, r in selected):
            text += "\n" + "\n".join(f"{number}. {r['name']}" for number, r in selected)
        self._reply(text, items, draft)

    def action(self, action, draft, params):
        stage = draft["stage"]
        if action == "rules_page" and stage == "choose_rule":
            self.choose_rule(draft, int(params.get("p", 0)))
        elif action == "replace_rule" and stage == "choose_rule":
            self.prompt(repo.start(self.owner, "rule_name", rule=deepcopy(DEFAULT_RULE)))
        elif action == "select_rule" and stage == "choose_rule":
            rule = repo.get_rule(self.owner, params.get("r", ""))
            if not rule:
                raise ValueError("ルールが見つかりません。選び直してください。")
            self.prompt(self.change(draft, stage="score_0", rule=rule, scores=[], tie_order=[]))
        elif action == "rounding" and stage == "rule_rounding_method":
            value = int(params["n"])
            if value not in range(len(ROUNDING_METHOD_LIST)):
                raise ValueError("端数処理を選び直してください。")
            rule = {**draft["rule"], "rounding_method": value}
            self.prompt(self.change(draft, rule=rule, stage="rule_tobi_prize"))
        elif action == "tie" and stage == "tie":
            seat = int(params["n"])
            if seat not in tied_seats(draft["scores"], draft["tie_order"]):
                raise ValueError("同点者を選び直してください。")
            self.ready(self.change(draft, tie_order=[*draft["tie_order"], seat]))
        elif action == "tobi" and stage == "tobi":
            receiver = int(params["n"])
            if receiver not in range(4) or draft["scores"][receiver] <= 0:
                raise ValueError("飛び賞の受取人を選び直してください。")
            self.ready(self.change(draft, tobi_receiver=receiver))
        elif action == "skip_shop" and stage == "shop":
            self.ready(self.change(draft, shop=""))
        elif action == "save_rule" and stage == "rule_confirm":
            validate_rule(draft["rule"])
            repo.save_rule(self.owner, draft["token"], draft["rule"])
            repo.cancel(self.owner, draft["token"])
            self._reply("ルールを保存しました。", [("戦績を登録", self._data("new")), ("ルールを作成", self._data("rule"))])
        elif action == "save" and stage == "confirm":
            result = calculate_record(draft["rule"], draft["scores"], draft["tie_order"], draft.get("tobi_receiver"))
            rule = {k: v for k, v in draft["rule"].items() if k not in {"_id", "owner", "created_at"}}
            repo.save_record(self.owner, draft["token"], {
                **result, "scores": draft["scores"], "rule": rule, "shop": draft.get("shop", ""),
                "tie_order": draft["tie_order"], "tobi_receiver": draft.get("tobi_receiver"),
            })
            repo.cancel(self.owner, draft["token"])
            self._reply(f"フリーの戦績を登録しました。\n自分: {result['raw_score']:,}点 / {result['rank']}位 / {result['point']:+}pt", [
                ("続けて登録", self._data("new")), ("個人成績", "_personal_stats"), ("フリー履歴", self._data("history")),
            ])
        elif action == "delete" and stage == "delete":
            repo.delete_record(self.owner, draft["record_id"])
            repo.cancel(self.owner, draft["token"])
            self._reply("フリーの戦績を取り消しました。", [("フリー履歴", self._data("history")), ("個人成績", "_personal_stats")])
        else:
            raise ValueError("現在の入力には使えないボタンです。最新の案内から操作してください。")

    def handle_text(self):
        draft = repo.active(self.owner)
        if not draft:
            return False
        if request_info_service.webhook_event_id and request_info_service.webhook_event_id in draft.get("processed_event_ids", []):
            self.prompt(draft)
            return True
        text = request_info_service.message or ""
        try:
            stage = draft["stage"]
            if stage.startswith("rule_") and stage != "rule_confirm":
                field = stage[5:]
                if field == "rounding_method":
                    self.prompt(draft)
                    return True
                value = text.strip() if field == "name" else (
                    [_integer(v) for v in text.split()] if field == "ranking_prize" else _integer(text))
                if field == "name" and any(r["name"] == value for r in repo.list_rules(self.owner)):
                    self._reply("同名のルールがあります。別の名前を入力してください。", draft=draft)
                    return True
                rule = {**draft["rule"], field: value}
                # 入力途中もルール全体で検証できるよう、名前だけ仮の値で補う。
                checked = {"name": "ルール", **rule}
                if field == "starting_points":
                    checked["return_points"] = max(checked["return_points"], checked["starting_points"])
                validate_rule(checked)
                index = RULE_FIELDS.index(field)
                next_stage = "rule_confirm" if index == len(RULE_FIELDS) - 1 else "rule_" + RULE_FIELDS[index + 1]
                self.prompt(self.change(draft, stage=next_stage, rule=rule))
            elif stage.startswith("score_"):
                scores = [*draft["scores"], _integer(text)]
                if len(scores) == 4:
                    validate_scores(draft["rule"], scores)
                    self.prompt(self.change(draft, scores=scores, stage="shop"))
                else:
                    self.prompt(self.change(draft, scores=scores, stage=f"score_{len(scores)}"))
            elif stage == "shop":
                if len(text.strip()) > 100:
                    self._reply("店名メモは100文字までで入力してください。", draft=draft)
                    return True
                self.ready(self.change(draft, shop=text.strip()))
            else:
                self.prompt(draft)
        except ValueError as exc:
            # 合計不正なら4人分を最初から入力し直せる。
            if draft["stage"] == "score_3":
                self._reply(str(exc))
                self.prompt(self.change(draft, stage="score_0", scores=[]))
            else:
                self._reply(str(exc), draft=draft)
        return True

    def ready(self, draft):
        if tied_seats(draft["scores"], draft["tie_order"]):
            self.prompt(self.change(draft, stage="tie"))
        elif draft["rule"]["tobi_prize"] and min(draft["scores"]) < 0 and "tobi_receiver" not in draft:
            self.prompt(self.change(draft, stage="tobi"))
        else:
            self.prompt(self.change(draft, stage="confirm"))

    def prompt(self, draft):
        stage = draft["stage"]
        if stage == "choose_rule":
            self.choose_rule(draft, 0)
        elif stage.startswith("score_"):
            self._reply(f"{SEATS[int(stage[6:])]}の素点を入力してください。", draft=draft)
        elif stage == "shop":
            self._reply("店名メモを入力してください（任意・100文字まで）。", [("メモなし", self._data("skip_shop", draft))], draft)
        elif stage == "tie":
            seats = tied_seats(draft["scores"], draft["tie_order"])
            self._reply("同点です。お店で決まった順位に従い、この中で上位の人を選んでください。", [
                (SEATS[i], self._data("tie", draft, n=i)) for i in seats], draft)
        elif stage == "tobi":
            self._reply("飛び賞の受取人を選んでください。", [
                (SEATS[i], self._data("tobi", draft, n=i)) for i, p in enumerate(draft["scores"]) if p > 0], draft)
        elif stage == "confirm":
            result = calculate_record(draft["rule"], draft["scores"], draft["tie_order"], draft.get("tobi_receiver"))
            text = "フリー戦績の登録確認\n" + "\n".join(f"{seat}: {p:,}点" for seat, p in zip(SEATS, draft["scores"]))
            text += f"\nルール: {draft['rule']['name']}\n店名メモ: {draft.get('shop') or 'なし'}\n自分: {result['rank']}位 / {result['point']:+}pt"
            self._reply(text, [("登録する", self._data("save", draft))], draft)
        elif stage == "rule_confirm":
            rule = draft["rule"]
            self._reply(f"ルールの保存確認\n{rule['name']}\n{rule['starting_points']:,}点持ち / {rule['return_points']:,}点返し\n"
                        f"ウマ: {rule['ranking_prize']}\n端数: {ROUNDING_METHOD_LIST[rule['rounding_method']]}\n飛び賞: {rule['tobi_prize']}pt",
                        [("ルールを保存", self._data("save_rule", draft))], draft)
        elif stage == "delete":
            self._reply("このフリー戦績を取り消しますか？個人成績にも反映されます。", [("取り消す", self._data("delete", draft))], draft)
        else:
            field = stage[5:]
            choices = [(label[:20], self._data("rounding", draft, n=i)) for i, label in enumerate(ROUNDING_METHOD_LIST)] if field == "rounding_method" else []
            self._reply(RULE_PROMPTS[field], choices, draft)

    def history(self):
        records = repo.list_records(self.owner)
        if not records:
            self._reply("フリーの戦績はありません。", [("戦績を登録", self._data("new"))])
            return
        # 取り消し対象を専用セッションに置くため、履歴の古いボタンが別の記録を消さない。
        from domain_model.jst import to_jst  # noqa: PLC0415
        record_id = request_info_service.params.get("record")
        if record_id:
            record = repo.get_record(self.owner, record_id)
            if not record or record.get("is_deleted"):
                raise ValueError("戦績が見つかりません。")
            draft = repo.start(self.owner, "delete", record_id=record_id)
            self.prompt(draft)
            return
        page = max(0, min(int(request_info_service.params.get("p", 0)), (len(records) - 1) // 8))
        selected = list(reversed(records))[page * 8:(page + 1) * 8]
        lines = [f"フリー履歴（全{len(records)}半荘）"]
        items = []
        for index, record in enumerate(selected, page * 8 + 1):
            lines.append(f"{index}. {to_jst(record['created_at']):%Y/%m/%d %H:%M} / {record['rule']['name']}\n"
                         f"自分: {record['raw_score']:,}点 / {record['rank']}位 / {record['point']:+}pt\n"
                         f"店名メモ: {record.get('shop') or 'なし'}")
            items.append((f"{index}. 取り消す", f"_free?a=history&record={record['_id']}"))
        if page:
            items.append(("新しい履歴", self._data("history", p=page - 1)))
        if (page + 1) * 8 < len(records):
            items.append(("古い履歴", self._data("history", p=page + 1)))
        items.extend([("個人成績", "_personal_stats?kind=free"), ("戦績を登録", self._data("new"))])
        self._reply("\n\n".join(lines), items)
