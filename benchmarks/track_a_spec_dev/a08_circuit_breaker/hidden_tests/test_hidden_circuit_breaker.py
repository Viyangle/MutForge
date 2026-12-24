import pytest
from circuit_breaker import CircuitBreaker, CircuitOpenError


class FakeClock:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_validation():
    with pytest.raises(ValueError):
        CircuitBreaker(0, 5.0)
    with pytest.raises(ValueError):
        CircuitBreaker(2, 0.0)
    with pytest.raises(ValueError):
        CircuitBreaker(2, 5.0, success_threshold=0)


def test_closed_open_half_open_recovery():
    clk = FakeClock(10.0)
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout=5.0, success_threshold=2, clock=clk)
    assert cb.state == "CLOSED"

    def fail():
        raise ValueError("boom")

    with pytest.raises(ValueError):
        cb.call(fail)
    assert cb.state == "CLOSED"
    # Success in CLOSED resets consecutive failures
    assert cb.call(lambda: "ok") == "ok"

    with pytest.raises(ValueError):
        cb.call(fail)
    assert cb.state == "CLOSED"
    with pytest.raises(ValueError):
        cb.call(fail)
    assert cb.state == "OPEN"

    called = {"n": 0}

    def probe():
        called["n"] += 1
        return "alive"

    clk.t = 14.99
    with pytest.raises(CircuitOpenError):
        cb.call(probe)
    assert called["n"] == 0

    clk.t = 15.0  # exact recovery_timeout boundary
    assert cb.call(probe) == "alive"
    assert cb.state == "HALF_OPEN"  # needs 2 successes
    assert cb.call(probe) == "alive"
    assert cb.state == "CLOSED"


def test_half_open_failure_reopens_and_refreshes_timer():
    clk = FakeClock(0.0)
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=10.0, clock=clk)
    with pytest.raises(RuntimeError):
        cb.call(lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert cb.state == "OPEN"

    clk.t = 10.0
    with pytest.raises(RuntimeError):
        cb.call(lambda: (_ for _ in ()).throw(RuntimeError("still down")))
    assert cb.state == "OPEN"

    clk.t = 19.5  # must wait full 10s from t=10.0
    with pytest.raises(CircuitOpenError):
        cb.call(lambda: "ok")
    clk.t = 20.0
    assert cb.call(lambda: "ok") == "ok"
    assert cb.state == "CLOSED"
