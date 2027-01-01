from query import build_query


def test_encode_search_params():
    assert build_query([("q", "a & b"), ("page", "2")]) == "q=a+%26+b&page=2"


def test_omit_missing_values():
    assert build_query([("q", None)]) == ""
