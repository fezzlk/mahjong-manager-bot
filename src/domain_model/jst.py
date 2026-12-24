"""日本時間(JST)と、DBに保存している日時の変換。

DBの日時はタイムゾーン情報なしのUTCとして保存・取得される(サーバーがUTCで動き、
datetime.now() をそのまま保存しているため)。日付の表示や「今日」「今月」の判定は
利用者の時間である日本時間で行う必要があるため、必ずこのモジュールを通して変換する。
"""

from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9), "JST")


def now_jst() -> datetime:
    """現在の日本時間(タイムゾーン情報なし)を返す。"""
    return datetime.now(JST).replace(tzinfo=None)


def to_jst(stored: datetime) -> datetime:
    """DBの日時(UTC)を日本時間(タイムゾーン情報なし)にする。"""
    return to_aware_jst(stored).replace(tzinfo=None)


def to_aware_jst(stored: datetime) -> datetime:
    """DBの日時(UTC)を、+09:00 付きの日本時間にする。"""
    return stored.replace(tzinfo=timezone.utc).astimezone(JST)


def from_jst(jst: datetime) -> datetime:
    """日本時間(タイムゾーン情報なし)を、DBの日時と比較できるUTCにする。"""
    return jst.replace(tzinfo=JST).astimezone(timezone.utc).replace(tzinfo=None)
