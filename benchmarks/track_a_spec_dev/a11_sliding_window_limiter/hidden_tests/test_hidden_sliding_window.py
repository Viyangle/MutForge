import pytest
from sliding_window import SlidingWindowLimiter


@pytest.mark.parametrize("limit, window", [(0, 1), (-1, 1), (1, 0), (1, -0.5)])
def test_non_positive_parameters(limit, window):
    with pytest.raises(ValueError):
        SlidingWindowLimiter(limit, window)


def test_simultaneous_requests_expire_together():
    now = 0.0
    limiter = SlidingWindowLimiter(2, 1.5, clock=lambda: now)
    assert limiter.allow() is True
    assert limiter.allow() is True
    assert limiter.allow() is False
    now = 1.49
    assert limiter.allow() is False
    now = 1.5
    assert limiter.allow() is True
    assert limiter.allow() is True
    assert limiter.allow() is False


def test_only_expired_requests_free_capacity():
    now = 10.0
    limiter = SlidingWindowLimiter(2, 5, clock=lambda: now)
    assert limiter.allow() is True
    now = 12.0
    assert limiter.allow() is True
    now = 14.0
    assert limiter.allow() is False
    now = 15.0
    assert limiter.allow() is True
    assert limiter.allow() is False
    now = 17.0
    assert limiter.allow() is True
