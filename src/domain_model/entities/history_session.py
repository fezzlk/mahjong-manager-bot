from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional

from bson import ObjectId

# 最後に名前を押してから、選び直しになるまでの時間
HISTORY_SESSION_LIFETIME = timedelta(minutes=5)


@dataclass
class HistorySession:
    line_group_id: str
    requester_line_id: str
    selected_line_ids: List[str] = field(default_factory=list)
    expires_at: datetime = field(
        default_factory=lambda: datetime.now() + HISTORY_SESSION_LIFETIME,
    )
    _id: Optional[ObjectId] = field(default=None)

    def is_expired(self) -> bool:
        return datetime.now() > self.expires_at
