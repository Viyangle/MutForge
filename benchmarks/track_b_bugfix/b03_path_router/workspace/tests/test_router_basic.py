from router import Router


def test_basic_routes():
    r = Router()
    r.add_route("GET", "/", "index")
    r.add_route("GET", "/users/:id", "get_user")
    assert r.resolve("GET", "/") == ("index", {})
    assert r.resolve("GET", "/users/42") == ("get_user", {"id": "42"})
    assert r.resolve("POST", "/users/42") is None
