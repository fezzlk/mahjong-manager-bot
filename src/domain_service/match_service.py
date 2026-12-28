import copy
import logging
from datetime import timedelta
from typing import Dict, List, Optional

from bson.objectid import ObjectId
from pymongo import ASCENDING, DESCENDING

from domain_model.entities.group_setting import EmbeddedGroupSettings
from domain_model.entities.match import Match, MatchStatus
from domain_model.jst import from_jst, now_jst
from repositories import group_repository, match_repository

from .interfaces.i_match_service import IMatchService

logger = logging.getLogger(__name__)

class MatchService(IMatchService):
    def add_or_drop_chip_score(
        self,
        match_id: ObjectId,
        line_user_id: str,
        chip_score: Optional[int],
    ) -> Match:
        if line_user_id is None:
            raise ValueError("fail to add_or_drop_chip_score: line_user_id is required")

        field = f"chip_scores.{line_user_id}"
        if chip_score is None:
            target = match_repository.update_field(
                {"_id": match_id},
                unset_fields=[field],
            )
        else:
            target = match_repository.update_field(
                {"_id": match_id},
                set_values={field: chip_score},
            )

        if target is None:
            raise ValueError("Not found match")

        return target

    def try_clear_active_hanchan(
        self,
        match_id: ObjectId,
        hanchan_id: ObjectId,
    ) -> bool:
        """指定した hanchan が現在も active_hanchan である場合のみアトミックにクリアする(CAS)。

        4人分の得点がほぼ同時に揃うと、複数リクエストが並行して半荘確定処理
        (SubmitHanchanUseCase)に入りうる。この所有権確定を通った1件だけが後続の
        精算・UserGroup/UserMatch作成・完了メッセージ送信を行うことで、重複実行を防ぐ。
        """
        target = match_repository.update_field(
            {"_id": match_id, "active_hanchan_id": hanchan_id},
            set_values={"active_hanchan_id": None},
        )
        return target is not None

    def restore_active_hanchan(
        self,
        match_id: ObjectId,
        hanchan_id: ObjectId,
    ) -> None:
        """try_clear_active_hanchan()後にDBエラーが起きた場合、半荘を再試行可能な状態へ戻す。

        クリアしたまま復元しないと、対局はactive_hanchanを失ったまま宙に浮き、
        次の得点入力を受け付けられなくなってしまう。ただし、復元は
        active_hanchan_idが依然Noneのまま(他の処理が割り込んでいない)場合の
        みに限定するCAS操作とし、その間に別の対局が新たに開始されていた場合は
        その状態を上書きしないようにする(ベストエフォート)。
        """
        match_repository.update_field(
            {"_id": match_id, "active_hanchan_id": None},
            set_values={"active_hanchan_id": hanchan_id},
        )

    def update_sum_scores(
        self,
        match_id: ObjectId,
        sum_scores: Dict[str, int],
    ) -> None:
        """半荘確定処理の完了時、対局全体の累計スコアのみを更新する。

        この時点でactive_hanchan_idは既にtry_clear_active_hanchan()で
        クリア済み。ここでMatchエンティティ全体をupdate()すると、確定処理の
        実行中に別の対局(_sim等)が新たにactive_hanchan_idを割り当てていた
        場合、その状態を古いローカルの値(None)で上書きし孤立させてしまう。
        sum_scoresのみをフィールド単位で更新することでこれを避ける。
        """
        match_repository.update_field(
            {"_id": match_id},
            set_values={"sum_scores": sum_scores},
        )

    def find_one_by_id(self, _id: ObjectId) -> Optional[Match]:
        matches = match_repository.find(
            {"_id": _id},
        )
        if len(matches) == 0:
            return None
        return matches[0]

    def create_with_line_group_id(
        self,
        line_group_id: str,
        settings: Optional[EmbeddedGroupSettings] = None,
    ) -> Match:
        new_match = Match(
            line_group_id=line_group_id,
            name=self._default_match_name(line_group_id),
            settings=settings,
        )
        match_repository.create(new_match)

        logger.info('create match: group "%s"', line_group_id)
        return new_match

    def _default_match_name(self, line_group_id: str) -> str:
        """当日(日本時間)その他数のMatchが既に作成済みなら連番サフィックスを付ける(例: "9/6 (2)")。"""
        now = now_jst()
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_day = start_of_day + timedelta(days=1)
        todays_count = len(
            match_repository.find(
                query={
                    "line_group_id": line_group_id,
                    "created_at": {
                        "$gte": from_jst(start_of_day),
                        "$lt": from_jst(end_of_day),
                    },
                },
            ),
        )
        base_name = f"{now.month}/{now.day}"
        if todays_count == 0:
            return base_name
        return f"{base_name} ({todays_count + 1})"

    def update(self, target: Match) -> None:
        # UC-11: use copy to avoid mutating entity.__dict__ during dict comprehension
        entity_dict = copy.copy(target).__dict__
        match_repository.update(
            {"_id": target._id},
            {k: v for k, v in entity_dict.items() if k != "_id"},
        )

    def find_all_for_graph(self, ids: List[ObjectId]) -> List[Match]:
        """個人の全グループ通算の履歴用。テスト用グループの対戦は除く。"""
        query = {"_id": {"$in": ids}}
        test_group_ids = group_repository.find_test_line_group_ids()
        if test_group_ids:
            query["line_group_id"] = {"$nin": test_group_ids}
        return match_repository.find(
            query=query,
            sort=[("created_at", ASCENDING)],
        )

    def find_all_by_ids_and_line_group_ids(
        self, ids: List[ObjectId], line_group_ids: List[str],
    ) -> List[Match]:
        return match_repository.find(
            query={"_id": {"$in": ids}, "line_group_id": {"$in": line_group_ids}},
            sort=[("created_at", ASCENDING)],
        )

    def find_latest_one(self, line_group_id: str) -> Optional[Match]:
        # _sim専用サンドボックス(status=sim)は実対戦ではないため除外する
        matches = match_repository.find(
            query={
                "line_group_id": line_group_id,
                "status": {"$ne": MatchStatus.sim.value},
            },
            sort=[("created_at", DESCENDING)],
        )
        if len(matches) == 0:
            return None
        return matches[0]

    def count_non_sim_by_line_group_id(self, line_group_id: str) -> int:
        """グループが実際に持つ(sim用サンドボックスを除く)対戦の総数を返す。

        「このグループは複数系列を実際に使ったことがあるか(件数>1)」の判定に
        使う(FEZ-66 Phase F、対戦名表示の条件化)。open/settledいずれも
        含めて数える。
        """
        return match_repository.count({
            "line_group_id": line_group_id,
            "status": {"$ne": MatchStatus.sim.value},
        })

    def find_all_open_by_line_group_id(self, line_group_id: str) -> List[Match]:
        """グループの進行中(status=open)対戦を全て返す(FEZ-66 Phase D)。

        「どの対戦が進行中か」の正本クエリ。_sim専用サンドボックス(status=sim)は
        実対戦ではないため除外する。ピッカーでの表示順を安定させるため
        created_at昇順で返す。
        """
        return match_repository.find(
            query={
                "line_group_id": line_group_id,
                "status": MatchStatus.open.value,
            },
            sort=[("created_at", ASCENDING)],
        )

    def find_all_archived_by_line_group_id(self, line_group_id: str) -> List[Match]:
        # 将来的にはGroupに含まれるメンバーの半荘のみを対象とする
        return match_repository.find(
            query={
                "line_group_id": line_group_id,
                "sum_prices_with_chip": {"$ne": {}},
            },
            sort=[("created_at", ASCENDING)],
        )
