"""user"""

import logging
import time
from functools import lru_cache
from typing import List

from domain_model.entities.user import User, UserMode
from line_models.profile import Profile
from messaging_api_setting import line_bot_api
from repositories import user_repository

from .interfaces.i_user_service import IUserService

logger = logging.getLogger(__name__)

_PROFILE_CACHE_TTL = 3600  # 1時間


@lru_cache(maxsize=256)
def _cached_get_profile_name(line_user_id: str, _hour_bucket: int = 0) -> str:
    """LINE API からプロフィール名を取得してキャッシュする（1時間ごとにローテート）""" # noqa: RUF002
    profile = line_bot_api.get_profile(line_user_id)
    return profile.display_name


class UserService(IUserService):
    def find_or_create_by_profile(
        self,
        profile,
    ) -> User:
        new_user = User(
            line_user_name=profile.display_name,
            line_user_id=profile.user_id,
            mode=UserMode.wait.value,
            jantama_name=None,
        )
        user = user_repository.find_or_create(new_user)
        # 名前なしで登録された人や、名前を変えて友だちに戻った人は、今の名前に合わせる
        if profile.display_name and user.line_user_name != profile.display_name:
            user_repository.update(
                query={"line_user_id": profile.user_id},
                new_values={"line_user_name": profile.display_name},
            )
            user.line_user_name = profile.display_name
        return user

    def find_or_create_group_member(
        self,
        line_user_id: str,
        line_group_id: str,
    ) -> User:
        """グループの参加者を登録する。友だちでない人の名前も、グループ経由で取得する。"""
        user = self.find_one_by_line_user_id(line_user_id)
        if user is not None and user.line_user_name:
            return user
        try:
            name = line_bot_api.get_group_member_profile(line_group_id, line_user_id).display_name
        except Exception:
            # 名前が取れなくても、対戦の記録は続ける
            logger.warning("Failed to get the group member profile: user_id=%s", line_user_id)
            name = ""
        return self.find_or_create_by_profile(Profile(display_name=name, user_id=line_user_id))

    def get_name_by_line_user_id(
        self,
        line_user_id: str,
    ) -> str:
        """LINE Bot API から名前の取得を試みる(キャッシュあり)

        -> 失敗したら DB から名前の取得を試みる
        -> 失敗したら None を返す
        """
        try:
            hour_bucket = int(time.time() // _PROFILE_CACHE_TTL)
            return _cached_get_profile_name(line_user_id, hour_bucket)

        except Exception:
            logger.warning("LINE API profile fetch failed, falling back to DB: user_id=%s", line_user_id)
            target = user_repository.find(
                query={"line_user_id": line_user_id},
            )

            if len(target) == 0:
                logger.warning("user(%s) is not found", line_user_id)
                return None

            return target[0].line_user_name

    def get_line_user_id_by_name(
        self,
        line_user_name: str,
        line_user_ids: List[str],
    ) -> str:
        """line_user_ids の中で、その名前の人が1人だけならその ID を、特定できなければ None を返す。"""
        users = user_repository.find({
            "line_user_name": line_user_name,
            "line_user_id": {"$in": line_user_ids},
        })

        if len(users) == 0:
            logger.warning("user_name:%s is not found", line_user_name)
            return None

        if len(users) > 1:
            logger.warning("user_name:%s is duplicated", line_user_name)
            return None

        return users[0].line_user_id

    def chmod(
        self,
        line_user_id: str,
        mode: UserMode,
    ) -> None:
        if not isinstance(mode, UserMode):
            raise ValueError(
                f"予期しないモード変更リクエストを受け取りました。'{mode}'",
            )

        user_repository.update(
            query={
                "line_user_id": line_user_id,
            },
            new_values={"mode": mode.value},
        )

        logger.info("chmod: %s: %s", line_user_id, mode.value)

    def get_mode(self, line_user_id: str) -> UserMode:
        target = user_repository.find(query={"line_user_id": line_user_id})

        if len(target) == 0:
            return None

        return target[0].mode

    def find_one_by_line_user_id(self, line_user_id: str) -> User:
        target = user_repository.find(query={"line_user_id": line_user_id})

        if len(target) == 0:
            return None

        return target[0]
