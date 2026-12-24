import math
import pytest
from rate_limiter import TokenBucket


class FakeClock:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_validation():
    with pytest.raises(ValueError):
        TokenBucket(0, 1.0)
    with pytest.raises(ValueError):
        TokenBucket(5, -0.5)
    tb = TokenBucket(5, 1.0, clock=FakeClock())
    with pytest.raises(ValueError):
        tb.allow(0)
    with pytest.raises(ValueError):
        tb.allow(-2)
    with pytest.raises(ValueError):
        tb.time_until_available(6)
    with pytest.raises(ValueError):
        tb.time_until_available(0)


def test_exact_boundary_and_no_drain_on_deny():
    clk = FakeClock(0.0)
    tb = TokenBucket(5.0, 2.0, clock=clk)
    assert tb.allow(5.0) is True  # exact tokens == cost
    assert tb.available_tokens() == pytest.approx(0.0)
    assert tb.allow(0.5) is False
    clk.t += 1.0  # +2 tokens -> 2.0
    assert tb.allow(3.0) is False  # denied; must NOT drain the 2.0 tokens
    assert tb.available_tokens() == pytest.approx(2.0)
    assert tb.allow(2.0) is True
    assert tb.available_tokens() == pytest.approx(0.0)


def test_cap_and_cost_exceeding_capacity():
    clk = FakeClock(0.0)
    tb = TokenBucket(3.0, 10.0, clock=clk)
    clk.t += 100.0
    assert tb.available_tokens() == pytest.approx(3.0)
    assert tb.allow(4.0) is False
    assert tb.available_tokens() == pytest.approx(3.0)


def test_time_until_available_and_zero_rate():
    clk = FakeClock(0.0)
    tb = TokenBucket(4.0, 2.0, clock=clk)
    assert tb.allow(3.0) is True  # 1.0 left
    assert tb.time_until_available(1.0) == pytest.approx(0.0)
    assert tb.time_until_available(3.0) == pytest.approx(1.0)

    tb_zero = TokenBucket(2.0, 0.0, clock=clk)
    assert tb_zero.allow(2.0) is True
    assert math.isinf(tb_zero.time_until_available(1.0))
