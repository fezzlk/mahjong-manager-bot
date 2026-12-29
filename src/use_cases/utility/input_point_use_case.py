from typing import Optional, Tuple

from application_service import (
    reply_service,
    request_info_service,
)


class InputPointUseCase:
    """受け取ったメッセージから点数登録先ユーザと値の取得。"""

    def execute(
        self, text: str, with_exit_button: bool = False,
    ) -> Tuple[str, Optional[int]]:
        add_error = (
            reply_service.add_message_with_exit_button
            if with_exit_button
            else reply_service.add_message
        )
        mention_line_ids = request_info_service.mention_line_ids

        if request_info_service.is_mention_self:
            # Bot へのメンションにも ID が入るため、止めないと Bot が参加者として記録される
            add_error("Botの分は入力できません。入力する人をメンションしてください。")
            return (None, None)
        if len(mention_line_ids) > 1:
            add_error(
                "メンションは1回につき1人を指定するようにしてください。",
            )
            return (None, None)
        if (
            len(mention_line_ids) == 1
            and request_info_service.is_mention_only
            and not request_info_service.is_mention_all
        ):
            # 「@[ユーザー名]」だけの場合はその人の入力を取り消す
            return (mention_line_ids[0], None)
        if len(mention_line_ids) == 1 and len(text[1:].split()) >= 2:
            # ユーザー名に空白がある場合を考慮し、最後の要素をポイントとして判断する
            point = text[1:].rsplit(maxsplit=1)[-1]
            target_line_user_id = mention_line_ids[0]
        else:
            point = text
            target_line_user_id = request_info_service.req_line_user_id

        point = point.replace(",", "")

        # '-' の場合は削除
        if point == "-":
            return (target_line_user_id, None)

        # 入力した点数のバリデート(hack: '-' を含む場合数値として判断できないため一旦エスケープ)
        is_minus = False
        if point.startswith("-"):
            point = point[1:]
            is_minus = True

        if not point.isdigit():
            add_error(
                "整数で入力してください。",
            )
            return (None, None)

        if is_minus:
            point = "-" + point

        return (target_line_user_id, int(point))
