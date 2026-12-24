import pytest
from expr_eval import evaluate


def test_precedence_and_parentheses():
    assert evaluate("2 + 3 * 4") == pytest.approx(14.0)
    assert evaluate("(2 + 3) * 4") == pytest.approx(20.0)
    assert evaluate("2 ** 3 ** 2") == pytest.approx(512.0)  # right-associative
    assert evaluate("-2 ** 2") == pytest.approx(-4.0)
    assert evaluate("(-2) ** 2") == pytest.approx(4.0)


def test_unary_and_variables():
    assert evaluate("--5 + +3") == pytest.approx(8.0)
    assert evaluate("x * 2 + y / 4", {"x": 3, "y": 8}) == pytest.approx(8.0)
    assert evaluate("17 // 5 + 17 % 5") == pytest.approx(5.0)


def test_errors_and_safety():
    with pytest.raises(ZeroDivisionError):
        evaluate("10 / (2 - 2)")
    with pytest.raises(ZeroDivisionError):
        evaluate("10 % 0")
    with pytest.raises(KeyError):
        evaluate("a + 1", {"b": 2})
    for bad in ["", "   ", "1 +", "1 + * 2", "__import__('os')", "a.b"]:
        with pytest.raises(ValueError):
            evaluate(bad, {"a": 1})
