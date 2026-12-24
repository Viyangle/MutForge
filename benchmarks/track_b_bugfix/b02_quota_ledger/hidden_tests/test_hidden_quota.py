import pytest
from quota import QuotaManager


def test_exact_limit_and_validation():
    qm = QuotaManager(limit=10, window_seconds=60.0)
    assert qm.consume("t1", 10, now=0.0) is True
    assert qm.remaining("t1", now=1.0) == 0
    with pytest.raises(ValueError):
        qm.consume("t1", 0, now=1.0)
    with pytest.raises(ValueError):
        qm.consume("t1", -5, now=1.0)


def test_exact_rollover_boundary():
    qm = QuotaManager(limit=5, window_seconds=60.0)
    assert qm.consume("t1", 5, now=100.0) is True
    assert qm.consume("t1", 1, now=159.9) is False
    assert qm.consume("t1", 5, now=160.0) is True  # exact rollover boundary!


def test_refund_clamped_to_zero():
    qm = QuotaManager(limit=10, window_seconds=60.0)
    assert qm.consume("t1", 3, now=0.0) is True
    assert qm.refund("t1", 10, now=5.0) == 0
    assert qm.remaining("t1", now=5.0) == 10
