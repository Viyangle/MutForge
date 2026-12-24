from query import build_query


def test_empty_string_is_an_explicit_value():
    assert build_query([("q", ""), ("skip", None)]) == "q="


def test_repeated_keys_keep_pair_order():
    pairs = [("tag", "one"), ("page", "1"), ("tag", "two")]
    assert build_query(pairs) == "tag=one&page=1&tag=two"


def test_keys_are_encoded_too():
    assert build_query([("a+b & c", "x=y")]) == "a%2Bb+%26+c=x%3Dy"
