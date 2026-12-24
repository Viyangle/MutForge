from datetime import datetime
import pytest
from cron_matcher import matches, next_match


def test_validation():
    dt = datetime(2026, 1, 1, 0, 0)
    for bad in ["* * * *", "* * * * * *", "60 * * * *", "*/0 * * * *", "5-2 * * * *", "* * 0 * *", "* * * 13 *", "* * * * 8"]:
        with pytest.raises(ValueError):
            matches(bad, dt)


def test_weekday_sunday_zero_and_seven_and_ranges():
    # 2026-01-04 is Sunday, 2026-01-05 is Monday
    sunday = datetime(2026, 1, 4, 9, 30)
    monday = datetime(2026, 1, 5, 9, 30)
    assert matches("30 9 * * 0", sunday) is True
    assert matches("30 9 * * 7", sunday) is True
    assert matches("30 9 * * 0", monday) is False
    assert matches("0-30/15 9-17 * * 1-5", monday) is True
    assert matches("0-29/15 9-17 * * 1-5", monday) is False


def test_next_match_strictly_after():
    start = datetime(2026, 1, 5, 10, 15, 0)
    # Must be strictly after 10:15 -> 10:30
    assert next_match("*/15 * * * *", start) == datetime(2026, 1, 5, 10, 30, 0)
    # With seconds > 0 -> next whole minute 10:16 matches every minute
    assert next_match("* * * * *", datetime(2026, 1, 5, 10, 15, 42)) == datetime(2026, 1, 5, 10, 16, 0)
    # Impossible calendar date Feb 31 -> raises ValueError
    with pytest.raises(ValueError):
        next_match("0 0 31 2 *", start, max_minutes=2000)
