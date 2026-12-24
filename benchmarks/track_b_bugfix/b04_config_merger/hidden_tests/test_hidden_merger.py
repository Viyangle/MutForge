from merger import deep_merge
from resolver import resolve_layers


def test_pure_no_input_mutation():
    base = {"db": {"host": "localhost", "tags": ["a"]}}
    override = {"db": {"port": 5432}}
    merged = deep_merge(base, override)
    merged["db"]["tags"].append("b")
    assert base == {"db": {"host": "localhost", "tags": ["a"]}}
    assert override == {"db": {"port": 5432}}


def test_falsy_overrides_are_respected():
    base = {"debug": True, "retries": 3, "prefix": "/api", "items": [1, 2], "opt": "x"}
    override = {"debug": False, "retries": 0, "prefix": "", "items": [], "opt": None}
    merged = resolve_layers([base, override])
    assert merged == {"debug": False, "retries": 0, "prefix": "", "items": [], "opt": None}


def test_dict_vs_scalar_replacement():
    merged = resolve_layers([{"cache": {"enabled": True}}, {"cache": None}, {"x": 1}, {"x": {"nested": 2}}])
    assert merged == {"cache": None, "x": {"nested": 2}}
