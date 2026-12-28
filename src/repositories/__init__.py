from .command_alias_repository import CommandAliasRepository
from .group_repository import GroupRepository
from .group_setting_repository import GroupSettingRepository
from .guest_repository import GuestRepository
from .hanchan_repository import HanchanRepository
from .history_session_repository import HistorySessionRepository
from .match_repository import MatchRepository
from .match_sum_session_repository import MatchSumSessionRepository
from .user_group_repository import UserGroupRepository
from .user_hanchan_repository import UserHanchanRepository
from .user_match_repository import UserMatchRepository
from .user_repository import UserRepository
from .web_user_repository import WebUserRepository
from .webhook_event_repository import WebhookEventRepository
from .yakuman_user_repository import YakumanUserRepository

command_alias_repository = CommandAliasRepository()
group_setting_repository = GroupSettingRepository()
guest_repository = GuestRepository()
user_repository = UserRepository()
web_user_repository = WebUserRepository()
webhook_event_repository = WebhookEventRepository()
hanchan_repository = HanchanRepository()
user_group_repository = UserGroupRepository()
match_repository = MatchRepository()
user_match_repository = UserMatchRepository()
user_hanchan_repository = UserHanchanRepository()
group_repository = GroupRepository()
yakuman_user_repository = YakumanUserRepository()
history_session_repository = HistorySessionRepository()
match_sum_session_repository = MatchSumSessionRepository()
