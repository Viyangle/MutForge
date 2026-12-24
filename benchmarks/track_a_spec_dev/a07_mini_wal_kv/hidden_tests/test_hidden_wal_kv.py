import pytest
from wal_kv import TransactionalKV


def test_commit_and_rollback_without_tx_raises():
    kv = TransactionalKV()
    with pytest.raises(RuntimeError):
        kv.commit()
    with pytest.raises(RuntimeError):
        kv.rollback()


def test_nested_transactions_and_delete_tombstone():
    kv = TransactionalKV()
    kv.set("a", 1)
    kv.set("b", None)  # falsy None value must be preserved!
    assert kv.get("b", "missing") is None

    kv.begin()
    kv.set("a", 2)
    assert kv.delete("b") is True
    assert kv.get("b", "missing") == "missing"

    kv.begin()
    kv.set("a", 3)
    kv.set("c", 99)
    kv.rollback()  # inner rolled back, outer stays

    assert kv.get("a") == 2
    assert kv.get("c", "missing") == "missing"
    assert len(kv.wal_entries()) == 2  # outer tx not committed yet

    kv.commit()
    assert kv.get("a") == 2
    assert kv.get("b", "missing") == "missing"

    replayed = TransactionalKV.from_wal(kv.wal_entries())
    assert replayed.get("a") == 2
    assert replayed.get("b", "missing") == "missing"


def test_outer_rollback_restores_original_state():
    kv = TransactionalKV()
    kv.set("x", 10)
    kv.begin()
    kv.set("x", 20)
    kv.set("y", 30)
    assert kv.delete("x") is True
    assert kv.delete("x") is False
    kv.rollback()
    assert kv.get("x") == 10
    assert kv.get("y") is None
    assert len(kv.wal_entries()) == 1
