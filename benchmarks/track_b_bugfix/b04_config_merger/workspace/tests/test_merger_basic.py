from resolver import resolve_layers


def test_basic_layer_override():
    base = {"db": {"host": "localhost", "port": 5432}, "debug": True}
    prod = {"db": {"host": "db.prod"}, "workers": 4}
    merged = resolve_layers([base, prod])
    assert merged["db"]["host"] == "db.prod"
    assert merged["db"]["port"] == 5432
    assert merged["workers"] == 4
