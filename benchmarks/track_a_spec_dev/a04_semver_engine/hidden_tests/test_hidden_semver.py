import pytest
from semver import compare_semver, parse_semver, satisfies


def test_parse_valid_and_invalid():
    v = parse_semver("1.2.3-alpha.1+build.42")
    assert (v.major, v.minor, v.patch) == (1, 2, 3)
    assert v.prerelease == ("alpha", 1)
    assert v.build == "build.42"

    for bad in ["1.2", "01.2.3", "1.02.3", "1.2.3-01", "v1.2.3", "1.2.-3", ""]:
        with pytest.raises(ValueError):
            parse_semver(bad)


def test_compare_precedence_and_build_ignored():
    assert compare_semver("1.0.0+exp.1", "1.0.0+exp.2") == 0
    assert compare_semver("1.0.0-alpha", "1.0.0") == -1
    assert compare_semver("1.0.0-alpha", "1.0.0-alpha.1") == -1
    assert compare_semver("1.0.0-alpha.1", "1.0.0-alpha.beta") == -1
    assert compare_semver("1.0.0-alpha.2", "1.0.0-alpha.10") == -1
    assert compare_semver("2.0.0", "1.9.9") == 1


def test_satisfies_operators_tilde_caret():
    assert satisfies("1.2.3", "1.2.3") is True
    assert satisfies("1.2.3", ">=1.2.3, <2.0.0") is True
    assert satisfies("2.0.0", ">=1.2.3, <2.0.0") is False
    assert satisfies("1.2.9", "~1.2.3") is True
    assert satisfies("1.3.0", "~1.2.3") is False
    assert satisfies("1.9.9", "^1.2.3") is True
    assert satisfies("2.0.0", "^1.2.3") is False
    assert satisfies("0.2.9", "^0.2.3") is True
    assert satisfies("0.3.0", "^0.2.3") is False
    assert satisfies("0.0.3", "^0.0.3") is True
    assert satisfies("0.0.4", "^0.0.3") is False
    assert satisfies("1.2.3", "!=1.2.3") is False
