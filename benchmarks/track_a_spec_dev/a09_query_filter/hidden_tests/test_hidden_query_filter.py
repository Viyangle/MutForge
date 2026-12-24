import pytest
from query_filter import filter_records, matches_query


def test_nested_paths_missing_vs_none_and_boundaries():
    recs = [
        {"id": 1, "user": {"age": 18, "role": "admin"}, "note": None},
        {"id": 2, "user": {"age": 17, "role": "guest"}},
        {"id": 3, "user": "not_a_dict"},
    ]
    assert [r["id"] for r in filter_records(recs, {"user.age": {"$gte": 18}})] == [1]
    assert [r["id"] for r in filter_records(recs, {"user.age": {"$gt": 18}})] == []
    assert [r["id"] for r in filter_records(recs, {"note": None})] == [1]
    assert [r["id"] for r in filter_records(recs, {"note": {"$exists": True}})] == [1]
    assert [r["id"] for r in filter_records(recs, {"note": {"$exists": False}})] == [2, 3]
    assert [r["id"] for r in filter_records(recs, {"user.role": {"$ne": "admin"}})] == [2, 3]


def test_logical_combinators_and_errors():
    rec = {"score": 50, "tag": "pro"}
    assert matches_query(rec, {}) is True
    assert matches_query(rec, {"$and": []}) is True
    assert matches_query(rec, {"$or": []}) is False
    assert matches_query(rec, {"$and": [{"score": {"$lte": 50}}, {"$not": {"tag": {"$in": ["free", "trial"]}}}]}) is True
    assert matches_query(rec, {"$or": [{"score": {"$gt": 90}}, {"tag": "pro"}]}) is True

    with pytest.raises(ValueError):
        matches_query(rec, {"score": {"$bogus": 1}})
    with pytest.raises(ValueError):
        matches_query(rec, {"$unknown": []})
