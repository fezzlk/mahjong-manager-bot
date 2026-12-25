from application_service import (
    calculate_service,
    reply_service,
    request_info_service,
)
from domain_model.entities.group import GroupMode
from domain_service import (
    group_service,
    group_setting_service,
    hanchan_service,
    match_service,
    user_service,
)
from use_cases.utility.input_point_use_case import InputPointUseCase


class SimulateScoreUseCase:
    """sim モードで点数を収集し、設定人数分揃ったらシミュレーション結果を表示する。"""

    def execute(self, text: str) -> None:
        line_group_id = request_info_service.req_line_group_id

        # メッセージから対象ユーザと点数の取得
        target_line_user_id, point = InputPointUseCase().execute(
            text, with_exit_button=True,
        )
        if point is None and target_line_user_id is None:
            return

        # 現在入力中の半荘を取得し点数を追加
        group = group_service.find_one_by_line_group_id(line_group_id=line_group_id)
        if group is None:
            reply_service.add_message("グループが登録されていません。招待し直してください。")
            return
        sim_match = match_service.find_one_by_id(group.sim_match_id)
        if sim_match is None or sim_match.active_hanchan_id is None:
            return
        hanchan = hanchan_service.add_or_drop_raw_score(
            hanchan_id=sim_match.active_hanchan_id,
            line_user_id=target_line_user_id,
            raw_score=point,
        )

        raw_scores = hanchan.raw_scores

        # 応答メッセージ作成
        if len(raw_scores) == 0:
            reply_service.add_message_with_exit_button("点数を入力してください。")
            return

        res = [
            f'{user_service.get_name_by_line_user_id(line_user_id) or "友達未登録"}: {raw_score}'
            for line_user_id, raw_score in raw_scores.items()
        ]

        setting = group_setting_service.find_or_create(line_group_id)
        num_of_players = setting.num_of_players

        if len(raw_scores) < num_of_players:
            reply_service.add_message_with_exit_button("\n".join(res))
            return

        # 後ろに別のメッセージが続き、クイックリプライは最後のものしか表示されない
        reply_service.add_message("\n".join(res))

        if len(raw_scores) == num_of_players:
            self._calculate_and_show(
                line_group_id, raw_scores, hanchan._id, sim_match, setting,
            )
        else:
            reply_service.add_message_with_exit_button(
                f"{num_of_players + 1}人以上入力されています。@[ユーザー名] で不要な入力を消してください。",
            )

    def _calculate_and_show(self, line_group_id, raw_scores, hanchan_id, sim_match, setting):
        """設定人数分の点数でシミュレーション計算し、結果表示後にクリーンアップする。"""
        points = raw_scores
        num_of_players = setting.num_of_players

        # 合計チェック
        total = sum(points.values())
        expected_total = setting.starting_points * num_of_players
        if not (expected_total <= total <= expected_total + 99):
            reply_service.add_message_with_exit_button(
                f"点数の合計が{total}点です。合計{expected_total}点+αになるように修正してください。",
            )
            return

        # 同点チェック
        if len(set(points.values())) != num_of_players:
            reply_service.add_message_with_exit_button(
                "同点のユーザーがいます。上家が1点でも高くなるよう修正してください。",
            )
            return

        # シミュレーションでは飛び賞を省略（tobashita_player_id を渡さない）
        has_tobi = setting.tobi_prize and any(v < 0 for v in points.values())

        result = calculate_service.run(
            points=points,
            ranking_prize=setting.ranking_prize,
            tobi_prize=setting.tobi_prize,
            rounding_method=setting.rounding_method,
            return_points=setting.return_points,
        )

        # 結果を順位順に表示
        sorted_result = sorted(result.items(), key=lambda x: x[1], reverse=True)
        lines = []
        for rank, (line_user_id, score) in enumerate(sorted_result, 1):
            name = user_service.get_name_by_line_user_id(line_user_id) or "友達未登録"
            raw = points[line_user_id]
            sign = "+" if score >= 0 else ""
            lines.append(f"{rank}位 {name}({raw}点): {sign}{score}")

        header = "[シミュレーション結果]"
        if has_tobi:
            header += "\n※シミュレーションのため飛び賞は省略"

        reply_service.add_message(
            header + "\n" + "\n".join(lines),
        )

        # クリーンアップ: 半荘を無効化してモードを戻す
        hanchan = hanchan_service.find_one_by_id(hanchan_id)
        if hanchan is not None:
            hanchan.is_deleted = True
            hanchan_service.update(hanchan)
        sim_match.active_hanchan_id = None
        match_service.update(sim_match)
        group = group_service.find_one_by_line_group_id(line_group_id)
        group.mode = GroupMode.wait.value
        group_service.update(group)

        # 半荘確定時(SubmitHanchanUseCase)と同様に、待機モードへ戻したら
        # スタートメニューを再表示する
        reply_service.add_start_menu()
