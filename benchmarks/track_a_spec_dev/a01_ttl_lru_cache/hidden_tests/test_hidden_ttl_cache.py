import pytest
from ttl_cache import TTLLRUCache


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


def test_invalid_init_and_ttl():
    with pytest.raises(ValueError):
        TTLLRUCache(0, 10.0)
    with pytest.raises(ValueError):
        TTLLRUCache(-2, 10.0)
    with pytest.raises(ValueError):
        TTLLRUCache(2, 0.0)
    c = TTLLRUCache(2, 5.0, clock=FakeClock())
    with pytest.raises(ValueError):
        c.put("k", 1, ttl=0.0)
    with pytest.raises(ValueError):
        c.put("k", 1, ttl=-1.0)


def test_exact_expiry_boundary():
    clk = FakeClock(100.0)
    c = TTLLRUCache(2, 5.0, clock=clk)
    c.put("a", 1)
    clk.advance(4.999)
    assert c.get("a") == 1
    clk.advance(0.001)  # now == expires_at -> expired!
    assert c.get("a", "miss") == "miss"
    assert c.size() == 0


def test_lru_eviction_and_update_without_eviction():
    clk = FakeClock(0.0)
    c = TTLLRUCache(2, 10.0, clock=clk)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1  # a is now MRU, b is LRU
    c.put("a", 10)  # update existing must NOT evict b
    assert c.size() == 2
    assert c.get("b") == 2  # now b is MRU, a is LRU
    c.put("c", 3)  # should evict a
    assert c.get("a") is None
    assert c.get("b") == 2
    assert c.get("c") == 3


def test_purge_expired_before_evicting_live():
    clk = FakeClock(0.0)
    c = TTLLRUCache(2, 10.0, clock=clk)
    c.put("live", "ok", ttl=20.0)
    c.put("short", "bye", ttl=2.0)
    clk.advance(2.0)  # short expired, live is still valid
    c.put("new", "val", ttl=10.0)
    assert c.get("live") == "ok"
    assert c.get("new") == "val"
    assert c.get("short") is None
    assert c.size() == 2


def test_capacity_one_and_falsy_values():
    clk = FakeClock(0.0)
    c = TTLLRUCache(1, 5.0, clock=clk)
    c.put("zero", 0)
    assert c.get("zero", -1) == 0
    c.put("none_val", None)
    assert c.get("zero", -1) == -1
    assert c.get("none_val", "default") is None
