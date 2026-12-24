from datetime import datetime, timedelta, timezone

from domain_model.jst import from_jst, now_jst, to_aware_jst, to_jst


def test_to_jst_crosses_the_date_line():
    """UTCの15時は、日本時間では翌日の0時になる。"""
    assert to_jst(datetime(2026, 12, 23, 15, 0)) == datetime(2026, 12, 24, 0, 0)
    assert to_jst(datetime(2026, 12, 23, 14, 59)) == datetime(2026, 12, 23, 23, 59)


def test_to_aware_jst_has_offset():
    assert to_aware_jst(datetime(2026, 12, 23, 15, 0)).isoformat() == "2026-12-24T00:00:00+09:00"


def test_from_jst_is_inverse_of_to_jst():
    stored = datetime(2026, 1, 1, 3, 4, 5)
    assert from_jst(to_jst(stored)) == stored
    assert from_jst(datetime(2026, 1, 1)) == datetime(2025, 12, 31, 15, 0)


def test_now_jst_is_nine_hours_ahead_of_utc():
    utc_now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs(now_jst() - utc_now - timedelta(hours=9)) < timedelta(seconds=5)
