
from use_cases.personal_line.free_play_use_case import personal_menu
from use_cases.utility.legal_links import legal_links_text


class ReplyUserHelpUseCase:
    def execute(self) -> None:
        messages = []
        messages.append("個人チャットでは以下の機能を利用できます。")
        messages.append(
            "【対戦履歴の参照】\nメッセージ「_history」の送信で対戦履歴を表示します。グループごとの対戦履歴を参照できます。",
        )
        messages.append(
            "フリーの記録は「フリー記録」から始められます。セット・フリーの統合集計は「個人成績」を選んでください。",
        )
        messages.append(legal_links_text())
        personal_menu("\n\n".join(messages))
