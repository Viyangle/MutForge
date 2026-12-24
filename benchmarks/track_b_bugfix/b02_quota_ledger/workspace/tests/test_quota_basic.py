from quota import QuotaManager


def test_basic_consume_and_remaining():
    qm = QuotaManager(limit=10, window_seconds=60.0)
    assert qm.consume("t1", 4, now=0.0) is True
    assert qm.remaining("t1", now=10.0) == 6
    assert qm.consume("t1", 7, now=20.0) is False
