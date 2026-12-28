
from use_cases.personal_line.free_play_use_case import personal_menu


class ReplyUserHelpUseCase:
    def execute(self) -> None:
        messages = []
        messages.append("個人チャットでは以下の機能を利用できます。")
        messages.append(
            "【対戦履歴の参照】\nメッセージ「_history」の送信で対戦履歴を表示します。全体・セットのみ・フリーのみを切り替えて集計できます。",
        )
        personal_menu("\n\n".join(messages) + "\n\nフリーの記録は「フリー記録」から始められます。")
