import pytest
from dag_scheduler import CycleError, resolve_order


def test_priority_and_lexicographical_tie_breaking():
    tasks = {"b": 5, "a": 5, "c": 10, "d": 1}
    deps = {"c": ["b"], "d": ["a"]}
    # Ready initially: a(5), b(5) -> pick a (lex tie-break), unlocks d(1)
    # Ready: b(5), d(1) -> pick b, unlocks c(10)
    # Ready: c(10), d(1) -> pick c, then d
    assert resolve_order(tasks, deps) == ["a", "b", "c", "d"]


def test_duplicate_deps_and_empty():
    assert resolve_order({}, {}) == []
    assert resolve_order({"a": 1, "b": 2}, {"b": ["a", "a"]}) == ["a", "b"]


def test_unknown_task_raises_value_error():
    with pytest.raises(ValueError):
        resolve_order({"a": 1}, {"a": ["missing"]})
    with pytest.raises(ValueError):
        resolve_order({"a": 1}, {"unknown": []})


def test_cycles_and_self_loop():
    with pytest.raises(CycleError):
        resolve_order({"a": 1}, {"a": ["a"]})
    with pytest.raises(CycleError):
        resolve_order({"a": 1, "b": 2, "c": 3}, {"a": ["b"], "b": ["c"], "c": ["a"]})
    # Partial cycle with a valid node
    with pytest.raises(CycleError):
        resolve_order({"ok": 10, "x": 1, "y": 1}, {"x": ["y"], "y": ["x"]})
