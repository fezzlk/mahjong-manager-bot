"""個人LINEでの種別切り替えと戦績サマリー。"""
from linebot.v3.messaging import PostbackAction, QuickReply, QuickReplyItem

from application_service import message_service, reply_service, request_info_service
from domain_model.jst import to_jst
from domain_service.personal_stats_service import KINDS, personal_results


def stats_buttons():
    params = request_info_service.params
    kind = params.get("kind", "all")
    kind = kind if kind in KINDS else "all"
    dates = "".join(f"&{key}={params[key]}" for key in ("from", "to")
                    if key in params and params[key].isdigit() and len(params[key]) <= 8)
    return QuickReply(items=[QuickReplyItem(action=PostbackAction(
        label=label, display_text=label, data=f"_personal_stats?kind={kind}{dates}",
    )) for kind, label in KINDS.items()] + [QuickReplyItem(action=PostbackAction(
        label="フリー記録", display_text="フリー記録", data="_free",
    ))] + [QuickReplyItem(action=PostbackAction(
        label=label, display_text=label,
        data=f"_{command}?kind={kind}{dates}",
    )) for label, command in (("順位推移", "rank"), ("順位分布", "rank_detail"))])


class PersonalStatsUseCase:
    def execute(self):
        params = request_info_service.params
        kind = params.get("kind", "all")
        if kind not in KINDS:
            reply_service.add_message("集計対象を選び直してください。", quick_reply=stats_buttons())
            return
        from_dt, to_dt, valid = message_service.parse_date_range_from_params(params)
        if not valid:
            for message in message_service.DATE_FORMAT_ERROR_MESSAGES:
                reply_service.add_message(message)
            return
        rows = personal_results(request_info_service.req_line_user_id, kind, from_dt, to_dt)
        title = f"個人成績（{KINDS[kind]}）"
        if not rows:
            reply_service.add_message(f"{title}\n対局履歴がありません。", quick_reply=stats_buttons())
            return
        point = sum(r.point for r in rows if r.point is not None)
        counts = [sum(r.rank == rank for r in rows) for rank in range(1, 5)]
        text = (f"{title}\n{len(rows)}半荘 / 累計 {point:+}pt\n"
                f"平均順位: {sum(r.rank for r in rows) / len(rows):.2f}\n"
                + " / ".join(f"{i + 1}位: {n}回" for i, n in enumerate(counts)))
        missing = sum(r.point is None for r in rows)
        if missing:
            text += f"\n得点未算出の{missing}半荘は累計ptに含めていません。"
        range_message = message_service.create_range_message(from_dt, to_dt)
        if range_message:
            text += f"\n{range_message}"
        text += "\n\n直近10半荘"
        for row in rows[-10:]:
            score = f"{row.point:+}pt" if row.point is not None else "得点未算出"
            text += (f"\n{to_jst(row.created_at):%Y/%m/%d} "
                     f"{'フリー' if row.kind == 'free' else 'セット'} "
                     f"{row.raw_score:,}点 / {row.rank}位 / {score}")
        reply_service.add_message(text, quick_reply=stats_buttons())
