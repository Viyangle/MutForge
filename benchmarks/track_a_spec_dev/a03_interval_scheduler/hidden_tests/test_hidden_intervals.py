import pytest
from intervals import find_free_slots, has_conflict, merge_intervals


def test_validation():
    with pytest.raises(ValueError):
        merge_intervals([(5, 2)])
    with pytest.raises(ValueError):
        has_conflict([(1, 2), (4, 3)])
    with pytest.raises(ValueError):
        find_free_slots([], (10, 5))
    with pytest.raises(ValueError):
        find_free_slots([], (0, 10), min_duration=-1)


def test_merge_touching_and_unsorted():
    assert merge_intervals([]) == []
    assert merge_intervals([(5, 7), (1, 3), (3, 5), (10, 12)]) == [(1, 7), (10, 12)]
    assert merge_intervals([(1, 10), (2, 3), (4, 5)]) == [(1, 10)]


def test_conflict_touching_and_zero_length():
    assert has_conflict([]) is False
    assert has_conflict([(1, 3), (3, 5), (5, 8)]) is False
    assert has_conflict([(1, 5), (3, 3)]) is False
    assert has_conflict([(3, 3), (3, 3)]) is False
    assert has_conflict([(5, 8), (1, 4), (3, 6)]) is True


def test_free_slots_clipping_and_min_duration():
    assert find_free_slots([], (9, 17), min_duration=8) == [(9, 17)]
    assert find_free_slots([], (9, 17), min_duration=9) == []
    busy = [(0, 10), (12, 13), (15, 20)]
    assert find_free_slots(busy, (9, 17), min_duration=2) == [(10, 12), (13, 15)]
    assert find_free_slots(busy, (9, 17), min_duration=3) == []
    assert find_free_slots([(8, 18)], (9, 17), min_duration=1) == []
